import json

import pytest
from pydantic import ValidationError

from app.agent.config import (
    AgentConfig,
    load_agent_config,
)


def test_default_config():
    config = load_agent_config()

    assert config.provider == "openai"
    assert config.max_steps == 8
    assert config.max_tool_calls == 20


def test_custom_config(tmp_path):
    path = tmp_path / "agent.json"

    path.write_text(
        json.dumps({
            "provider": "mock",
            "model_name": "test-model",
            "max_steps": 3,
        }),
        encoding="utf-8",
    )

    config = load_agent_config(path)

    assert config.provider == "mock"
    assert config.model_name == "test-model"
    assert config.max_steps == 3


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_steps", 0),
        ("max_steps", 21),
        ("max_tool_calls", 0),
        ("max_tool_calls", 101),
        ("max_output_tokens", 0),
        ("timeout_seconds", 0),
        ("max_retries", -1),
        ("max_retries", 6),
        ("max_history_records", 0),
        ("max_tool_result_chars", 100),
    ],
)
def test_invalid_config_values(field, value):
    data = {
        "provider": "mock",
        "model_name": "test-model",
        field: value,
    }

    with pytest.raises(ValidationError):
        AgentConfig.model_validate(data)


def test_unknown_config_field():
    with pytest.raises(ValidationError):
        AgentConfig.model_validate({
            "provider": "mock",
            "model_name": "test-model",
            "unrestricted_sql": True,
        })


def test_missing_config_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_agent_config(
            tmp_path / "missing.json"
        )


def test_invalid_json(tmp_path):
    path = tmp_path / "invalid.json"

    path.write_text(
        "invalid json",
        encoding="utf-8",
    )

    with pytest.raises(json.JSONDecodeError):
        load_agent_config(path)

@pytest.mark.parametrize(
    "field,value",
    [
        ("max_execution_seconds", 0),
        ("max_execution_seconds", -1),
        ("max_execution_seconds", 901),
        ("max_total_tokens", 999),
        ("max_total_tokens", 500001),
    ],
)
def test_invalid_execution_limits(
    field,
    value,
):

    values = {
        "provider": "mock",
        "model_name": "test-model",
        field: value,
    }

    with pytest.raises(ValidationError):

        AgentConfig(**values)


def test_default_execution_limits():

    config = AgentConfig(
        provider="mock",
        model_name="test-model",
    )

    assert config.max_execution_seconds == 180

    assert config.max_total_tokens == 50000

