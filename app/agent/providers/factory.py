from app.agent.config import AgentConfig

from app.agent.providers.base import (
    BaseLLMProvider,
    ProviderConfigurationError,
)

from app.agent.providers.openai_provider import (
    OpenAIProvider,
)


def create_provider(
    config: AgentConfig,
) -> BaseLLMProvider:

    provider_name = (
        config.provider.strip().lower()
    )

    if provider_name == "openai":

        return OpenAIProvider(config)

    raise ProviderConfigurationError(
        "Unsupported LLM provider"
    )