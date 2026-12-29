import json

from app.agent.report_models import InvestigationDraft

from app.agent.resolution_policy import (
    ALLOWED_RESOLUTION_ACTIONS,
)


STRUCTURED_REPORT_INSTRUCTIONS = """
STRUCTURED INVESTIGATION OUTPUT:

Return the final investigation as exactly one valid
JSON object conforming to the supplied JSON schema.

Do not include Markdown, code fences, or explanatory
text outside the JSON object.

EVIDENCE REQUIREMENTS:

1. Retrieve persisted reconciliation evidence before
   generating the final investigation.

2. Use the zero-based index of each exception in the
   persisted reconciliation result.

3. Preserve the exception type assigned by the
   deterministic reconciliation engine.

4. Provide exactly one finding for every exception.

5. Provide at least one permitted resolution
   recommendation for every exception.

6. Reference only successful tool calls from the
   current investigation.

7. Every finding and recommendation must reference
   authoritative reconciliation evidence retrieved
   through get_matching_evidence or
   calculate_discrepancy.

8. Use the actual tool call identifiers. Never
   invent evidence identifiers.

9. Distinguish verified findings from hypothetical
   causes.

10. Record missing or conflicting information in
    the uncertainties field.

FINANCIAL AND RESOLUTION REQUIREMENTS:

1. Do not generate authoritative financial totals
   or assign reconciliation or review statuses.

2. Do not perform independent financial calculations.

3. Select resolution actions only from the permitted
   action mapping.

4. All recommendations require human approval.

5. Never recommend automatic payment approval or
   modification of financial records.

6. If the reconciliation result contains no
   exceptions, return empty findings and
   recommendations lists.

7. Do not invent findings to compensate for missing
   evidence.

8. If sufficient evidence cannot be retrieved,
   describe the limitations rather than fabricate
   a completed investigation.

EVIDENCE IDENTIFIER RULES:

- EvidenceReference.call_id must contain the exact
  call_id supplied in the evidence response.

- Never use a reconciliation result_id, run_id,
  invoice_id, purchase order ID, or document ID
  as an evidence call_id.

- These identifiers serve different purposes and
  are not interchangeable.

- For fixed-context evidence, use the supplied
  evidence_id as EvidenceReference.call_id.

FINANCIAL INTERPRETATION RULES:

- Distinguish financial_difference_cents from
  disputed_amount_cents.

- A missing financial_difference_cents does not
  imply that disputed_amount_cents is unknown.

- Use persisted disputed amounts when available.

- Never independently recalculate or replace
  authoritative financial values.
""".strip()


def build_structured_report_instructions() -> str:

    allowed_actions = {
        exception_type.value: sorted(
            action.value
            for action in actions
        )

        for exception_type, actions
        in ALLOWED_RESOLUTION_ACTIONS.items()
    }

    schema = InvestigationDraft.model_json_schema()

    return (
        STRUCTURED_REPORT_INSTRUCTIONS

        + "\n\nPERMITTED RESOLUTION ACTIONS:\n"

        + json.dumps(
            allowed_actions,
            indent=2,
            ensure_ascii=False,
        )

        + "\n\nREQUIRED JSON SCHEMA:\n"

        + json.dumps(
            schema,
            indent=2,
            ensure_ascii=False,
        )
    )


def build_structured_system_prompt(
    base_system_prompt: str,
) -> str:

    return (
        base_system_prompt

        + "\n\nThe following structured output "
        "requirements replace the earlier final "
        "response formatting instructions. All "
        "security and investigation rules remain "
        "applicable.\n\n"

        + build_structured_report_instructions()
    )
