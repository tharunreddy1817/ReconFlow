from app.agent.providers.base import (
    BaseLLMProvider,
    ProviderRequestError,
)


class BudgetControlledProvider(BaseLLMProvider):

    def __init__(
        self,
        provider: BaseLLMProvider,
        max_requests: int,
        max_cost_usd: float,
        input_price_per_million: float,
        output_price_per_million: float,
    ):

        if max_requests <= 0 or max_cost_usd <= 0:
            raise ValueError("Invalid budget limits")

        if min(
            input_price_per_million,
            output_price_per_million,
        ) < 0:
            raise ValueError("Invalid token prices")

        self.provider = provider
        self.max_requests = max_requests
        self.max_cost_usd = max_cost_usd

        self.input_price = input_price_per_million
        self.output_price = output_price_per_million

        self.request_count = 0
        self.failed_requests = 0

        self.input_tokens = 0
        self.output_tokens = 0

    @property
    def estimated_cost_usd(self):

        return (
            self.input_tokens * self.input_price
            + self.output_tokens * self.output_price
        ) / 1_000_000

    @property
    def budget_exhausted(self):

        return (
            self.request_count >= self.max_requests
            or self.estimated_cost_usd >= self.max_cost_usd
        )

    def generate(self, messages, tools):

        if self.budget_exhausted:

            raise ProviderRequestError(
                "Evaluation budget exhausted"
            )

        self.request_count += 1

        try:

            response = self.provider.generate(
                messages=messages,
                tools=tools,
            )

        except Exception:

            self.failed_requests += 1
            raise

        self.input_tokens += response.usage.input_tokens
        self.output_tokens += response.usage.output_tokens

        return response

    def summary(self):

        return {
            "logical_provider_requests": self.request_count,
            "failed_provider_requests": self.failed_requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "estimated_cost_usd": self.estimated_cost_usd,
            "max_requests": self.max_requests,
            "max_cost_usd": self.max_cost_usd,
            "budget_exhausted": self.budget_exhausted,
        }