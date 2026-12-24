from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class AgentStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    LIMIT_REACHED = "LIMIT_REACHED"


class ToolExecutionStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: str = Field(min_length=1, max_length=128)
    question: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
    )


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_id: str = Field(min_length=1)
    tool_name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    call_id: str
    tool_name: str
    status: ToolExecutionStatus

    data: dict[str, Any] | None = None
    error_message: str | None = None

    duration_ms: float = Field(default=0.0, ge=0)


class AgentStep(BaseModel):
    step_number: int = Field(ge=1)

    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_results: list[ToolResult] = Field(default_factory=list)

    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class AgentExecution(BaseModel):
    execution_id: str = Field(
        default_factory=lambda: str(uuid4())
    )

    invoice_id: str = Field(min_length=1)
    status: AgentStatus = AgentStatus.PENDING

    steps: list[AgentStep] = Field(default_factory=list)

    final_response: str | None = None
    error_message: str | None = None

    total_tool_calls: int = Field(default=0, ge=0)
    total_input_tokens: int = Field(default=0, ge=0)
    total_output_tokens: int = Field(default=0, ge=0)

    started_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    completed_at: datetime | None = None