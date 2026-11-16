"""What a workspace member may do.

Access is per area, each with a level. A role is a preset; a member can also carry their own
per-area overrides ("custom access"), so an admin can open or close one area for one person.

    chat          none | read | write   conversations: read them, or also message the agent
    approvals     none | write          approve or reject changes to the store and ad account
    integrations  none | read | write   store and ad account connections
    knowledge     none | read | write   the store profile and the agent's notes
    usage         none | read           plan credits and usage figures

Owners and admins always have everything, and only they manage the team.
"""

from typing import Any

LEVELS = {"none": 0, "read": 1, "write": 2}
AREAS: dict[str, tuple[str, ...]] = {
    "chat": ("none", "read", "write"),
    "approvals": ("none", "write"),
    "integrations": ("none", "read", "write"),
    "knowledge": ("none", "read", "write"),
    "usage": ("none", "read"),
}
FULL = {"chat": "write", "approvals": "write", "integrations": "write", "knowledge": "write", "usage": "read"}
PRESETS: dict[str, dict[str, str]] = {
    "owner": FULL,
    "admin": FULL,
    # "Editor" in the UI: works with the agent day to day, but doesn't touch the connections.
    "member": {"chat": "write", "approvals": "write", "integrations": "read", "knowledge": "write", "usage": "read"},
    "viewer": {"chat": "read", "approvals": "none", "integrations": "read", "knowledge": "read", "usage": "read"},
}
MANAGERS = ("owner", "admin")
ASSIGNABLE_ROLES = ("admin", "member", "viewer")


def clean_overrides(raw: dict[str, Any] | None) -> dict[str, str] | None:
    """Validate custom access sent by the UI. Raises ValueError on an unknown area or level."""
    if not raw:
        return None
    out: dict[str, str] = {}
    for area, level in raw.items():
        if area not in AREAS or level not in AREAS[area]:
            raise ValueError(f"Unknown access: {area}={level}")
        out[area] = level
    return out


def effective(role: str, overrides: dict[str, Any] | None) -> dict[str, str]:
    """A member's access in every area: the role's preset, then their own overrides."""
    if role in MANAGERS:
        return dict(FULL)
    access = dict(PRESETS.get(role, PRESETS["viewer"]))
    for area, level in (overrides or {}).items():
        if area in AREAS and level in AREAS[area]:
            access[area] = level
    return access


def allows(role: str, overrides: dict[str, Any] | None, area: str, level: str) -> bool:
    return LEVELS[effective(role, overrides)[area]] >= LEVELS[level]
