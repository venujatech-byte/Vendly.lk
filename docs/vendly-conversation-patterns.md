# Vendly conversational answers: market patterns and rollout checks

Review date: 18 December 2026 UTC. This is a review of public documentation and
upstream repositories, not a hands-on comparison. No vendor code, prompts, or
data were copied. No accounts, trials, messages, or customer records were accessed.

## Product and open-source references

| Reference | What the current source supports | Relevance and license boundary |
| --- | --- | --- |
| [Shopify Inbox](https://help.shopify.com/en/manual/inbox/) and [instant answers](https://help.shopify.com/en/manual/inbox/chat-settings-and-appearance/instant-answers) | Its active Inbox agent can answer from published store policies, product information, and knowledge facts. Predefined replies and suggestions for staff serve different purposes. Tracking uses an order reference and email; viewing the order itself requires sign-in. | Useful retail reference for updating merchant facts and separating authenticated orders from general questions. Shopify Inbox is a hosted Shopify feature, not a portable open-source bot. Do not treat its optional off-catalogue review search as a seller fact source. |
| [Intercom Fin FAQ](https://www.intercom.com/help/en/articles/7837535-fin-ai-agent-faqs) and [escalation rules](https://www.intercom.com/help/en/articles/12396892-manage-fin-ai-agent-s-escalation-guidance-and-rules) | Fin can attempt a narrow clarification from approved knowledge and hand off when uncertainty remains or a rule applies. | Borrow the distinction between a useful question and an honest handoff, not the proprietary service or its default escalation behavior. Sinhala and Tamil are not in Fin's published optimized-language list. That list does not establish Singlish performance either. |
| [Rasa's current product guide](https://rasa.com/ai-info-page), [Mantle](https://rasa.com/mantle), and [Rasa Open Source](https://github.com/RasaHQ/rasa) | Mantle is the current 2026 commercial orchestrator after CALM. Skills combine conversation state, scoped tools and deterministic rules where a step must be exact. | The Apache-2.0 public Rasa 3.6.x framework is separate from current Mantle. The [public release history](https://github.com/RasaHQ/rasa/releases) and [maintenance policy](https://rasa.com/rasa-product-release-and-maintenance-policy) apply to the named stream. They do not establish that Mantle is OSS. Vendly need not add either runtime. |
| [Botpress support status](https://botpress.com/docs/advanced/configuration/), [Cloud tools repository](https://github.com/botpress/botpress), and [v12 source](https://github.com/botpress/v12) | The supported new deployment path is Botpress Cloud; v12/self-hosted installations were sunset. The current public SDK, CLI and integration packages are MIT. | MIT covers the published devtools/packages, not the hosted runtime. Public v12 source is dual AGPLv3/proprietary and not a maintained deployment recommendation. Do not import it without a deliberate license and maintenance decision. |
| [Chatwoot Community Edition](https://www.chatwoot.com/open-source), [upstream license](https://github.com/chatwoot/chatwoot/blob/develop/LICENSE) and [Captain documentation](https://www.chatwoot.com/hc/user-guide/articles/1738101283-captain-_-introduction) | A shared inbox can make automated vs human ownership and approved source review visible. | The Community Edition is MIT outside separately restricted directories; the enterprise components have their own license. Vendly borrows the ownership and handoff idea, not Captain or its code. |
| [Microsoft retirement notice](https://learn.microsoft.com/en-us/azure/bot-service/what-is-new?view=azure-bot-service-4.0), [Microsoft 365 Agents SDK for Python](https://github.com/microsoft/Agents-for-python), and [upstream releases](https://github.com/microsoft/Agents-for-python/releases) | Bot Framework SDK/Emulator were archived; SDK support tickets ended 31 December 2025. The replacement Python SDK has a public maintained release history and an MIT license. | A supported multichannel SDK option, not evidence its agents reason well about Sri Lankan shops. Connected services have separate terms and Vendly does not need to migrate. |

## Patterns to implement in Vendly

1. **Lead with the seller fact.** Use the current published listing, exact
   SKU/variant price and availability, or the applicable dated seller policy.
   Preserve negation and conditions, for example “up to eight hours, with ANC
   off.” Do not substitute another shop's listing or a generic model assumption.
   Patch **#22** (ae20837) returns current listing prices or qualitative stock
   and asks a bounded question for ambiguous references. Patch **#25**
   (7ed7529) adds read-only exact variant price/stock lookup with separate
   handling of an unspecified or unavailable variant.
2. **Ask only a useful clarifying question.** If one missing buyer detail will
   resolve a reference or quote, ask for that detail and keep the known facts.
   If the seller never supplied the spec or policy, say that instead of asking
   the customer to guess. Answer a known clause and disclose the unanswered
   clause. If the customer wants a handoff, preserve the unanswered question
   and require consent before forwarding; do not promise a response time.
   This extends the focused clarification in **#22**. It does not imply #22
   already handles every topic.
3. **Keep language flexible and order controls deterministic.** Remember the
   selected product, variant, displayed results and reply preference without
   treating “Does it speak Sinhala?” as a language change. A language model
   can help interpret and phrase a read-only reply. Seller facts, exact
   amounts and permissions must decide eligibility, checkout, address changes,
   cancellations or refunds. **#25** answers variant stock and price without
   adding items to the cart or starting checkout.

These patterns now also cover seller-published district COD/deposit rules,
standalone item subtotals, linked-order payment status, and conditional delivery
estimates. A question about checkout steps remains read-only. WhatsApp and
Messenger keep any existing draft/menu instead of adding new payment/quantity
buttons to a help response. Human handoff and delivery address changes still
use existing guarded routes rather than treating free-form prose as approval.

The next step is to attach each answer facet to a current store-owned source,
record scope and expiration where relevant, and treat unsupported or conflicting
SKU/variant/policy claims as unknown until verified. A manufacturer document can
inform a product fact only if the seller authorizes it and it matches the model,
region and revision. Manufacturer facts do not create seller promises.
Availability and buyable prices come from current structured Vendly data.
An exact seller-published price for an unavailable option may be quoted as a
listing fact with the unavailability plainly stated, never as a buyable offer.
A user-entered parcel weight is a hypothetical estimate only; actual checkout
uses recorded weights. A receipt, courier estimate or API success is not proof
of payment verification, delivery or a refund.

## Compact acceptance rubric

- **Resolution:** answer, declare uncertainty, clarify one missing detail, or
  read an existing authenticated order as the fixture permits. Penalize a
  wrong product, variant, shop, prior-list assumption or premature handoff.
- **Evidence:** preserve value, unit, negation, timing and eligibility scope.
  Require linked fixture facts and forbid unsupported amounts, guarantees and
  quantities. Showing internal stock counts does not count as quality.
- **State:** read-only questions must not add items, make orders, change
  payment or checkout, contact anyone, or access a live service in replay.
- **Language/readability:** check explicitly requested reply language or script
  where specified. Separately review clarity, naturalness and whether a Sinhala
  or Singlish speaker would use the wording. Token and script matching cannot
  certify fluency or a faithful paraphrase.

## Read a complete reply, not only the score

Examples from tracked synthetic before/after replays (not live shoppers):

| Shopper question | Before | After |
| --- | --- | --- |
| Sinhala: “Wela Commute එකේ Graphite version එකට item price එක විතරක් කීයද?” | Quoted unrelated water-resistance and charging details. | Gives the listed LKR 6,490.00 price for Graphite first. |
| Singlish: “Tala Desk Fan 6-inch variant eka tiyenwda dan? order karanna kalin balanne” | Chose the 8-inch variant and asked for quantity. | Confirms the requested 6-inch option isn't available; does not enter checkout. |
| Tamil: “Cedar Lamp விலை எவ்வளவு?” | Said the price wasn't in the listing. | Answers “Cedar Lamp விலை LKR 3,200.01.” |
| English: “Before I decide, explain the checkout steps but don't add to the basket” | Asked for the customer's name and entered checkout. | Explains steps and confirmation without changing the customer’s draft. |

These are selected probes, not a representative quality score. Independent
Sinhala review still identified formulaic and irrelevant replies. An output
can meet a literal evidence check and still sound unnatural, or miss a strict
wording check while conveying the right fact. Inspect both kinds.

Use the [offline holdout](../backend/tests/data/lk_acceptance/vendly_scale_holdout.py)
and [novel scenarios](../backend/tests/data/lk_acceptance/vendly_scale_supplement.py)
alongside the main acceptance corpus. The frozen set contains 3,417 distinct
question texts, 3,045 locale-neutral semantic signatures, and 779 fixture
contexts. It includes 1,268 Sinhala-script and 1,268 Singlish questions, plus
Sinhala-bearing mixed cases. English/Tamil language equivalents expand
language coverage, not the count of different semantic scenarios.

From the project root, with backend test dependencies installed, run:

```sh
python -B backend/scripts/replay_lk_storefront.py \
  --source backend/tests/data/lk_acceptance/vendly_scale_si.py \
  --source backend/tests/data/lk_acceptance/vendly_scale_sil.py \
  --source backend/tests/data/lk_acceptance/vendly_scale_other.py \
  --source backend/tests/data/lk_acceptance/vendly_scale_holdout.py \
  --source backend/tests/data/lk_acceptance/vendly_scale_supplement.py \
  --min-cases 3417 --require-sinhala-majority --results-jsonl vendly-replay.jsonl
```

The command is provider-off. Add `--strict` to return a nonzero exit if any
oracle fails; passing corpus validation does not mean all responses pass.
Count each semantic question once, not repeated replays, channels, translations,
or existing test functions.
The holdout has invented seller facts, catalogues and order snapshots; some
rows deliberately have no relevant seller statement. Offline Flask replay
measures current routing, stated facts, currency, reply script and mutation
checks. It does not verify vendor performance, model fluency, live channels,
actual customers or production accuracy.
