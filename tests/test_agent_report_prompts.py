import json

from app.agent.report_models import InvestigationDraft

from app.agent.report_prompts import (
    build_structured_report_instructions,
    build_structured_system_prompt,
)

from app.agent.resolution_policy import (
    ALLOWED_RESOLUTION_ACTIONS,
)


def test_structured_prompt_contains_schema():

    prompt = build_structured_report_instructions()

    schema_text = prompt.split(
        "REQUIRED JSON SCHEMA:\n",
        maxsplit=1,
    )[1]

    schema = json.loads(schema_text)

    assert schema == (
        InvestigationDraft.model_json_schema()
    )


def test_structured_prompt_contains_all_policies():

    prompt = build_structured_report_instructions()

    policy_text = prompt.split(
        "PERMITTED RESOLUTION ACTIONS:\n",
        maxsplit=1,
    )[1].split(
        "\n\nREQUIRED JSON SCHEMA:",
        maxsplit=1,
    )[0]

    policies = json.loads(policy_text)

    expected = {
        exception_type.value: sorted(
            action.value
            for action in actions
        )

        for exception_type, actions
        in ALLOWED_RESOLUTION_ACTIONS.items()
    }

    assert policies == expected


def test_structured_prompt_preserves_base_prompt():

    base_prompt = (
        "Never modify financial records."
    )

    prompt = build_structured_system_prompt(
        base_prompt
    )

    assert prompt.startswith(base_prompt)


def test_structured_prompt_requires_json():

    prompt = build_structured_report_instructions()

    assert "exactly one valid" in prompt

    assert "JSON object" in prompt

    assert "Do not include Markdown" in prompt


def test_structured_prompt_requires_evidence():

    prompt = build_structured_report_instructions()

    assert "successful tool calls" in prompt

    assert "actual tool call identifiers" in prompt

    assert "calculate_discrepancy" in prompt

    assert "get_matching_evidence" in prompt


def test_structured_prompt_requires_human_approval():

    prompt = build_structured_report_instructions()

    assert (
        "All recommendations require human approval"
        in prompt
    )


def test_structured_prompt_is_deterministic():

    first = build_structured_report_instructions()

    second = build_structured_report_instructions()

    assert first == second