"""Unit economics for an e-commerce store, per order. Pure Python, no platform calls.

    from roarr.economics import unit_economics, sensitivity

    e = unit_economics(aov=4500, cogs=1600, shipping=250, packaging=60,
                       payment_fee_pct=0, cod_fee=0, return_rate=0.22, return_cost=250,
                       target_margin_pct=10)
    print(e.table())
    e.as_dict()     # every number, for the store profile

Model, per *placed* order (what Meta counts as a purchase):
- A share `return_rate` of placed orders is never delivered or paid (COD refusals, fake orders,
  returns). Those bring no revenue but still cost forward shipping, packaging and `return_cost`
  (the courier's return charge). The product goes back to stock (set `return_loss` if some doesn't).
- Delivered orders bring `aov` and cost `cogs` plus payment fees.
- Contribution before ads = delivered revenue - all variable costs. That is the most the store can
  pay for one placed order and break even: the break-even cost per purchase.
- Meta reports purchase value of *placed* orders, so the break-even ROAS *as Meta shows it* is
  aov / break-even CPA. The break-even ROAS on delivered revenue is lower.

All amounts are in the store currency, per order. Percentages are given as 0-100, rates as 0-1.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

__all__ = ["UnitEconomics", "unit_economics", "sensitivity"]


@dataclass(frozen=True)
class UnitEconomics:
    # inputs
    aov: float
    cogs: float
    shipping: float
    packaging: float
    payment_fee_pct: float
    payment_fee_fixed: float
    cod_fee: float
    other_variable: float
    return_rate: float
    return_cost: float
    return_loss: float
    target_margin_pct: float
    # results, per placed order
    delivered_revenue: float
    variable_costs: float
    contribution: float  # before ads = break-even cost per purchase (placed order)
    contribution_margin_pct: float  # of delivered revenue
    break_even_cpa: float
    break_even_roas_meta: float | None  # on placed-order value, as Meta reports it
    break_even_roas_delivered: float | None
    target_cpa: float
    target_roas_meta: float | None
    profit_per_order_at_target: float

    def as_dict(self) -> dict[str, float | None]:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in asdict(self).items()}

    def table(self, currency: str = "") -> str:
        c = f" {currency}" if currency else ""

        def money(v: float) -> str:
            return f"{v:,.0f}{c}" if abs(v) >= 100 else f"{v:,.2f}{c}"

        def roas(v: float | None) -> str:
            return "n/a (no contribution left for ads)" if v is None else f"{v:.2f}"

        rows = [
            ("Average order value (placed)", money(self.aov)),
            ("Orders not delivered / returned", f"{self.return_rate:.0%}"),
            ("Delivered revenue per placed order", money(self.delivered_revenue)),
            ("Variable costs per placed order", money(self.variable_costs)),
            ("Contribution before ads", money(self.contribution)),
            ("Contribution margin (of delivered revenue)", f"{self.contribution_margin_pct:.1f}%"),
            ("Break-even cost per purchase", money(self.break_even_cpa)),
            ("Break-even ROAS (as Meta reports it)", roas(self.break_even_roas_meta)),
            ("Break-even ROAS (delivered revenue)", roas(self.break_even_roas_delivered)),
            (f"Target cost per purchase ({self.target_margin_pct:g}% profit)", money(self.target_cpa)),
            (f"Target ROAS, Meta-reported ({self.target_margin_pct:g}% profit)", roas(self.target_roas_meta)),
        ]
        width = max(len(k) for k, _ in rows)
        return "\n".join(f"{k:<{width}}  {v}" for k, v in rows)


def _ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator > 0 else None


def unit_economics(
    *,
    aov: float,
    cogs: float,
    shipping: float = 0.0,
    packaging: float = 0.0,
    payment_fee_pct: float = 0.0,
    payment_fee_fixed: float = 0.0,
    cod_fee: float = 0.0,
    other_variable: float = 0.0,
    return_rate: float = 0.0,
    return_cost: float = 0.0,
    return_loss: float = 0.0,
    target_margin_pct: float = 0.0,
) -> UnitEconomics:
    """Per-order economics. `cogs` = product cost of an average order (landed). `cod_fee` = courier's
    cash-collection fee per delivered COD order. `return_cost` = extra cost of a returned/refused order
    (return shipping). `return_loss` = product value lost per returned order (damaged, unsellable).
    `target_margin_pct` = profit to keep after ads, as % of delivered revenue."""
    if aov <= 0:
        raise ValueError("aov must be positive")
    if not 0 <= return_rate < 1:
        raise ValueError("return_rate is a share between 0 and 1, e.g. 0.2 for 20%")
    if not 0 <= payment_fee_pct < 100 or not 0 <= target_margin_pct < 100:
        raise ValueError("percentages are 0-100, e.g. 2.9 for 2.9%")
    delivered = 1 - return_rate
    revenue = delivered * aov
    payment = delivered * (aov * payment_fee_pct / 100 + payment_fee_fixed + cod_fee)
    costs = (
        delivered * cogs
        + payment
        + shipping
        + packaging
        + other_variable
        + return_rate * (return_cost + return_loss)
    )
    contribution = revenue - costs
    target_cpa = contribution - revenue * target_margin_pct / 100
    return UnitEconomics(
        aov=aov,
        cogs=cogs,
        shipping=shipping,
        packaging=packaging,
        payment_fee_pct=payment_fee_pct,
        payment_fee_fixed=payment_fee_fixed,
        cod_fee=cod_fee,
        other_variable=other_variable,
        return_rate=return_rate,
        return_cost=return_cost,
        return_loss=return_loss,
        target_margin_pct=target_margin_pct,
        delivered_revenue=revenue,
        variable_costs=costs,
        contribution=contribution,
        contribution_margin_pct=100 * contribution / revenue if revenue else 0.0,
        break_even_cpa=contribution,
        break_even_roas_meta=_ratio(aov, contribution),
        break_even_roas_delivered=_ratio(revenue, contribution),
        target_cpa=target_cpa,
        target_roas_meta=_ratio(aov, target_cpa),
        profit_per_order_at_target=revenue * target_margin_pct / 100,
    )


def sensitivity(base: dict, field: str, values: list[float]) -> list[dict[str, float | None]]:
    """Re-run `unit_economics(**base)` with `field` set to each value, e.g. how break-even ROAS
    moves as the return rate goes from 10% to 35%. Returns rows for a small table."""
    rows = []
    for v in values:
        e = unit_economics(**{**base, field: v})
        rows.append(
            {
                field: v,
                "contribution": round(e.contribution, 2),
                "break_even_cpa": round(e.break_even_cpa, 2),
                "break_even_roas_meta": None if e.break_even_roas_meta is None else round(e.break_even_roas_meta, 2),
            }
        )
    return rows
