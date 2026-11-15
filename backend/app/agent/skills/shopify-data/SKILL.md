---
name: shopify-data
description: Read the merchant's Shopify store (orders, products, inventory, customers, sales) with the Admin GraphQL API from the sandbox, and change it safely with shopify_write. Read this before the first Shopify query in a conversation.
---

# Shopify data

Run Python with `execute`. The `roarr` SDK talks to the Shopify **Admin GraphQL API** (version set
by Roarr) through Roarr's proxy. Reads only; mutations raise `WriteNeedsApproval`.

```python
from roarr import shopify

shopify.query(query, variables=None)  # -> data dict; raises on GraphQL errors
shopify.raw(query, variables=None)  # -> {"data", "errors", "extensions": {"cost": ...}}
shopify.paginate(query, variables, path="orders")  # yields every node of a connection
```

`paginate` needs the query to take `$cursor: String`, pass `after: $cursor`, and select
`pageInfo { hasNextPage endCursor }` and `nodes`.

## Recipes

```python
shop = shopify.query("{ shop { name currencyCode ianaTimezone myshopifyDomain } }")["shop"]

ORDERS = """query($cursor: String, $q: String) {
  orders(first: 100, after: $cursor, query: $q, sortKey: CREATED_AT, reverse: true) {
    pageInfo { hasNextPage endCursor }
    nodes {
      id name createdAt displayFinancialStatus cancelledAt
      currentTotalPriceSet { shopMoney { amount currencyCode } }
      totalDiscountsSet { shopMoney { amount } }
      customer { id numberOfOrders }
      lineItems(first: 50) { nodes { title sku quantity product { id }
        originalUnitPriceSet { shopMoney { amount } } } }
    }
  }
}"""
import pandas as pd

orders = list(shopify.paginate(ORDERS, {"q": "created_at:>=2026-09-01 AND financial_status:paid"}, path="orders"))
df = pd.json_normalize(orders)
df["total"] = df["currentTotalPriceSet.shopMoney.amount"].astype(float)

PRODUCTS = """query($cursor: String, $q: String) {
  products(first: 100, after: $cursor, query: $q) {
    pageInfo { hasNextPage endCursor }
    nodes { id title handle status productType vendor totalInventory
      priceRangeV2 { minVariantPrice { amount currencyCode } }
      variants(first: 50) { nodes { id sku price inventoryQuantity } } }
  }
}"""

counts = shopify.query('{ ordersCount(query: "created_at:>=2026-10-01") { count } }')

# Product photos and the brand kit, for the image and video directors' briefs: pass every distinct photo URL
# (up to 5), the description's facts, the price and any real compare-at discount. The brand logo
# and colours go in the store profile's Brand section (logo URL, primary/secondary hex).
PHOTOS = """query($id: ID!) { product(id: $id) { title description productType
  priceRangeV2 { minVariantPrice { amount currencyCode } }
  compareAtPriceRange { maxVariantCompareAtPrice { amount } }
  media(first: 10) { nodes { ... on MediaImage { image { url altText width height } } } } } }"""
BRAND = "{ shop { brand { logo { image { url } } squareLogo { image { url } } colors { primary { background foreground } secondary { background foreground } } } } }"
```

## Rules of thumb
- Money fields are strings: convert with `float()`. Report the shop currency.
- Search syntax (`query:`): `created_at:>=2026-09-01`, `financial_status:paid`, `status:active`,
  `sku:ABC`, joined with `AND` / `OR`. Dates are in the shop's timezone.
- Orders older than 60 days need the `read_all_orders` scope; if results stop at 60 days, say so.
- Keep `first` ≤ 100 and nested connections small: query cost multiplies. On a `THROTTLED`
  error, the proxy retries; if it persists, narrow the date range or fields.
- Cache what you fetched in `/workspace/*.csv` and reuse it later in the conversation.
- For audits and overviews: **do not** `paginate` the whole catalog or months of orders until
  exhaustion. Use a date window, `first: 50–100`, and stop after you have enough for the answer
  (e.g. top 10 products). Full-catalog walks burn recursion and often fail the run.

## Changing the store
Call the `shopify_write` tool (never from the sandbox) with the mutation and variables, plus what
the approval card shows the merchant: a short `summary`, the `changes` (each product, variant or
discount by its name with its current and new value, e.g. item "Glow Serum 30ml", field "Price",
before "Rs 2,400", after "Rs 2,200"), a one-sentence `reason`, and the `impact` customers will see.
Read the current values first. The merchant approves first. Use real ids you just read, one change per call, and check
`userErrors` in the result:

```graphql
mutation($product: ProductUpdateInput!) {
  productUpdate(product: $product) { product { id title } userErrors { field message } }
}
```
