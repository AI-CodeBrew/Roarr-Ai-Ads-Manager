"""Document assets: `create_document`, `update_document`, `read_document`.

Documents are markdown the merchant keeps: plans, briefs, reports, ad copy sets, emails. They
open in the asset panel next to the chat (never inline). Updates edit the document in place.
Images are assets too; `generate_image` creates them.
"""

import uuid
from typing import Annotated

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.agent.context import RunContext
from app.db.session import SessionLocal
from app.services import assets as asset_svc

MAX_CHARS = 200_000
SHOWN = (
    "The merchant sees it in the asset panel next to the chat. Don't repeat its content in your reply: "
    "say in a sentence or two what it is and what to look at."
)


def _user(ctx: RunContext) -> uuid.UUID | None:
    return uuid.UUID(ctx.user_id) if ctx.user_id and ctx.user_id != "None" else None


class Edit(BaseModel):
    old_text: str = Field(description="Exact text currently in the document; must appear exactly once.")
    new_text: str = Field(description="Replacement text (empty to delete).")


@tool
async def create_document(
    title: Annotated[str, "Short, specific title, e.g. 'Q4 Meta ads plan' or 'Serum launch email'."],
    content: Annotated[str, "The full document in markdown."],
    runtime: ToolRuntime[RunContext],
) -> str:
    """Create a document asset: anything the merchant will keep, reuse or share — a plan, brief,
    report, analysis write-up, ad copy set, email or landing-page copy, SOP. Write it in markdown with
    headings, lists and tables where they help. It opens in the asset panel beside the chat.

    Use this instead of writing long deliverables into your reply. Short answers stay in the reply.
    To change it later, use `update_document` (edits it in place), not a new document."""
    if not content.strip():
        return "The document is empty; write its content first."
    if len(content) > MAX_CHARS:
        return f"The document is too long ({len(content):,} characters; the limit is {MAX_CHARS:,}). Split it."
    ctx = runtime.context
    async with SessionLocal() as db:
        asset, file = await asset_svc.create_asset(
            db,
            workspace_id=uuid.UUID(ctx.workspace_id),
            conversation_id=uuid.UUID(ctx.conversation_id),
            created_by=_user(ctx),
            kind="document",
            title=title,
            data=content.encode(),
            content_type="text/markdown",
            meta={"run_id": ctx.run_id},
        )
    await asset_svc.announce(asset, file, created=True)
    return f'Created document "{asset.title}" (asset id {asset.id}). {SHOWN}'


@tool
async def update_document(
    asset_id: Annotated[str, "Id of the document asset to change."],
    runtime: ToolRuntime[RunContext],
    edits: Annotated[
        list[Edit] | None, "Targeted replacements, applied in order. Prefer this for small changes."
    ] = None,
    content: Annotated[str | None, "The complete new document, for a rewrite. Use either this or edits."] = None,
    title: Annotated[str | None, "A new title, if it should change."] = None,
) -> str:
    """Change a document asset in place: the merchant sees the updated document (no copies or versions
    are kept). Use `edits` for targeted changes (each `old_text` must match the current text exactly,
    once) or `content` to replace the whole document."""
    if (edits is None) == (content is None):
        return "Pass either `edits` or `content`."
    ctx = runtime.context
    workspace_id = uuid.UUID(ctx.workspace_id)
    async with SessionLocal() as db:
        asset = await asset_svc.get_asset(db, asset_id, workspace_id)
        if asset is None or asset.kind != "document":
            return f"No document with asset id {asset_id} in this workspace."
        _, data = await asset_svc.read_current(db, asset)
        text = data.decode()
        if content is not None:
            new = content
        else:
            new = text
            for i, e in enumerate(edits or [], 1):
                edit = e if isinstance(e, Edit) else Edit.model_validate(e)
                count = new.count(edit.old_text) if edit.old_text else 0
                if count != 1:
                    problem = "isn't in the document" if count == 0 else f"appears {count} times"
                    return (
                        f"Edit {i}: old_text {problem}; nothing was changed. Use text that appears exactly once "
                        "(read it with read_document if unsure)."
                    )
                new = new.replace(edit.old_text, edit.new_text, 1)
        if not new.strip():
            return "That would leave the document empty; nothing was changed."
        if len(new) > MAX_CHARS:
            return f"The document would be too long ({len(new):,} characters; the limit is {MAX_CHARS:,})."
        if new == text and not title:
            return "No change: the document already has that content."
        file = await asset_svc.replace_current(
            db,
            asset,
            data=new.encode(),
            content_type="text/markdown",
            created_by=_user(ctx),
            title=title,
            meta={"run_id": ctx.run_id},
        )
    await asset_svc.announce(asset, file, created=False)
    return f'Updated document "{asset.title}" (asset id {asset.id}). {SHOWN}'


@tool
async def read_document(asset_id: Annotated[str, "Id of the document asset."], runtime: ToolRuntime[RunContext]) -> str:
    """Read the current content of a document asset (e.g. before editing one from earlier in the chat)."""
    async with SessionLocal() as db:
        asset = await asset_svc.get_asset(db, asset_id, uuid.UUID(runtime.context.workspace_id))
        if asset is None or asset.kind != "document":
            return f"No document with asset id {asset_id} in this workspace."
        _, data = await asset_svc.read_current(db, asset)
    return f'# Document "{asset.title}" (asset id {asset.id})\n\n{data.decode()}'
