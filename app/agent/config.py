import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_AGENT_CONFIG_PATH = (
    PROJECT_ROOT / "config" / "agent" / "default.json"
)


class AgentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1)
    model_name: str = Field(min_length=1)

    max_steps: int = Field(default=8, ge=1, le=20)

    max_tool_calls: int = Field(
        default=20,
        ge=1,
        le=100,
    )

    max_output_tokens: int = Field(
        default=2000,
        ge=128,
        le=16000,
    )

    timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        le=300,
    )

    max_retries: int = Field(
        default=2,
        ge=0,
        le=5,
    )

    max_history_records: int = Field(
        default=20,
        ge=1,
        le=100,
    )

    max_tool_result_chars: int = Field(
        default=30000,
        ge=1000,
        le=200000,
    )

    max_execution_seconds: float = Field(
        default=180,
        gt=0,
        le=900,
    )

    max_total_tokens: int = Field(
        default=50000,
        ge=1000,
        le=500000,
    )


def load_agent_config(
    config_path: str | Path = DEFAULT_AGENT_CONFIG_PATH,
) -> AgentConfig:

    path = Path(config_path)

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    return AgentConfig.model_validate(data)