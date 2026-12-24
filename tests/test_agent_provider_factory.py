from unittest.mock import MagicMock

import pytest

from app.agent.config import AgentConfig

from app.agent.providers.base import (
    ProviderConfigurationError,
)

from app.agent.providers.factory import (
    create_provider,
)


@pytest.mark.parametrize(
    "provider_name",
    [
        "openai",
        "OPENAI",
        " OpenAI ",
    ],
)
def test_create_openai_provider(
    monkeypatch,
    provider_name,
):

    constructor = MagicMock()

    monkeypatch.setattr(
        "app.agent.providers.factory.OpenAIProvider",
        constructor,
    )

    config = AgentConfig(
        provider=provider_name,
        model_name="test-model",
    )

    result = create_provider(config)

    constructor.assert_called_once_with(
        config
    )

    assert result is constructor.return_value


def test_unsupported_provider():

    config = AgentConfig(
        provider="unsupported",
        model_name="test-model",
    )

    with pytest.raises(
        ProviderConfigurationError
    ):

        create_provider(config)