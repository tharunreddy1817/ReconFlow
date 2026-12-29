import json

from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any

from app.agent.config import (
    AgentConfig,
    load_agent_config,
)

from app.agent.models import (
    AgentExecution,
    AgentStatus,
    AgentStep,
    InvestigationRequest,
    ToolResult,
    ToolExecutionStatus,
)

from app.agent.prompts import (
    build_initial_messages,
)

from app.agent.providers import (
    BaseLLMProvider,
    FinishReason,
    ProviderError,
    ProviderResponse,
    create_provider,
)

from app.agent.registry import ToolRegistry

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    ToolError,
)

from app.agent.report_prompts import (
    build_structured_system_prompt,
)

class AgentExecutor:

    def __init__(
        self,
        config: AgentConfig | None = None,
        provider: BaseLLMProvider | None = None,
        db_path: str | Path = DEFAULT_DB_PATH,
    ):

        self._config = (
            config
            if config is not None
            else load_agent_config()
        )

        self._provider = provider

        self._db_path = Path(db_path).resolve()

    @staticmethod
    def _finish(
        execution: AgentExecution,
        status: AgentStatus,
        final_response: str | None = None,
        error_message: str | None = None,
    ) -> AgentExecution:

        execution.status = status

        execution.final_response = final_response

        execution.error_message = error_message

        execution.completed_at = datetime.now(
            timezone.utc
        )

        return execution

    def _check_limits(
        self,
        execution: AgentExecution,
        deadline: float,
        input_tokens: int,
        output_tokens: int,
    ) -> str | None:

        if monotonic() >= deadline:

            return (
                "Maximum investigation duration reached"
            )

        total_tokens = (
            execution.total_input_tokens
            + execution.total_output_tokens
        )

        if (
            total_tokens
            >= self._config.max_total_tokens
        ):

            return (
                "Maximum investigation token budget reached"
            )

        return None

    @staticmethod
    def _build_assistant_message(
        response: ProviderResponse,
    ) -> dict[str, Any]:

        message = {
            "role": "assistant",
            "content": response.content,
        }

        if response.tool_calls:

            message["tool_calls"] = [

                {
                    "id": call.call_id,

                    "type": "function",

                    "function": {
                        "name": call.tool_name,

                        "arguments": json.dumps(
                            call.arguments,
                            ensure_ascii=False,
                            allow_nan=False,
                        ),
                    },
                }

                for call in response.tool_calls

            ]

        return message

    @staticmethod
    def _build_tool_message(
        result: ToolResult,
    ) -> dict[str, Any]:

        payload = {
            "call_id": result.call_id,
            "tool_name": result.tool_name,
            "status": result.status.value,
            "data": result.data,
            "error_message": result.error_message,
        }

        return {
            "role": "tool",

            "tool_call_id": result.call_id,

            "content": json.dumps(
                payload,
                ensure_ascii=False,
                allow_nan=False,
            ),
        }

    def investigate(
        self,
        request: InvestigationRequest,
        *,
        structured: bool = False,
    ) -> AgentExecution:

        execution = AgentExecution(
            invoice_id=request.invoice_id,
            status=AgentStatus.RUNNING,
        )

        deadline = (
            monotonic()
            + self._config.max_execution_seconds
        )

        seen_call_ids: set[str] = set()

        input_tokens = 0

        output_tokens = 0

        try:

            registry = ToolRegistry(
                invoice_id=request.invoice_id,
                db_path=self._db_path,
                config=self._config,
            )

            provider = (
                self._provider
                if self._provider is not None
                else create_provider(self._config)
            )

            messages = build_initial_messages(
                request,
                registry.scope,
            )

            if structured:

                messages[0]["content"] = (
                    build_structured_system_prompt(
                        messages[0]["content"]
                    )
                )

            tool_specs = registry.get_tool_specs()
            
            for step_number in range(
                1,
                self._config.max_steps + 1,
            ):

                limit_error = self._check_limits(
                    execution,
                    deadline,
                    input_tokens,
                    output_tokens,
                )

                if limit_error:

                    return self._finish(
                        execution,
                        AgentStatus.LIMIT_REACHED,
                        error_message=limit_error,
                    )

                response = provider.generate(
                    messages=messages,
                    tools=tool_specs,
                )

                execution.total_input_tokens += (
                    response.usage.input_tokens
                )

                execution.total_output_tokens += (
                    response.usage.output_tokens
                )

                step = AgentStep(
                    step_number=step_number,
                    tool_calls=response.tool_calls,
                )

                execution.steps.append(step)

                limit_error = self._check_limits(
                    execution,
                    deadline,
                    input_tokens,
                    output_tokens,
                )

                if limit_error:

                    return self._finish(
                        execution,
                        AgentStatus.LIMIT_REACHED,
                        error_message=limit_error,
                    )

                if (
                    response.finish_reason
                    == FinishReason.STOP
                ):

                    if response.tool_calls:

                        return self._finish(
                            execution,
                            AgentStatus.FAILED,
                            error_message=(
                                "Unexpected tool calls "
                                "in final response"
                            ),
                        )

                    if not (
                        response.content
                        and response.content.strip()
                    ):

                        return self._finish(
                            execution,
                            AgentStatus.FAILED,
                            error_message=(
                                "Empty final response"
                            ),
                        )

                    successful_evidence = any(
                        result.status
                        == ToolExecutionStatus.SUCCESS

                        and result.tool_name
                        != "get_reconciliation_policy"

                        for previous_step
                        in execution.steps

                        for result
                        in previous_step.tool_results
                    )

                    if not successful_evidence:

                        return self._finish(
                            execution,
                            AgentStatus.FAILED,
                            error_message=(
                                "No financial evidence "
                                "was successfully retrieved"
                            ),
                        )

                    return self._finish(
                        execution,
                        AgentStatus.COMPLETED,
                        final_response=response.content,
                    )

                if (
                    response.finish_reason
                    == FinishReason.LENGTH
                ):

                    return self._finish(
                        execution,
                        AgentStatus.LIMIT_REACHED,
                        error_message=(
                            "Provider output limit reached"
                        ),
                    )

                if (
                    response.finish_reason
                    != FinishReason.TOOL_CALLS
                ):

                    return self._finish(
                        execution,
                        AgentStatus.FAILED,
                        error_message=(
                            "Provider did not complete "
                            "the investigation"
                        ),
                    )

                if not response.tool_calls:

                    return self._finish(
                        execution,
                        AgentStatus.FAILED,
                        error_message=(
                            "Provider requested tools "
                            "without supplying tool calls"
                        ),
                    )

                if (
                    step_number
                    == self._config.max_steps
                ):

                    return self._finish(
                        execution,
                        AgentStatus.LIMIT_REACHED,
                        error_message=(
                            "Maximum investigation steps reached"
                        ),
                    )

                requested_count = len(
                    response.tool_calls
                )

                if (
                    execution.total_tool_calls
                    + requested_count
                    > self._config.max_tool_calls
                ):

                    return self._finish(
                        execution,
                        AgentStatus.LIMIT_REACHED,
                        error_message=(
                            "Maximum tool call limit reached"
                        ),
                    )

                call_ids = [
                    call.call_id
                    for call in response.tool_calls
                ]

                if (
                    len(call_ids)
                    != len(set(call_ids))

                    or any(
                        call_id in seen_call_ids
                        for call_id in call_ids
                    )
                ):

                    return self._finish(
                        execution,
                        AgentStatus.FAILED,
                        error_message=(
                            "Duplicate tool call identifier"
                        ),
                    )

                seen_call_ids.update(call_ids)

                messages.append(
                    self._build_assistant_message(
                        response
                    )
                )

                for call in response.tool_calls:

                    limit_error = self._check_limits(
                        execution,
                        deadline,
                        input_tokens,
                        output_tokens,
                    )

                    if limit_error:

                        return self._finish(
                            execution,
                            AgentStatus.LIMIT_REACHED,
                            error_message=limit_error,
                        )

                    execution.total_tool_calls += 1

                    result = registry.execute(call)

                    step.tool_results.append(result)

                    messages.append(
                        self._build_tool_message(
                            result
                        )
                    )

                    limit_error = self._check_limits(
                        execution,
                        deadline,
                        input_tokens,
                        output_tokens,
                    )

                    if limit_error:

                        return self._finish(
                            execution,
                            AgentStatus.LIMIT_REACHED,
                            error_message=limit_error,
                        )

            return self._finish(
                execution,
                AgentStatus.LIMIT_REACHED,
                error_message=(
                    "Maximum investigation steps reached"
                ),
            )

        except ProviderError:

            return self._finish(
                execution,
                AgentStatus.FAILED,
                error_message=(
                    "LLM provider execution failed"
                ),
            )

        except ToolError:

            return self._finish(
                execution,
                AgentStatus.FAILED,
                error_message=(
                    "Unable to initialize investigation scope"
                ),
            )

        except Exception:

            return self._finish(
                execution,
                AgentStatus.FAILED,
                error_message=(
                    "Internal agent execution failure"
                ),
            )