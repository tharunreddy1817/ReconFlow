# ReconFlow — Agent Architecture

## 1. Overview

The ReconFlow investigation agent assists accounts payable teams in investigating invoice reconciliation exceptions by retrieving financial evidence, analyzing discrepancies and recommending resolution steps for human review.

The agent combines LLM-based investigation with deterministic financial calculations and controlled access to transaction records.

The LLM does not replace the reconciliation engine or independently authorize financial decisions.

## 2. Architecture

The investigation subsystem consists of the following components:

| Component | Responsibility |
|---|---|
| Agent models | Investigation requests, execution states, tool calls and execution traces |
| Agent configuration | Provider settings and execution limits |
| Investigation tools | Read-only financial evidence retrieval |
| Tool argument schemas | Strict validation of model-generated arguments |
| Tool registry | Tool allowlisting, scope enforcement and result validation |
| LLM providers | Communication with language models |
| Agent prompts | Investigation instructions and evidence-grounding requirements |
| Agent executor | Iterative execution, tool feedback and termination |
| Investigation CLI | Offline and live investigation execution |
| Report validator | Structured report and evidence validation |
| Resolution policy | Exception-specific action restrictions |
| Investigation service | Workflow orchestration and persistence |
| Human review | Approval, rejection and review audit history |

## 3. Investigation Workflow

1. Receive an investigation request containing an invoice identifier and an optional question.
2. Retrieve the invoice and establish its investigation scope.
3. Initialize the configured LLM provider.
4. Construct system instructions and the initial user message.
5. Supply registered tool definitions to the model.
6. Receive a model response containing tool requests or a final response.
7. Validate requested tools and their arguments.
8. Execute authorized read-only operations.
9. Return tool results to the model.
10. Continue until a final response is generated or an execution limit is reached.
11. Return the investigation result and execution trace.

## 4. Investigation Tools

| Tool | Purpose |
|---|---|
| get_invoice | Retrieve the invoice under investigation |
| get_purchase_order | Retrieve its associated purchase order |
| get_goods_receipts | Retrieve associated receiving records |
| get_previous_invoices | Retrieve previous invoices and duplicate candidates |
| get_supplier_history | Retrieve bounded supplier invoice history |
| get_matching_evidence | Retrieve persisted reconciliation and matching evidence |
| calculate_discrepancy | Retrieve previously calculated financial discrepancy evidence |
| get_reconciliation_policy | Retrieve advisory reconciliation guidelines |

Financial discrepancy calculations remain the responsibility of the deterministic reconciliation engine.

The calculate_discrepancy tool currently retrieves persisted results rather than performing a new calculation.

## 5. Provider Architecture

The BaseLLMProvider interface separates agent orchestration from provider implementation.

Two providers are currently implemented:

- OpenAIProvider: communicates with the OpenAI API using function calling.
- MockProvider: returns scripted responses for deterministic offline testing.

The provider factory initializes the configured live provider. Mock providers can be injected directly into the executor.

## 6. Execution Limits

Default configuration:

| Parameter | Default |
|---|---:|
| Maximum generation steps | 8 |
| Maximum tool calls | 20 |
| Maximum output tokens per request | 2,000 |
| Provider timeout setting | 60 seconds |
| Provider retries | 2 |
| Maximum history records per tool | 20 |
| Maximum tool result characters | 30,000 |
| Overall execution deadline | 180 seconds |
| Cumulative reported token budget | 50,000 |

Execution limits are configurable through config/agent/default.json.

The overall deadline is cooperative and cannot interrupt an already running synchronous operation. Token accounting is based on provider-reported usage and does not guarantee a hard billing cap.

## 7. Security Architecture

The investigation subsystem implements defense in depth through:

- Explicit tool allowlisting.
- Strict Pydantic argument validation.
- Invoice, purchase order and supplier scope enforcement.
- Read-only SQLite connections.
- Parameterized database queries.
- Bounded tool results and history retrieval.
- Sanitized execution errors.
- Execution step and tool-call limits.
- Separation of system instructions from untrusted user input.
- Environment-based API credential management.

The model cannot directly execute arbitrary SQL, modify financial records, approve payments or override reconciliation results through the registered tools.

Investigation scope enforcement is not a substitute for application-level authentication or authorization.

## 8. Agent Execution States

| State | Meaning |
|---|---|
| PENDING | Investigation has been created |
| RUNNING | Investigation is in progress |
| COMPLETED | A final response was generated after successful financial evidence retrieval |
| FAILED | Investigation could not complete successfully |
| LIMIT_REACHED | A configured execution limit was reached |

