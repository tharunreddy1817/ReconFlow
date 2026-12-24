from collections import deque
from copy import deepcopy
from typing import Any

from app.agent.providers.base import (
    BaseLLMProvider,
    ProviderError,
    ProviderRequestError,
    ProviderResponse,
)


class MockProvider(BaseLLMProvider):

    def __init__(
        self,
        responses: list[
            ProviderResponse | ProviderError
        ],
    ):

        self._responses = deque(responses)

        self.requests: list[
            dict[str, Any]
        ] = []

    @property
    def request_count(self) -> int:

        return len(self.requests)

    @property
    def remaining_responses(self) -> int:

        return len(self._responses)

    def generate(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> ProviderResponse:

        self.requests.append({
            "messages": deepcopy(messages),
            "tools": deepcopy(tools),
        })

        if not self._responses:

            raise ProviderRequestError(
                "No scripted mock responses remaining"
            )

        response = self._responses.popleft()

        if isinstance(response, ProviderError):

            raise response

        return response.model_copy(deep=True)