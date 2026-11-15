---
name: meta-diagnose
description: Diagnose Meta ads performance from inventory, unit economics and tracking - first funnel bottleneck, wasted spend, learning and creative issues - and rank fixes by money at stake. Use as the diagnose stage of account-audit, or when asked what to fix first in the ad account.
---

# Meta ads diagnose

Goal: turn inventory + economics + tracking into an ordered diagnosis. **First bottleneck wins** —
do not list every possible issue as equal. Read `meta-ads-data` if you have not already. Prefer the
deterministic helper below over hand-wavy funnel talk.

## Inputs you need
- Inventory facts (from `meta-inventory` or equivalent pulls)
- Break-even and target CPA / ROAS from `unit-economics` / store profile
- Tracking verdict (`healthy` / `at risk` / `broken`) from `tracking-audit`

If economics are missing, stop and run or estimate them — say so.

## Budgets
| Thing | Cap |
|-------|-----|
| Extra `execute` beyond inventory | **≤ 3** (helper + any narrow follow-ups) |
| Extra Graph pages | Prefer reusing inventory data; no full re-crawl |
| `web_fetch` | **0** |

## Deterministic first bottleneck (required)
In the sandbox:

```python
from roarr.diagnose import first_bottleneck, waste_rank

# funnel rates as fractions 0-1 from Meta last_30d (or last_7d if spend is new):
# landing_views -> view_content -> add_to_cart -> initiate_checkout -> purchase
# Use omni_* / actions counts; if a step is missing, pass None for that rate.
result = first_bottleneck(
    rates={
        "view_content": vc_rate,       # VC / landing or link clicks — see helper docstring
        "add_to_cart": atc_rate,
        "checkout": ic_rate,
        "purchase": purchase_rate,
    },
    benchmarks=None,  # uses defaults; override for category if you have them
)
print(result)  # {step, rate, benchmark, gap, message}

# Rank spenders below break-even CPA (or ROAS):
print(waste_rank(rows, break_even_cpa=..., break_even_roas=...))
```

Rules baked into the helper (do not invent a different order):
1. Walk the funnel **top → bottom**. The **first** step whose rate is below benchmark is the
   bottleneck. Lower steps are often symptoms.
2. If tracking is **broken**, override: first action is fix tracking (helper still reports funnel
   for context).
3. If spend is near zero, say **insufficient data**, not "ads are fine".

## Also check (after bottleneck)
1. **Profitability**: account CPA / ROAS vs break-even and target. Above break-even with volume →
   scale carefully; below → fix before scaling.
2. **Waste**: campaigns/ad sets/ads with material spend and CPA above break-even or ROAS below
   break-even — list top offenders by spend × gap (`waste_rank`).
3. **Learning**: many ad sets in learning, or budgets fragmented so nothing exits learning.
4. **Creative**: high frequency + falling CTR on old ads with spend (from inventory ages).
5. **Structure**: duplicate testing, broad vs narrow conflict, Advantage+ vs manual confusion —
   only if it explains the bottleneck or waste.
6. **Store vs ads**: if the bottleneck is post-click (ATC / checkout / purchase) and creatives /
   CTR look fine, say the leak may be the store (`store-audit`) — do not pretend Meta settings
   will fix a bad product page.

## Output (for the parent)
Structured payload — not a second long document if `account-audit` is running:
1. `first_bottleneck` (step + rates + benchmark)
2. Profitability vs break-even (one line)
3. Top waste rows (≤ 5)
4. Ordered fixes (≤ 7), each tied to a number
5. What **not** to do yet (e.g. scale while tracking broken)

If the merchant asked only for diagnose (not full audit), then `create_document` titled
"Meta ads diagnosis (<Mon YYYY>)" with the same content, and update `## Ad account`.