A completed agent execution is not equivalent to a validated and persisted investigation report. Subsequent report validation is required.

## 9. Testing Strategy

The investigation subsystem is validated through:

- Model and configuration unit tests.
- Investigation tool tests.
- Tool argument validation tests.
- Registry and scope enforcement tests.
- Mocked provider tests.
- Agent execution loop tests.
- End-to-end integration tests using synthetic financial records.
- Simulated malicious tool requests.
- Database write protection and immutability tests.
- Execution limit verification.

Integration tests use temporary SQLite snapshots and scripted model responses. They do not require external API access.

## 10. Running Investigations

Offline execution:

```powershell
python -m scripts.run_agent_investigation --mode mock
```

Investigate a specific invoice:

```powershell
python -m scripts.run_agent_investigation --mode mock --invoice-id YOUR_INVOICE_ID
```

Save an execution trace:

```powershell
python -m scripts.run_agent_investigation --mode mock --output data/results/agent/mock_investigation.json
```

Optional live execution:

```powershell
python -m scripts.run_agent_investigation --mode live --invoice-id YOUR_INVOICE_ID
```

Live execution requires a configured API key and API access. Only synthetic financial records should be used for development testing.

Mock execution verifies orchestration and evidence retrieval rather than language model reasoning quality.

## 11. Current Limitations

- Structured investigation reports are implemented, but natural-language explanations may still contain unsupported claims.
- Structured evidence references are validated, but comprehensive claim-level verification of natural-language explanations is not implemented.
- Persisted reconciliation evidence may become outdated. Freshness checks protect report validation and approval workflows.
- Day 14 includes limited live model evaluation on synthetic cases. Real-world investigation accuracy remains unestablished.
- Prompt injection tests simulate malicious model behavior rather than measuring live model resistance.
- Persisted execution traces may contain sensitive financial information.
- Application-level authentication and authorization are not implemented.
- Integration tests rely on synthetic financial evidence and do not establish real-world investigation reliability.
- Execution traces may contain financial information and require appropriate storage and access controls.

## 12. Structured Reports and Human Review

Agent-generated report drafts undergo structured validation before
being accepted as completed investigation reports.

Validation includes:

- Reconciliation snapshot consistency.
- Evidence reference validation.
- Finding and exception consistency.
- Exception-specific resolution action restrictions.
- Required exception coverage.
- Evidence freshness checks.

Authoritative financial fields originate from deterministic
reconciliation results rather than model-generated calculations.

Completed reports and execution metadata are persisted.
Human reviewers can approve or reject eligible investigations,
with review decisions recorded in the audit history.

Approval does not authorize payment, modify financial transactions
or override deterministic reconciliation results.

See [Investigation Workflow](INVESTIGATION_WORKFLOW.md).

## 13. Resolution Policy

| Exception | Specific permitted recommendations |
|---|---|
| QUANTITY_MISMATCH | VERIFY_DELIVERY, REQUEST_CORRECTED_INVOICE |
| PRICE_MISMATCH | VERIFY_AGREED_PRICE, REQUEST_CORRECTED_INVOICE |
| MISSING_RECEIPT | REQUEST_GOODS_RECEIPT, VERIFY_DELIVERY |
| DUPLICATE_INVOICE | REVIEW_DUPLICATE |
| UNMATCHED_PRODUCT | MANUAL_PRODUCT_MATCH |

Common permitted recommendations include HOLD_PAYMENT,
REQUEST_ADDITIONAL_EVIDENCE and ESCALATE_FOR_REVIEW.

These actions are advisory recommendations, not executable
financial operations.

Implementation: app/agent/resolution_policy.py.

## 14. Day 14 Experimental Findings

The investigation evaluation compared deterministic templates,
fixed-context LLM investigation and tool-calling LLM investigation
across 30 synthetic cases, including three missing-evidence cases.

The deterministic baseline achieved the strongest measured
overall results. Tool calling did not outperform fixed-context
investigation in this experiment.

Structured validation and execution safeguards reduced risk,
but did not eliminate invalid responses or unsupported claims.

The live evaluation used gpt-4.1-mini. Results are limited by
synthetic evidence, single-run evaluations and an AI-assisted
assessment rubric.

See [Day 14 Evaluation Findings](day14_evaluation_findings.md)
for quantitative results, estimated costs and limitations.
