import json

from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from app.agent.config import (
    AgentConfig,
    load_agent_config,
)

from app.agent.models import (
    ToolCall,
    ToolResult,
    ToolExecutionStatus,
)

from app.agent.tool_schemas import (
    InvoiceArguments,
    PurchaseOrderArguments,
    PreviousInvoicesArguments,
    SupplierHistoryArguments,
    PolicyArguments,
)

from app.agent.tools import (
    get_invoice,
    get_purchase_order,
    get_goods_receipts,
    get_previous_invoices,
    get_supplier_history,
    get_matching_evidence,
    calculate_discrepancy,
    get_reconciliation_policy,
)

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    ToolError,
    read_only_connection,
    require_record,
)

from app.database import repository


ToolHandler = Callable[..., dict[str, Any]]


class ToolAccessError(ToolError):
    pass


class ToolResultLimitError(ToolError):
    pass


@dataclass(frozen=True)
class ToolDefinition:

    name: str

    description: str

    arguments_model: type[BaseModel]

    handler: ToolHandler

    requires_database: bool = True


@dataclass(frozen=True)
class InvestigationScope:

    invoice_id: str

    po_id: str

    supplier_id: str

def build_tool_definitions() -> tuple[ToolDefinition, ...]:

    return (

        ToolDefinition(
            name="get_invoice",
            description=(
                "Retrieve the invoice being investigated, "
                "including its header and line items."
            ),
            arguments_model=InvoiceArguments,
            handler=get_invoice,
        ),

        ToolDefinition(
            name="get_purchase_order",
            description=(
                "Retrieve the purchase order associated "
                "with the invoice being investigated."
            ),
            arguments_model=PurchaseOrderArguments,
            handler=get_purchase_order,
        ),

        ToolDefinition(
            name="get_goods_receipts",
            description=(
                "Retrieve goods receipts associated "
                "with the investigated purchase order."
            ),
            arguments_model=PurchaseOrderArguments,
            handler=get_goods_receipts,
        ),

        ToolDefinition(
            name="get_previous_invoices",
            description=(
                "Retrieve previous related invoices and "
                "potential duplicate invoice candidates."
            ),
            arguments_model=PreviousInvoicesArguments,
            handler=get_previous_invoices,
        ),

        ToolDefinition(
            name="get_supplier_history",
            description=(
                "Retrieve recent invoice history for "
                "the supplier being investigated."
            ),
            arguments_model=SupplierHistoryArguments,
            handler=get_supplier_history,
        ),

        ToolDefinition(
            name="get_matching_evidence",
            description=(
                "Retrieve persisted reconciliation "
                "and product matching evidence."
            ),
            arguments_model=InvoiceArguments,
            handler=get_matching_evidence,
        ),

        ToolDefinition(
            name="calculate_discrepancy",
            description=(
                "Retrieve previously computed financial "
                "discrepancy calculations from the "
                "deterministic reconciliation engine. "
                "This does not perform fresh calculations."
            ),
            arguments_model=InvoiceArguments,
            handler=calculate_discrepancy,
        ),

        ToolDefinition(
            name="get_reconciliation_policy",
            description=(
                "Retrieve reconciliation policies and "
                "recommended actions for exception types."
            ),
            arguments_model=PolicyArguments,
            handler=get_reconciliation_policy,
            requires_database=False,
        ),

    )

