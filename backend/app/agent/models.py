"""Build a LangChain chat model for a catalog model id ("provider:model")."""

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage

from app.agent.catalog import BY_PROVIDER, api_key, normalize_model_id
from app.config import Settings, get_settings


def make_model(
    model_id: str | None = None, settings: Settings | None = None, *, reasoning_effort: str | None = None
) -> BaseChatModel:
    """`reasoning_effort` overrides the configured OpenAI effort (the directors run at medium)."""
    s = settings or get_settings()
    model_id = normalize_model_id(model_id or s.model)
    provider, _, name = model_id.partition(":")

    if provider == "scripted":
        from app.agent.scripted import ScriptedDemoModel

        return ScriptedDemoModel(delay=s.scripted_delay)

    if provider not in BY_PROVIDER:
        raise ValueError(f"Unknown model provider '{provider}'")
    key = api_key(BY_PROVIDER[provider], s)

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        kwargs: dict[str, Any] = {"max_tokens": s.model_max_tokens}
        if s.anthropic_thinking == "adaptive":
            kwargs["thinking"] = {"type": "adaptive"}
        elif s.anthropic_thinking == "enabled":
            kwargs["thinking"] = {"type": "enabled", "budget_tokens": s.anthropic_thinking_budget}
        return ChatAnthropic(model=name, api_key=key, **kwargs)  # type: ignore[arg-type]

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        reasoning: dict[str, Any] = {"effort": reasoning_effort or s.openai_reasoning_effort}
        if s.openai_reasoning_summary:
            reasoning["summary"] = "auto"
        return ChatOpenAI(model=name, api_key=key, use_responses_api=True, reasoning=reasoning)  # type: ignore[arg-type]

    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=name, api_key=key, include_thoughts=s.gemini_include_thoughts)

    if provider == "deepseek":
        return DeepSeekWithReasoning(
            model=name,
            api_key=key,  # type: ignore[arg-type]
            extra_body={"thinking": {"type": "enabled" if s.deepseek_thinking else "disabled"}},
        )

    raise ValueError(f"Unsupported provider '{provider}'")


def _deepseek_base() -> type:
    from langchain_deepseek import ChatDeepSeek

    return ChatDeepSeek


class DeepSeekWithReasoning(_deepseek_base()):  # type: ignore[misc]
    """ChatDeepSeek that sends `reasoning_content` back on assistant turns.

    In thinking mode DeepSeek requires the previous turns' reasoning to be passed back
    during tool-calling loops (otherwise 400). langchain-deepseek keeps it in
    `additional_kwargs` but drops it from the request; this puts it back.
    """

    def _get_request_payload(self, input_: Any, *, stop: list[str] | None = None, **kwargs: Any) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        messages = self._convert_input(input_).to_messages()
        if len(messages) == len(payload["messages"]):
            for src, dst in zip(messages, payload["messages"], strict=True):
                if isinstance(src, AIMessage) and dst.get("role") == "assistant":
                    reasoning = src.additional_kwargs.get("reasoning_content")
                    if reasoning:
                        dst["reasoning_content"] = reasoning
        return payload
