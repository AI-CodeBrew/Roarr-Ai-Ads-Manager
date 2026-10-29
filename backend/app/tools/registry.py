from collections.abc import Callable

from langchain_core.tools import BaseTool


def requires_connector(provider: str) -> Callable[[BaseTool], BaseTool]:
    """Hide a tool from the model until `provider` is connected (app/agent/workspace_context.py)."""

    def mark(t: BaseTool) -> BaseTool:
        t.metadata = {**(t.metadata or {}), "requires_connector": provider}
        return t

    return mark