class ToolRegistry:

    def __init__(
        self,
        invoice_id: str,
        db_path: str | Path = DEFAULT_DB_PATH,
        config: AgentConfig | None = None,
    ):

        self._db_path = Path(db_path).resolve()

        self._config = (
            config
            if config is not None
            else load_agent_config()
        )

        validated = InvoiceArguments(
            invoice_id=invoice_id
        )

        self._scope = self._load_scope(
            validated.invoice_id
        )

        definitions = build_tool_definitions()

        self._tools = {
            definition.name: definition
            for definition in definitions
        }

        if len(self._tools) != len(definitions):

            raise ValueError(
                "Duplicate tool names detected"
            )

    def _load_scope(
        self,
        invoice_id: str,
    ) -> InvestigationScope:

        with read_only_connection(
            self._db_path
        ) as conn:

            invoice = require_record(
                repository.get_invoice(
                    conn,
                    invoice_id,
                ),
                "Invoice",
                invoice_id,
            )

            return InvestigationScope(
                invoice_id=invoice.invoice_id,
                po_id=invoice.po_id,
                supplier_id=invoice.supplier_id,
            )

    @property
    def scope(self) -> InvestigationScope:

        return self._scope

    def list_tools(self) -> list[str]:

        return sorted(self._tools)

    def get_tool_specs(
        self,
    ) -> list[dict[str, Any]]:

        return [

            {
                "name": definition.name,
                "description": definition.description,
                "parameters": (
                    definition.arguments_model
                    .model_json_schema()
                ),
            }

            for definition in self._tools.values()

        ]

    def _validate_scope(
        self,
        arguments: dict[str, Any],
    ) -> None:

        allowed_ids = {
            "invoice_id": self._scope.invoice_id,
            "po_id": self._scope.po_id,
            "supplier_id": self._scope.supplier_id,
        }

        for field, allowed_value in allowed_ids.items():

            if field not in arguments:
                continue

            if arguments[field] != allowed_value:

                raise ToolAccessError(
                    f"{field} is outside the "
                    "authorized investigation scope"
                )
            
    def _prepare_arguments(
        self,
        definition: ToolDefinition,
        raw_arguments: dict[str, Any],
    ) -> dict[str, Any]:

        validated = (
            definition.arguments_model
            .model_validate_json(
                json.dumps(
                    raw_arguments,
                    allow_nan=False,
                )
            )
        )

        arguments = validated.model_dump(
            mode="json"
        )

        self._validate_scope(arguments)

        if "limit" in arguments:

            arguments["limit"] = min(
                arguments["limit"],
                self._config.max_history_records,
            )

        if definition.requires_database:

            arguments["db_path"] = self._db_path

        return arguments

    def _validate_result(
        self,
        result: dict[str, Any],
    ) -> dict[str, Any]:

        if not isinstance(result, dict):

            raise ToolError(
                "Tool returned an invalid result"
            )

        serialized = json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )

        if (
            len(serialized)
            > self._config.max_tool_result_chars
        ):

            raise ToolResultLimitError(
                "Tool result exceeds the configured "
                "size limit. Request less history "
                "or use a narrower evidence tool."
            )

        return json.loads(serialized)

    def execute(
        self,
        call: ToolCall,
    ) -> ToolResult:

        started = perf_counter()

        try:

            definition = self._tools.get(
                call.tool_name
            )

            if definition is None:

                raise ToolError(
                    "Requested tool is not registered"
                )

            arguments = self._prepare_arguments(
                definition,
                call.arguments,
            )

            raw_result = definition.handler(
                **arguments
            )

            result = self._validate_result(
                raw_result
            )

            return ToolResult(
                call_id=call.call_id,
                tool_name=call.tool_name,
                status=ToolExecutionStatus.SUCCESS,
                data=result,
                duration_ms=(
                    perf_counter() - started
                ) * 1000,
            )

        except ValidationError:

            error_message = (
                "Invalid tool arguments"
            )

        except ToolAccessError:

            error_message = (
                "Requested record is outside the "
                "authorized investigation scope"
            )

        except ToolResultLimitError:

            error_message = (
                "Tool result exceeds the configured "
                "size limit"
            )

        except ToolError:

            error_message = (
                "Tool could not retrieve "
                "the requested evidence"
            )

        except (TypeError, ValueError):

            error_message = (
                "Tool received invalid data"
            )

        except Exception:

            error_message = (
                "Internal tool execution failure"
            )

        return ToolResult(
            call_id=call.call_id,
            tool_name=call.tool_name,
            status=ToolExecutionStatus.FAILED,
            error_message=error_message,
            duration_ms=(
                perf_counter() - started
            ) * 1000,
        )

    