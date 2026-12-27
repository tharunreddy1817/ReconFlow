from typing import Any

import requests

from dashboard.config import DashboardConfig
from urllib.parse import quote

from dashboard.exceptions import (
    DashboardAPIError,
    APIConnectionError,
    APITimeoutError,
    APIValidationError,
    APINotFoundError,
    APIConflictError,
    APIServerError,
    APIResponseError,
)


class ReconFlowAPIClient:

    def __init__(
        self,
        config: DashboardConfig | None = None,
        session: requests.Session | None = None,
    ) -> None:

        self.config = config or DashboardConfig.from_env()

        self._owns_session = session is None

        self.session = (
            session if session is not None
            else requests.Session()
        )

        self.base_url = self.config.api_base_url.rstrip("/")

    def close(self) -> None:

        if self._owns_session:
            self.session.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> dict[str, Any] | list[Any]:

        url = f"{self.base_url}/{path.lstrip('/')}"

        read_timeout = (
            timeout if timeout is not None
            else self.config.request_timeout
        )

        try:

            response = self.session.request(
                method=method,
                url=url,
                timeout=(
                    self.config.connect_timeout,
                    read_timeout,
                ),
                allow_redirects=False,
                **kwargs,
            )

        except requests.exceptions.Timeout as exc:

            raise APITimeoutError(
                "The backend request timed out."
            ) from exc

        except requests.exceptions.ConnectionError as exc:

            raise APIConnectionError(
                "Unable to connect to the ReconFlow backend."
            ) from exc

        except requests.exceptions.RequestException as exc:

            raise DashboardAPIError(
                "The backend request failed."
            ) from exc

        if not 200 <= response.status_code < 300:

            self._raise_http_error(response)

        try:

            payload = response.json()

        except ValueError as exc:

            raise APIResponseError(
                "The backend returned invalid JSON.",
                status_code=response.status_code,
            ) from exc

        if not isinstance(payload, (dict, list)):

            raise APIResponseError(
                "Unexpected backend response structure.",
                status_code=response.status_code,
            )

        return payload

    @staticmethod
    def _raise_http_error(
        response: requests.Response,
    ) -> None:

        status_code = response.status_code

        message = f"Backend request failed ({status_code})."

        code = None
        field = None
        ingestion_record = None

        try:

            payload = response.json()

        except ValueError:

            payload = {}

        if isinstance(payload, dict):

            error = payload.get("error")

            if isinstance(error, dict):

                if isinstance(error.get("message"), str):
                    message = error["message"]

                if isinstance(error.get("code"), str):
                    code = error["code"]

                if isinstance(error.get("field"), str):
                    field = error["field"]

            elif isinstance(payload.get("detail"), str):

                message = payload["detail"]

            elif isinstance(payload.get("detail"), list):

               message = "Request validation failed."

        if (
            status_code in (409, 500)
            and isinstance(payload, dict)
        ):

            record = payload.get("record")

            expected_status = (
                "CONFLICT"
                if status_code == 409
                else "FAILED"
            )

            if (
                isinstance(record, dict)
                and record.get("status") == expected_status
                and isinstance(
                    record.get("ingestion_id"),
                    str,
                )
            ):

                ingestion_record = record.copy()

                ingestion_record["error_message"] = (
                    "Document conflicts with an existing record."
                    if status_code == 409
                    else "Document processing failed."
                )

        if status_code in (400, 413, 415, 422):

            exception_class = APIValidationError

        elif status_code == 404:

            exception_class = APINotFoundError

        elif status_code == 409:

            exception_class = APIConflictError

        elif 500 <= status_code <= 599:

            exception_class = APIServerError

            message = "An internal backend error occurred."

        else:

            exception_class = DashboardAPIError

        raise exception_class(
            message,
            status_code=status_code,
            code=code,
            field=field,
            ingestion_record=ingestion_record,
        )

    @staticmethod
    def _encode_id(value: str) -> str:

        value = value.strip()

        if not value or value in (".", ".."):
            raise ValueError("Invalid record ID")

        if "/" in value or "\\" in value:
            raise ValueError("Invalid record ID")

        return quote(value, safe="")

    def _pagination_params(
        self,
        limit: int | None = None,
        offset: int = 0,
        **filters: Any,
    ) -> dict[str, Any]:

        if limit is None:
            limit = self.config.page_size

        if not 1 <= limit <= 100:
            raise ValueError(
                "Limit must be between 1 and 100"
            )

        if offset < 0:
            raise ValueError(
                "Offset cannot be negative"
            )

        params = {
            "limit": limit,
            "offset": offset,
        }

        params.update({
            key: value
            for key, value in filters.items()
            if value is not None
        })

        return params

    def _request_object(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> dict[str, Any]:

        payload = self._request(
            method,
            path,
            **kwargs,
        )

        if not isinstance(payload, dict):
            raise APIResponseError(
                "Expected an object response."
            )

        return payload

    def _request_list(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> list[Any]:

        payload = self._request(
            method,
            path,
            **kwargs,
        )

        if not isinstance(payload, list):
            raise APIResponseError(
                "Expected a list response."
            )

        return payload

    def get_health(self) -> dict[str, Any]:

        return self._request_object(
            "GET",
            "/health",
        )

    def upload_document(
        self,
        file_name: str,
        file_content: bytes,
        content_type: str,
    ) -> dict[str, Any]:

        if not file_name.strip():
            raise ValueError(
                "File name cannot be empty"
            )

        if not file_content:
            raise ValueError(
                "File content cannot be empty"
            )

        files = {
            "file": (
                file_name,
                file_content,
                content_type,
            )
        }

        return self._request_object(
            "POST",
            "/api/v1/documents/upload",
            files=files,
            timeout=self.config.upload_timeout,
        )

    def list_ingestions(
        self,
        *,
        status: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:

        return self._request_object(
            "GET",
            "/api/v1/ingestions",
            params=self._pagination_params(
                limit,
                offset,
                status=status,
            ),
        )

    def get_ingestion(
        self,
        ingestion_id: str,
    ) -> dict[str, Any]:

        ingestion_id = self._encode_id(
            ingestion_id
        )

        return self._request_object(
            "GET",
            f"/api/v1/ingestions/{ingestion_id}",
        )

    def get_purchase_order(
        self,
        po_id: str,
    ) -> dict[str, Any]:

        po_id = self._encode_id(po_id)

        return self._request_object(
            "GET",
            f"/api/v1/purchase-orders/{po_id}",
        )

    def get_goods_receipt(
        self,
        receipt_id: str,
    ) -> dict[str, Any]:

        receipt_id = self._encode_id(receipt_id)

        return self._request_object(
            "GET",
            f"/api/v1/goods-receipts/{receipt_id}",
        )

    def get_invoice(
        self,
        invoice_id: str,
    ) -> dict[str, Any]:

        invoice_id = self._encode_id(invoice_id)

        return self._request_object(
            "GET",
            f"/api/v1/invoices/{invoice_id}",
        )

    def reconcile_invoice(
        self,
        invoice_id: str,
    ) -> dict[str, Any]:

        invoice_id = self._encode_id(invoice_id)

        return self._request_object(
            "POST",
            f"/api/v1/reconciliation/{invoice_id}",
            timeout=self.config.reconciliation_timeout,
        )

    def reconcile_batch(
        self,
        invoice_ids: list[str] | None = None,
    ) -> dict[str, Any]:

        return self._request_object(
            "POST",
            "/api/v1/reconciliation/batch",
            json={"invoice_ids": invoice_ids},
            timeout=self.config.reconciliation_timeout,
        )

    def get_reconciliation(
        self,
        invoice_id: str,
    ) -> dict[str, Any]:

        invoice_id = self._encode_id(invoice_id)

        return self._request_object(
            "GET",
            f"/api/v1/reconciliation/{invoice_id}",
        )

    def get_reconciliation_history(
        self,
        invoice_id: str,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:

        invoice_id = self._encode_id(invoice_id)

        return self._request_object(
            "GET",
            f"/api/v1/reconciliation/{invoice_id}/history",
            params=self._pagination_params(
                limit,
                offset,
            ),
        )

    def investigate_invoice(
        self,
        invoice_id: str,
        question: str | None = None,
    ) -> dict[str, Any]:

        return self._request_object(
            "POST",
            "/api/v1/investigations",
            json={
                "invoice_id": invoice_id,
                "question": question,
            },
            timeout=self.config.investigation_timeout,
        )

    def get_investigation(
        self,
        investigation_id: str,
    ) -> dict[str, Any]:

        investigation_id = self._encode_id(
            investigation_id
        )

        return self._request_object(
            "GET",
            f"/api/v1/investigations/{investigation_id}",
        )

    def list_investigations(
        self,
        *,
        status: str | None = None,
        review_status: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:

        return self._request_object(
            "GET",
            "/api/v1/investigations",
            params=self._pagination_params(
                limit,
                offset,
                status=status,
                review_status=review_status,
            ),
        )

    def list_invoice_investigations(
        self,
        invoice_id: str,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:

        invoice_id = self._encode_id(invoice_id)

        return self._request_object(
            "GET",
            f"/api/v1/invoices/{invoice_id}/investigations",
            params=self._pagination_params(
                limit,
                offset,
            ),
        )

    def submit_review(
        self,
        investigation_id: str,
        *,
        reviewer_id: str,
        decision: str,
        comment: str | None = None,
    ) -> dict[str, Any]:

        investigation_id = self._encode_id(
            investigation_id
        )

        if decision not in (
            "APPROVED",
            "REJECTED",
        ):
            raise ValueError(
                "Invalid review decision"
            )

        return self._request_object(
            "POST",
            f"/api/v1/investigations/{investigation_id}/reviews",
            json={
                "reviewer_id": reviewer_id,
                "decision": decision,
                "comment": comment,
            },
        )

    def list_reviews(
        self,
        investigation_id: str,
    ) -> list[Any]:

        investigation_id = self._encode_id(
            investigation_id
        )

        return self._request_list(
            "GET",
            f"/api/v1/investigations/{investigation_id}/reviews",
        )

    def list_invoices(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:

        return self._request_object(
            "GET",
            "/api/v1/invoices",
            params=self._pagination_params(
                limit,
                offset,
            ),
        )

    def list_reconciliation_results(
        self,
        *,
        status: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:

        return self._request_object(
            "GET",
            "/api/v1/reconciliation/results",
            params=self._pagination_params(
                limit,
                offset,
                status=status,
            ),
        )

    def list_reconciliation_runs(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict[str, Any]:

        return self._request_object(
            "GET",
            "/api/v1/reconciliation/runs",
            params=self._pagination_params(
                limit,
                offset,
            ),
        )

    def get_reconciliation_summary(
        self,
    ) -> dict[str, Any]:

        return self._request_object(
            "GET",
            "/api/v1/reconciliation/summary",
        )