from app.agent.report_models import ResolutionAction
from app.schemas.reconciliation import ExceptionType


COMMON_ACTIONS = frozenset({
    ResolutionAction.HOLD_PAYMENT,
    ResolutionAction.REQUEST_ADDITIONAL_EVIDENCE,
    ResolutionAction.ESCALATE_FOR_REVIEW,
})


ALLOWED_RESOLUTION_ACTIONS = {
    ExceptionType.QUANTITY_MISMATCH: frozenset({
        ResolutionAction.VERIFY_DELIVERY,
        ResolutionAction.REQUEST_CORRECTED_INVOICE,
    }) | COMMON_ACTIONS,

    ExceptionType.PRICE_MISMATCH: frozenset({
        ResolutionAction.VERIFY_AGREED_PRICE,
        ResolutionAction.REQUEST_CORRECTED_INVOICE,
    }) | COMMON_ACTIONS,

    ExceptionType.MISSING_RECEIPT: frozenset({
        ResolutionAction.REQUEST_GOODS_RECEIPT,
        ResolutionAction.VERIFY_DELIVERY,
    }) | COMMON_ACTIONS,

    ExceptionType.DUPLICATE_INVOICE: frozenset({
        ResolutionAction.REVIEW_DUPLICATE,
    }) | COMMON_ACTIONS,

    ExceptionType.UNMATCHED_PRODUCT: frozenset({
        ResolutionAction.MANUAL_PRODUCT_MATCH,
    }) | COMMON_ACTIONS,
}


def is_action_allowed(
    exception_type: ExceptionType,
    action: ResolutionAction,
) -> bool:

    return action in ALLOWED_RESOLUTION_ACTIONS.get(
        exception_type,
        frozenset(),
    )