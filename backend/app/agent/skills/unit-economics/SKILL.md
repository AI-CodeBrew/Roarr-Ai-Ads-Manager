---
name: unit-economics
description: Work out the store's unit economics - contribution per order, break-even and target cost per purchase and ROAS - from Shopify orders, product costs, delivery, fees and returns (including cash-on-delivery refusals), with the roarr.economics calculator. Use for "what ROAS do I need", "am I profitable", "how much can I pay per order", budget questions, or before judging any ad results.
---

# Unit economics

Goal: one trustworthy answer to "how much can we pay for a purchase and still make money?", in
the numbers the merchant sees in Meta. Everything else (audits, budgets, scaling) depends on it.

**Never do this arithmetic in your head.** Gather the inputs in the sandbox, then use the calculator:

```python
from roarr.economics import unit_economics, sensitivity

base = dict(
    aov=4500,  # average placed order value incl. delivery charged to the customer
    cogs=1600,  # product cost of an average order (landed)
    shipping=250,  # courier cost per order, paid on every placed order
    packaging=60,
    payment_fee_pct=0,  # card/wallet fee % on delivered orders (e.g. 2.9)
    payment_fee_fixed=0,
    cod_fee=0,  # courier's cash-collection fee per delivered COD order
    return_rate=0.22,  # share of placed orders never delivered/paid (refused, fake, returned)
    return_cost=250,  # extra cost per returned order (return shipping)
    return_loss=0,  # product value lost per return (damaged / unsellable)
    target_margin_pct=10,  # profit to keep after ads, % of delivered revenue
)
e = unit_economics(**base)
print(e.table("PKR"))
e.as_dict()  # every number, for the store profile
sensitivity(base, "return_rate", [0.1, 0.15, 0.2, 0.25, 0.3])  # how break-even moves with refusals
```

The calculator's docstring (`help(unit_economics)`) explains the model: per placed order, because
that's what Meta counts as a purchase.

## Gather the inputs (last 90 days unless the store changed recently)
Read `shopify-data` first.
- **AOV**: average `currentTotalPriceSet` of placed, non-test orders (include pending COD orders;
  exclude orders cancelled within minutes as duplicates/tests if obvious).
- **Product cost**: line items' `variant { inventoryItem { unitCost { amount } } }` × quantity, per
  order, averaged. If unit costs are missing for many variants, ask the merchant (cost as % of
  price, or per best seller) with `ask_question`, and say which source you used.
- **Payment mix**: `paymentGatewayNames` per order → COD share vs prepaid. Card fees apply only to
  prepaid; `cod_fee` only to COD. For a mixed store, either run both and weight by share, or pass
  blended averages (say which).
- **Return / refused rate**: from Shopify: cancelled orders (`cancelledAt`, `cancelReason`),
  refunds (`totalRefundedSet`), `returnStatus`, and tags couriers or apps add (e.g. "RTO",
  "returned", "refused"). COD stores often don't record refusals in Shopify: ask the merchant and
  compare with what the data shows. Use the higher of the two unless they're sure.
- **Shipping and packaging**: from the merchant (courier rate card). Don't confuse with delivery
  charged to the customer, which is already inside AOV.
- **Target margin**: ask, or default to 10-15% and say so.

## Explain the result
- "You can pay up to **X** per purchase in Meta and break even; to keep 10% profit, aim for **Y**."
- "In Meta, that's a ROAS of at least **A** to break even and **B** for your target." Explain that
  Meta's ROAS counts placed orders, so with returns it overstates real revenue.
- Show `sensitivity` on the return rate (and AOV if bundles are an option): reducing refusals is
  often worth more than any ad tweak, and that's worth saying with the numbers.
- Flag anything unhealthy: contribution margin under ~25% of delivered revenue leaves little room
  for ads; break-even ROAS above ~3 makes cold traffic hard.

## Output
1. The `## Economics` profile section (format in `/skills/onboarding/profile-template.md`) with
   inputs, sources (data / merchant / estimate), results and the date. Update it whenever an input
   changes; other skills rely on it.
2. A short document "Unit economics (<Mon YYYY>)" when asked for or during onboarding (skip a
   separate doc when this is only a stage inside `account-audit` — return numbers to the parent):
   the table, inputs and sources, the sensitivity table, and what it means for ads.
