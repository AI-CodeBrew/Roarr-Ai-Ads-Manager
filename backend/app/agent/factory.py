"""Builds the Deep Agent graph. The only module that wires `deepagents` together."""

import logging
from pathlib import Path
from typing import Any

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from deepagents.middleware.subagents import GENERAL_PURPOSE_SUBAGENT
from langchain.agents.middleware import TodoListMiddleware
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore

from app.agent.catalog import BY_MODEL, BY_PROVIDER, api_key, normalize_model_id, provider_of, supports_vision
from app.agent.context import RunContext
from app.agent.middleware import ProviderHistoryMiddleware
from app.agent.models import make_model
from app.agent.subagents import SUBAGENTS
from app.agent.vision import AttachmentMiddleware, PreviewMiddleware
from app.agent.workspace_context import STORE_PROFILE, WorkspaceContextMiddleware
from app.config import get_settings
from app.sandbox.backend import ReadOnlyFilesystemBackend
from app.tools import WRITE_TOOLS, all_tools, image_director_tools, read_tools, video_director_tools

log = logging.getLogger(__name__)
AGENT_DIR = Path(__file__).parent
PROMPTS = AGENT_DIR / "prompts"
SKILLS_DIR = AGENT_DIR / "skills"
IMAGE_SKILLS_DIR = AGENT_DIR / "image_skills"
VIDEO_SKILLS_DIR = AGENT_DIR / "video_skills"
SHARED_SKILLS_DIR = AGENT_DIR / "shared_skills"
MEMORY_FILE = "/memories/AGENTS.md"
IMAGE_DIRECTOR = "image-director"
VIDEO_DIRECTOR = "video-director"
_BRIEF = (
    "Brief it completely (it doesn't see this conversation): what to make and where it runs, the "
    "product (title, the facts that matter, price or a real discount, up to 5 distinct photo URLs), "
    "the market, language and audience, the goal and angle, any words, offer, review, stat or story "
    "the merchant gave (verbatim), references and what to take from them, and the logo. If something "
    "it needs is missing it answers with the questions to ask instead of guessing."
)
IMAGE_DIRECTOR_DESCRIPTION = (
    "Plans and makes images: ads, social posts and Stories, carousels, product shoots, marketplace "
    "listing sets, banners, packaging mockups, moodboards and style guides, and edits to existing "
    "images. For new images it returns a plan (plan id) to show the merchant; nothing renders until "
    "you call render_image_plan after they approve. " + _BRIEF + " To change a plan or an image, give "
    "it the plan id or the image's asset id and the change."
)
VIDEO_DIRECTOR_DESCRIPTION = (
    "Plans and makes videos: UGC (testimonial, unboxing, get-ready-with-me, day in the life, selfie, "
    "podcast), explainers, brand films, product reveals, promo and offer videos, faceless product "
    "videos, any market and language. It writes the story and script and plans the shots as segments "
    "(each up to 10 s, chained for longer videos), and returns a plan (plan id) to show the merchant; "
    "nothing renders until you call render_video_plan after they approve. Also add the length, the "
    "voice (creator on camera, voiceover, or music only) and the mood. " + _BRIEF + " To change a plan "
    "or a video, give it the plan id or the video's asset id and the change."
)

# Changes to merchant platforms always pause for the merchant's decision.
APPROVAL = {"allowed_decisions": ["approve", "reject"]}


def _workspace_namespace(runtime: Any) -> tuple[str, ...]:
    return ("workspaces", runtime.context.workspace_id, "memories")


