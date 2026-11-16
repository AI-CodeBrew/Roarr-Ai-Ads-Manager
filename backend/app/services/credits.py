"""Merchant-facing credits (NicheNet / Brand Manager style).

True spend stays in USD on `runs.usage`. Merchants see credits only:
  credits = round(cost_usd * CREDITS_PER_USD, 2)

Admins see USD. Platform staff grant a `credits_granted` allotment per user;
used credits are derived from that user's run costs.
"""

from __future__ import annotations

from typing import Any

# $1 of list-price usage ≈ 100 credits (same order of magnitude as Brand Manager).
CREDITS_PER_USD = 100.0
# Allotment when an admin creates or approves a merchant (admin can change anytime).
DEFAULT_SIGNUP_CREDITS = 500


def usd_to_credits(usd: float | int | None) -> float:
    return round(float(usd or 0) * CREDITS_PER_USD, 2)


def credits_snapshot(*, granted: int, used_usd: float) -> dict[str, Any]:
    used = usd_to_credits(used_usd)
    granted_i = int(granted or 0)
    return {
        "credits_granted": granted_i,
        "credits_used": used,
        "credits_remaining": round(granted_i - used, 2),
    }


def merchant_workspace_usage(raw: dict[str, Any], *, granted: int, used_usd_total: float) -> dict[str, Any]:
    """Workspace usage for merchants: credits only, no dollar amounts."""
    snap = credits_snapshot(granted=granted, used_usd=used_usd_total)
    by_model = []
    for row in raw.get("by_model_30d") or []:
        by_model.append(
            {
                "model": row.get("model"),
                "runs": row.get("runs", 0),
                "input_tokens": row.get("input_tokens", 0),
                "output_tokens": row.get("output_tokens", 0),
                "credits": usd_to_credits(row.get("cost_usd")),
            }
        )
    return {
        **snap,
        "credits_used_30d": usd_to_credits(raw.get("cost_usd_30d")),
        "credits_used_total": snap["credits_used"],
        "runs_30d": raw.get("runs_30d", 0),
        "runs_total": raw.get("runs_total", 0),
        "by_model_30d": by_model,
    }
