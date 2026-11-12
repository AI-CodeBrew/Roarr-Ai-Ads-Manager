"""Agent tools.

Reading platform data happens in the sandbox (`execute` + the `roarr` SDK), not here.
Tools here run on the host: asking the merchant questions, web research (Exa), assets
(documents and images, shown in the asset panel), and changes to the merchant's platforms,
which always pause for approval.

Every tool reads identity from `ToolRuntime[RunContext]`, never from model arguments.
Tools that need a connected account are marked `@requires_connector("shopify")` and
stay hidden until that account is connected.
"""

from langchain_core.tools import BaseTool

from app.config import Settings, get_settings
from app.tools.assets import create_document, read_document, update_document
from app.tools.creative import view_image
from app.tools.image_plans import get_image_plan, render_image_plan, save_image_plan
from app.tools.images import generate_image
from app.tools.meta_creatives import meta_upload_creative
from app.tools.platform_writes import meta_write, shopify_write
from app.tools.questions import ask_question
from app.tools.registry import requires_connector
from app.tools.video_plans import get_video_plan, render_video_plan, save_video_plan
from app.tools.videos import generate_video, view_video
from app.tools.web import web_fetch, web_search

__all__ = [
    "WRITE_TOOLS",
    "MAIN_ONLY_TOOLS",
    "read_tools",
    "image_director_tools",
    "video_director_tools",
    "all_tools",
    "requires_connector",
]

WRITE_TOOLS: list[BaseTool] = [shopify_write, meta_write]  # always require approval
MAIN_ONLY_TOOLS: list[BaseTool] = [ask_question]  # talks to the merchant; subagents work from their brief


def _web(s: Settings) -> list[BaseTool]:
    return [web_search, web_fetch] if s.exa_api_key else []


def read_tools(settings: Settings | None = None) -> list[BaseTool]:
    """Tools that don't change merchant platforms; safe for subagents. Document assets and view_image are
    always available; web tools need EXA_API_KEY."""
    s = settings or get_settings()
    return [create_document, update_document, read_document, view_image, *_web(s)]


def image_director_tools(settings: Settings | None = None) -> list[BaseTool]:
    """The image director's tools (needs OPENAI_API_KEY): it plans images and edits existing ones. It
    doesn't render new plans: that waits for the merchant's approval and is the main agent's call."""
    s = settings or get_settings()
    if not s.openai_api_key:
        return []
    return [view_image, save_image_plan, get_image_plan, generate_image, read_document, *_web(s)]


def video_director_tools(settings: Settings | None = None) -> list[BaseTool]:
    """The video director's tools (needs GEMINI_API_KEY): it plans videos, checks renders, and edits or
    extends existing videos. Rendering a new plan is the main agent's call, after approval."""
    s = settings or get_settings()
    if not s.gemini_api_key:
        return []
    return [view_image, view_video, save_video_plan, get_video_plan, generate_video, read_document, *_web(s)]


def all_tools(settings: Settings | None = None) -> list[BaseTool]:
    """The main agent's tools. Images and videos are planned by the directors; the main agent shows
    their plans and renders them once the merchant approves."""
    s = settings or get_settings()
    images = [get_image_plan, render_image_plan] if s.openai_api_key else []
    videos = [get_video_plan, render_video_plan, view_video] if s.gemini_api_key else []
    # meta_upload_creative only adds a file to the ad account's media library (no approval); the creative and
    # ad that use it go through meta_write.
    return [*MAIN_ONLY_TOOLS, *read_tools(s), *images, *videos, meta_upload_creative, *WRITE_TOOLS]
