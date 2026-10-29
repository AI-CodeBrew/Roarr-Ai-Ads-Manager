"""Agent middleware."""

from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, BaseMessage

PROVIDER_KEY = "kluck_provider"


def _text_only(msg: AIMessage) -> AIMessage:
    content = msg.content
    if isinstance(content, list):
        content = "".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return AIMessage(
        content=content,
        tool_calls=msg.tool_calls,
        id=msg.id,
        name=msg.name,
        response_metadata={PROVIDER_KEY: msg.response_metadata.get(PROVIDER_KEY)},
    )


class ProviderHistoryMiddleware(AgentMiddleware):
    """Lets a conversation switch models between turns.

    Each provider stores its own reasoning artefacts on assistant messages (Anthropic
    thinking blocks with signatures, OpenAI reasoning items, Gemini thought signatures,
    DeepSeek reasoning_content). They're required when talking to the same provider and
    rejected by the others. We stamp every reply with the provider that produced it and,
    before each call, reduce other providers' replies to plain text + tool calls.
    """

    def __init__(self, provider: str) -> None:
        super().__init__()
        self.provider = provider

    def _clean(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        return [
            _text_only(m) if isinstance(m, AIMessage) and m.response_metadata.get(PROVIDER_KEY) != self.provider else m
            for m in messages
        ]

    def _stamp(self, response: ModelResponse) -> ModelResponse:
        for m in response.result:
            if isinstance(m, AIMessage):
                m.response_metadata[PROVIDER_KEY] = self.provider
        return response

    def wrap_model_call(self, request: ModelRequest, handler: Callable[[ModelRequest], ModelResponse]) -> ModelResponse:
        return self._stamp(handler(request.override(messages=self._clean(request.messages))))

    async def awrap_model_call(
        self, request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]
    ) -> Any:
        return self._stamp(await handler(request.override(messages=self._clean(request.messages))))
