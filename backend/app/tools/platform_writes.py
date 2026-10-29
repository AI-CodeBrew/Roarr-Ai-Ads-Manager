"""Changes to the merchant's platforms. Every call pauses for the merchant's approval
(see `WRITE_TOOL_NAMES` in app/agent/factory.py) and runs only after they approve."""

import json
import uuid
from typing import Any, Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.agent.context import RunContext
from app.db.session import SessionLocal
from app.integrations.errors import PlatformError
from app.services import platform_data
from app.tools.registry import requires_connector


class Change(BaseModel):
    """One thing that changes, as the merchant would say it. Shown on the approval card."""

    item: str = Field(
        description="What changes, by its real name: \"Ad set 'Eid - Lahore 25-40'\", \"Product 'Glow Serum 30ml'\""
    )
    field: str = Field(description='"Status", "Daily budget", "Price", "Title", "Tags"...')
    before: str | None = Field(
        None, description='The current value as you read it ("Active", "Rs 3,000"); empty for something new'
    )
    after: str = Field(description='The new value in plain words and the store\'s currency ("Paused", "Rs 5,000")')


def _result(fn_result: dict[str, Any] | None = None, error: PlatformError | None = None) -> str:
    if error is not None:
        return json.dumps({"ok": False, "error": error.as_dict()})
    return json.dumps({"ok": True, "data": fn_result}, default=str)[:20_000]


@requires_connector("shopify")
@tool
async def shopify_write(
    mutation: str,
    summary: str,
    reason: str,
    runtime: ToolRuntime[RunContext],
    variables: dict[str, Any] | None = None,
    changes: list[Change] | None = None,
    impact: str = "",
) -> str:
    """Change the merchant's Shopify store with an Admin GraphQL mutation (create/update/delete
    products, prices, inventory, discounts, collections…). It pauses for the merchant's approval on a
    card that shows, in plain words: `summary` (one short line, e.g. "Raise the price of Glow Serum
    30ml"), `changes` (each item by its real name with its before and after values, in the store's
    currency), `reason` (why, in one sentence) and `impact` (what customers will notice, if
    anything). The mutation itself is tucked away under technical details, so the plain words must be
    complete and true: read the current values first. One change per call; real ids; check
    `userErrors` in the result."""
    try:
        async with SessionLocal() as db:
            data = await platform_data.shopify_graphql(
                db, uuid.UUID(runtime.context.workspace_id), query=mutation, variables=variables, allow_write=True
            )
        return _result(data)
    except PlatformError as exc:
        return _result(error=exc)


@requires_connector("meta")
@tool
async def meta_write(
    method: Literal["POST", "DELETE"],
    path: str,
    summary: str,
    reason: str,
    runtime: ToolRuntime[RunContext],
    params: dict[str, Any] | None = None,
    changes: list[Change] | None = None,
    impact: str = "",
) -> str:
    """Change the merchant's Meta ad account through the Graph/Marketing API, e.g. pause an ad
    (POST {ad_id} status=PAUSED) or change a budget (POST {adset_id} daily_budget=<minor units>).
    It pauses for the merchant's approval on a card that shows, in plain words: `summary` (one short
    line, e.g. "Pause the ad 'Serum - UGC 2'"), `changes` (each campaign, ad set or ad by its real name
    with its before and after values; budgets in the account's currency, not minor units), `reason`
    (why, in one sentence, with the numbers behind it) and `impact` (money or delivery: "Spends up to
    Rs 5,000 a day", "Stops delivery today"). The request itself is tucked away under technical
    details, so the plain words must be complete and true: read the current values first. Create new
    campaigns, ad sets and ads with status=PAUSED; activating is a separate, explicit change."""
    try:
        async with SessionLocal() as db:
            data = await platform_data.meta_call(
                db,
                uuid.UUID(runtime.context.workspace_id),
                method=method,
                path=path,
                params=params,
                allow_write=True,
            )
        return _result(data)
    except PlatformError as exc:
        return _result(error=exc)