def build_agent(
    *,
    checkpointer: BaseCheckpointSaver,
    store: BaseStore,
    model_id: str = "openai:gpt-6-luna",
    model: Any = None,
    sandbox: Any = None,
    director_model: Any = None,
    extra_tools: list[Any] | None = None,
) -> Any:
    """Compile the main agent for one chat model. Agents share state through the checkpointer,
    so a conversation can switch models between turns.

    Filesystem the agent sees:
      /...             the conversation's sandbox (code runs here via `execute`), or
                       checkpointed scratch space when the sandbox is off
      /memories/...    per-workspace notes and the store profile, persist across conversations
                       (LangGraph store)
      /skills/...      read-only skill library (progressive disclosure)
    """
    workspace_context = WorkspaceContextMiddleware()
    # Shows the model small previews of images its tools just made or loaded (vision models only).
    previews = PreviewMiddleware(vision=supports_vision(model_id))
    # Subagents can read and analyse (sandbox included) but never change platforms; the
    # built-in general-purpose subagent is declared explicitly so it gets our middleware.
    subagents = [
        {
            **GENERAL_PURPOSE_SUBAGENT,
            "tools": read_tools(),
            "middleware": [workspace_context, previews],
            "skills": ["/skills/"],
        },
        *({**s, "middleware": [*s.get("middleware", []), workspace_context, previews]} for s in SUBAGENTS),
    ]
    director_model, director_id = _director_model(director_model)
    # Directors see product photos as larger previews: labels and details must be readable.
    director_previews = PreviewMiddleware(vision=supports_vision(director_id), max_side=1280)
    for name, description, prompt, tools, library in (
        (IMAGE_DIRECTOR, IMAGE_DIRECTOR_DESCRIPTION, "image_director.md", image_director_tools(), "/image-skills/"),
        (VIDEO_DIRECTOR, VIDEO_DIRECTOR_DESCRIPTION, "video_director.md", video_director_tools(), "/video-skills/"),
    ):
        if tools and director_model is not None:
            subagents.append(
                {
                    "name": name,
                    "description": description,
                    "system_prompt": (PROMPTS / prompt).read_text(),
                    "tools": tools,
                    "model": director_model,
                    "middleware": [workspace_context, director_previews],
                    "skills": [library, "/shared-skills/"],
                }
            )
    backend = CompositeBackend(
        default=sandbox if sandbox is not None else StateBackend(),
        routes={
            "/memories/": StoreBackend(namespace=_workspace_namespace),
            "/skills/": ReadOnlyFilesystemBackend(root_dir=SKILLS_DIR, virtual_mode=True),
            "/image-skills/": ReadOnlyFilesystemBackend(root_dir=IMAGE_SKILLS_DIR, virtual_mode=True),
            "/video-skills/": ReadOnlyFilesystemBackend(root_dir=VIDEO_SKILLS_DIR, virtual_mode=True),
            "/shared-skills/": ReadOnlyFilesystemBackend(root_dir=SHARED_SKILLS_DIR, virtual_mode=True),
        },
    )
    return create_deep_agent(
        model=model or make_model(model_id),
        tools=_dedupe([*all_tools(), *(extra_tools or [])]),  # extra_tools: tests give the main agent more
        system_prompt=(PROMPTS / "main.md").read_text(),
        middleware=[
            TodoListMiddleware(),
            ProviderHistoryMiddleware(provider_of(normalize_model_id(model_id))),
            workspace_context,
            previews,
            AttachmentMiddleware(vision=supports_vision(model_id)),  # shows the merchant's attachments
        ],
        subagents=subagents,
        skills=["/skills/"],
        memory=[MEMORY_FILE, STORE_PROFILE],
        backend=backend,
        interrupt_on={t.name: APPROVAL for t in WRITE_TOOLS},
        checkpointer=checkpointer,
        store=store,
        context_schema=RunContext,
        name="roarr",
    )


def _director_model(override: Any) -> tuple[Any, str | None]:
    """The directors' model and its catalog id: always DIRECTOR_MODEL (with DIRECTOR_REASONING_EFFORT),
    whatever model the chat runs on. If it can't be used (unknown, or its provider's key isn't set),
    the directors are left out rather than run on another model. Tests pass their own `override`."""
    if override is not None:
        return override, None
    s = get_settings()
    model_id = normalize_model_id(s.director_model)
    provider = BY_PROVIDER.get(provider_of(model_id))
    if provider is None or model_id not in BY_MODEL:
        log.error("DIRECTOR_MODEL %r isn't a known model; the image and video directors are off", s.director_model)
        return None, None
    if provider.env_var and not api_key(provider, s):
        log.error(
            "DIRECTOR_MODEL is %s but %s isn't set; the image and video directors are off", model_id, provider.env_var
        )
        return None, None
    return make_model(model_id, reasoning_effort=s.director_reasoning_effort), model_id


def _dedupe(tools: list[Any]) -> list[Any]:
    seen: set[str] = set()
    return [t for t in tools if not (t.name in seen or seen.add(t.name))]
