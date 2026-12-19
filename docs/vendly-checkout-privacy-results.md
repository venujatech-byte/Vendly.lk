# Vendly: checkout consent, exact prices and private orders

**Staging evidence, not a production approval.** Tested application source:
`0035a0a3f22b72187abc5167de1c4562b5dc5679`. This checkpoint records the tested behavior without changing
application source, model settings or frozen inputs. It follows the
[listing and policy checkpoint](vendly-listing-policy-results.md).

## Checkout that does not guess

- Courier availability is checked using the same waybill-range rule as the
  order transaction. If a pool runs out, checkout can show an eligible
  replacement but needs a new confirmation, even at the same fee. An expressly
  selected unavailable courier is not silently replaced. No eligible courier
  means no placement or misleading button; the shopper keeps the draft.
- A changed quote shows the exact integer-cent values and, when known, the
  named courier. A carrier-only change is not announced as a price change.
  A bare “yes” does not approve a new quote. The four local reply languages do
  not rely on optional translation for private checkout amounts. Historical
  web confirmation buttons are not yet bound to the quote they display. Use
  only the newest quote in staging; the web-button guard needs its own verification.
- Successful confirmations display only a committed record’s exact subtotal,
  delivery and total. A rejected or changed quote does not say “order placed.”
  Private order, edit and merge text stays in the authorized conversation and
  out of the model context in the tested paths.

## Purchase decisions before checkout

- Seller collection, a courier collecting a parcel, and collecting payment at
  the doorstep use different replies. The shop’s in-person hours are not a
  courier-depot schedule; a public cash-on-delivery answer does not switch a
  linked order’s payment setting.
- Named-category and shown-list price ceilings use current buyable SKU prices.
  “Under” excludes the exact amount; “at most” includes it. Item-budget questions
  do not add freight, invent a currency conversion, or start a basket.
- A clearly published voucher minimum uses the seller’s eligible-item subtotal
  rules. Courier and repair bills are not counted where seller terms exclude
  them. Crossing the minimum is not an assurance that a voucher is valid,
  redeemable or applied; retain the seller’s other conditions.

## Authorized orders only

An explicit question about another shopper’s address, consignee or delivery is
refused locally without looking up an order. A genuine request to edit an
owned order is not mistaken for that case. Authorized status replies show
stored facts only; a saved courier average is a relative estimate after
recorded dispatch, not a live ETA. Existing token and phone verification remain
in place.

## Frozen replay

A repeat of **3,417 distinct synthetic questions** (2,609 Sinhala/Singlish
including mixed) scored **1,692 → 1,763**
strict passes vs #80 (51.59%,
not production accuracy): **72 improved, 1 regressed**.
The 196 novel questions are a subset, not additional volume: **87 →
89/196**. One strict loss is a Singlish reply explaining that the seller has not yet confirmed an order. It makes no dispatch claim, but the unchanged test expects different words. No unsupported status or protected state change was observed.

| Locale | Distinct texts | #80 → current strict passes |
| --- | ---: | ---: |
| Sinhala script | 1,268 | 676 → 698 |
| Singlish | 1,268 | 730 → 730 |
| Mixed | 197 | 73 → 81 |
| Tamil | 436 | 137 → 158 |
| English | 248 | 76 → 96 |

Independent panels: **21/21** focused, including 21/21 consent and
protected state with zero seller-notification attempts; **11/11**
fixed fake-provider observations. No unexpected read-only departure, protected
checkout/cart changes, non-chat writes or outbound network attempts occurred
in the frozen scale replay.

**Verification:** 4,977 backend tests offline on the pinned tree. The
unchanged frontend tree passed 159 tests and a production build at #52.
The checkout, catalogues, orders, customer details and signed-channel payloads
were synthetic. No live payments, delivery promises, provider quality,
production traffic, deployments or GitHub push were verified. These rules
cover bounded intents, not every merchant term or multilingual phrasing.
