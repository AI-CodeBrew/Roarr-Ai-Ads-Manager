"""Deterministic Meta funnel diagnosis helpers (Brand Manager–style).

    from roarr.diagnose import first_bottleneck, waste_rank

Pure Python — no platform calls. Rates are fractions in [0, 1]. Missing steps use None.
"""

from __future__ import annotations

from typing import Any

__all__ = ["DEFAULT_BENCHMARKS", "first_bottleneck", "waste_rank"]

# Conservative e-comm defaults (fraction of previous step). Override per category when known.
DEFAULT_BENCHMARKS: dict[str, float] = {
    "view_content": 0.45,  # of landing / link clicks that view product
    "add_to_cart": 0.08,  # of view content (or of clicks if VC missing)
    "checkout": 0.45,  # of add to cart
    "purchase": 0.55,  # of initiate checkout
}

_STEP_ORDER = ("view_content", "add_to_cart", "checkout", "purchase")

_STEP_LABEL = {
    "view_content": "View content (product interest after click)",
    "add_to_cart": "Add to cart",
    "checkout": "Initiate checkout",
    "purchase": "Purchase",
}


def first_bottleneck(
    rates: dict[str, float | None],
    benchmarks: dict[str, float] | None = None,
    *,
    min_gap: float = 0.15,
) -> dict[str, Any]:
    """Return the first funnel step below benchmark.

    ``rates`` keys: view_content, add_to_cart, checkout, purchase — each the conversion rate
    from the previous step (0–1), or None if unknown. ``min_gap`` is relative: flag when
    rate < benchmark * (1 - min_gap) so tiny misses don't dominate.

    Walks top → bottom; first failing step wins. Lower steps are often symptoms.
    """
    bench = {**DEFAULT_BENCHMARKS, **(benchmarks or {})}
    checked: list[dict[str, Any]] = []
    for step in _STEP_ORDER:
        rate = rates.get(step)
        b = bench.get(step)
        if rate is None or b is None:
            checked.append({"step": step, "rate": rate, "benchmark": b, "status": "skipped"})
            continue
        try:
            r = float(rate)
            bv = float(b)
        except (TypeError, ValueError):
            checked.append({"step": step, "rate": rate, "benchmark": b, "status": "skipped"})
            continue
        threshold = bv * (1.0 - min_gap)
        gap = bv - r
        ok = r >= threshold
        row = {
            "step": step,
            "label": _STEP_LABEL[step],
            "rate": round(r, 4),
            "benchmark": round(bv, 4),
            "gap": round(gap, 4),
            "status": "ok" if ok else "below",
        }
        checked.append(row)
        if not ok:
            return {
                "step": step,
                "label": _STEP_LABEL[step],
                "rate": round(r, 4),
                "benchmark": round(bv, 4),
                "gap": round(gap, 4),
                "message": (
                    f"First bottleneck: {_STEP_LABEL[step]} at {r:.0%} "
                    f"(benchmark ~{bv:.0%}, gap {gap:.0%}). Fix this before lower-funnel tweaks."
                ),
                "checked": checked,
            }
    return {
        "step": None,
        "label": None,
        "rate": None,
        "benchmark": None,
        "gap": None,
        "message": "No funnel step clearly below benchmark; look at creative fatigue, CPA vs break-even, or tracking.",
        "checked": checked,
    }


def waste_rank(
    rows: list[dict[str, Any]],
    *,
    break_even_cpa: float | None = None,
    break_even_roas: float | None = None,
    spend_key: str = "spend",
    cpa_key: str = "cpa",
    roas_key: str = "roas",
    name_key: str = "name",
    id_key: str = "id",
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Rank entities with spend that miss break-even CPA and/or ROAS.

    Each row needs spend and either cpa or roas. ``gap_score`` ≈ spend × relative miss so
    large-spend offenders rank first. Returns at most ``limit`` rows, worst first.
    """
    ranked: list[dict[str, Any]] = []
    for raw in rows:
        try:
            spend = float(raw.get(spend_key) or 0)
        except (TypeError, ValueError):
            continue
        if spend <= 0:
            continue
        cpa = raw.get(cpa_key)
        roas = raw.get(roas_key)
        try:
            cpa_f = float(cpa) if cpa is not None else None
        except (TypeError, ValueError):
            cpa_f = None
        try:
            roas_f = float(roas) if roas is not None else None
        except (TypeError, ValueError):
            roas_f = None

        miss = False
        rel = 0.0
        reason_parts: list[str] = []
        if break_even_cpa is not None and cpa_f is not None and break_even_cpa > 0 and cpa_f > break_even_cpa:
            miss = True
            rel = max(rel, (cpa_f - break_even_cpa) / break_even_cpa)
            reason_parts.append(f"CPA {cpa_f:.2f} > break-even {break_even_cpa:.2f}")
        if break_even_roas is not None and roas_f is not None and break_even_roas > 0 and roas_f < break_even_roas:
            miss = True
            rel = max(rel, (break_even_roas - roas_f) / break_even_roas)
            reason_parts.append(f"ROAS {roas_f:.2f} < break-even {break_even_roas:.2f}")
        if not miss:
            continue
        ranked.append(
            {
                "id": raw.get(id_key),
                "name": raw.get(name_key),
                "spend": round(spend, 2),
                "cpa": round(cpa_f, 2) if cpa_f is not None else None,
                "roas": round(roas_f, 2) if roas_f is not None else None,
                "gap_score": round(spend * rel, 2),
                "reason": "; ".join(reason_parts),
            }
        )
    ranked.sort(key=lambda r: r["gap_score"], reverse=True)
    return ranked[:limit]
