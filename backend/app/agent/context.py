from dataclasses import dataclass


@dataclass(frozen=True)
class RunContext:
    """Per-run identity, passed to the graph as `context=` and readable from tools via ToolRuntime.

    Tools must take workspace / user identity from here — never from model-provided arguments.
    """

    workspace_id: str
    conversation_id: str
    user_id: str
    run_id: str
    sandbox_token: str = ""  # data-proxy capability for code in the sandbox; expires with the run
