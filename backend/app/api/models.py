from typing import Any

from fastapi import APIRouter

from app.agent import catalog
from app.api.deps import CurrentUser

router = APIRouter(tags=["models"])


@router.get("/models")
async def list_models(_user: CurrentUser, refresh: bool = False) -> dict[str, Any]:
    """Providers and models the merchant can pick, with each provider's key status. No provider is
    called here: a provider is checked only when a chat uses one of its models."""
    if refresh:
        catalog.clear_cache()
    return await catalog.catalog()
