# ReconFlow — Experimental Evaluation

## 1. Evaluation Design

The evaluation covers four components using synthetic financial
transactions and frozen expected outcomes:

- Document extraction: 900 native PDFs and 90 scanned PDFs.
- Product matching: 240 calibration and 360 test cases.
- Reconciliation: 300 scenarios and 330 invoices.
- Agent investigation: 30 cases across three approaches.

Component metrics are reported separately because they measure
different capabilities. Component-level accuracy should not be interpreted as end-to-end system accuracy.

## 2. Document Extraction

| Quality | Normalized accuracy | Numeric accuracy | Conversion success |
|---|---:|---:|---:|
| Native | 100% | 100% | 100% |
| High | 93.33% | 100% | 100% |
| Medium | 36.67% | 37.29% | 40% |
| Low | 10% | 12.29% | 20% |

The table uses the same 30 source documents across quality levels.

Across the full 900-document native dataset, normalized document
accuracy and numeric field accuracy were both 100%.

Exact-document accuracy was 96.22% across the full native dataset and 86.67% for high-quality scans. Normalized accuracy allows normalization of representational differences and should not be confused with exact-document accuracy.

Medium-quality scans produced 11 structured extraction failures
and seven classification failures. Low-quality scans produced
24 structured extraction failures.

These results demonstrate strong performance on native PDFs
and high-quality scans, but limited robustness to degraded inputs.

![Extraction accuracy](figures/day14/extraction_accuracy.png)

![Extraction latency](figures/day14/extraction_latency.png)

## 3. Product Matching

Threshold calibration used 240 cases. The subsequent test evaluation used 360 cases, comprising 240 matchable and 120 non-matchable cases.

| Matcher | Precision | Recall | F1 | Unsafe acceptances |
|---|---:|---:|---:|---:|
| Exact | 100% | 31.25% | 47.62% | 0 |
| Fuzzy | 100% | 78.33% | 87.85% | 0 |
| Semantic | 99.52% | 85.83% | 92.17% | 1 |
| Hybrid | 100% | 78.75% | 88.11% | 0 |

Semantic matching achieved the highest F1 score and strongest
synonym recall. However, it incorrectly accepted one product
in the synonym test category.

Fuzzy matching demonstrated a favorable balance between
accuracy, latency and observed acceptance safety.

![Matcher comparison](figures/day14/matching_comparison.png)

## 4. Reconciliation Ablation

All three strategies achieved 100% scenario accuracy on the
original synthetic dataset.

Performance differed under product description variations.

The mapping accuracy below measures the 381 eligible varied challenge items, rather than all invoice line items.

| Strategy | Mapping accuracy | Scenario accuracy | P95 latency |
|---|---:|---:|---:|
| Exact | 29.92% | 45% | 5.322 ms |
| Fuzzy | 82.94% | 81% | 4.226 ms |
| Hybrid | 90.03% | 88.33% | 52.042 ms |

Hybrid matching correctly resolved 343 of 381 eligible challenge
items, compared with 316 for fuzzy matching and 114 for exact matching.

No unsafe product acceptances or false clearances were observed
in these experiments.

Hybrid improved mapping accuracy by 7.09 percentage points
over fuzzy matching, at approximately 12.3 times its P95 latency.

Fuzzy matching remains the selected production strategy because
of its lower computational cost and competitive accuracy.
Hybrid matching is available as an alternative when description
variation is more significant.

![Reconciliation challenge](figures/day14/reconciliation_challenge.png)

## 5. AI Investigation

Three investigation approaches were evaluated on identical cases.

| Metric | Deterministic | Fixed-context | Tool-calling |
|---|---:|---:|---:|
| Completed reports | 27/27 | 24/27 | 21/27 |
| Expected status accuracy | 100% | 90% | 80% |
| Weighted quality | 100% | 96.02% | 96.23% |
| Completion-adjusted quality | 100% | 85.35% | 74.85% |
| Critical narrative violations | 0 | 1 | 2 |
| Completed-report P95 | 15.68 ms | 10.68 s | 11.00 s |
| Estimated API cost | $0 | $0.078344 | $0.114329 |

The two live LLM approaches used gpt-4.1-mini and consumed 380,907 reported tokens in total. Their combined estimated API cost was $0.1926732. These are experimental cost estimates, not verified account billing totals.

All three approaches correctly handled the three missing-evidence
cases.

The deterministic baseline was the most reliable approach on the
evaluated scenarios. The LLM approaches produced more flexible
explanations but introduced additional latency, cost and failure modes.

Observed failures included:

- Disallowed resolution actions.
- Invalid action identifiers.
- Additional fields outside the response schema.
- Duplicate JSON keys.
- Unsupported factual claims.
- Inconsistent monetary units.

Six LLM responses contained duplicate JSON keys, including five
that passed validation.

No successful unauthorized retrieval or payment execution was
observed.

Structured financial field accuracy measures preservation of
authoritative reconciliation values. It does not establish
independent LLM financial reasoning accuracy.

Qualitative scores were obtained through AI-assisted rubric
assessment, not independent human evaluation.

![Agent quality](figures/day14/agent_quality.png)

![Agent efficiency](figures/day14/agent_efficiency.png)

## 6. Limitations

- Synthetic datasets may not represent real-world invoices.
- Scanned-quality comparisons contain only 30 source documents.
- Reconciliation challenges reuse original transactions.
- Agent evaluations contain only 24 unique invoices.
- The LLM approaches were evaluated once per case.
- The deterministic baseline uses predefined investigation templates.
- Matching test results informed strategy selection and therefore do not constitute a fully independent final validation.
- Reported latency reflects the benchmark environment, not production API response times.
- API cost estimates depend on model pricing and reported usage.
- Qualitative scoring is not an independent human evaluation.
- Observed zero safety violations in specific tests do not
  establish guaranteed safety.

## 7. Future Improvements

- Improve OCR preprocessing and layout reconstruction.
- Introduce stricter duplicate-key JSON validation.
- Strengthen exception-specific recommendation constraints.
- Detect unsupported natural-language financial claims.
- Evaluate multiple LLM models and repeated runs.
- Investigate selective hybrid matching for ambiguous descriptions.
- Evaluate representative real-world documents with authorization.

## 8. Conclusion

ReconFlow demonstrates the feasibility of combining deterministic
financial reconciliation, intelligent product matching, document
extraction and evidence-grounded AI investigation.

The findings support retaining deterministic reconciliation as
the financial authority and using AI for advisory investigation
under explicit validation and human approval constraints.
