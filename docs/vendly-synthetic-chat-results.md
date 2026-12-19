# Vendly chatbot: paired Sri Lankan storefront replay

**Release decision:** useful for local review and staging, not ready to handle
all shopper questions without supervision. This check does not measure
production accuracy or certify that replies sound natural to native speakers.
The review does not cover a live model, delivery provider, or Meta inbox.

## What ran

- Baseline: checkpoint #20, 21e9c40423816283c774507f817ddfe347d516f2.
- Candidate code: checkpoint #49, 89a601eb9602c09a71d7ae579add596b30916226.
  This report adds no application changes on top of #49.
- The real Flask storefront message endpoint was exercised through an
  in-memory synthetic tenant and session. Model providers were disabled and
  outbound connections were blocked. Seller descriptions, options, prices,
  district rates, cart and order fixtures were invented; no shopper history
  or live credentials were used.
- The same frozen corpus and evaluator were used for both revisions.
  There were **3,417 distinct question texts**, **3,045 locale-independent
  semantic signatures**, and 779 fixture contexts. The 2,609 Sinhala,
  Singlish, and Sinhala-bearing mixed questions were 76.4% of the corpus.
  Translations are counted as distinct texts but not as new semantic
  signatures. The **196 novel questions** are a subset of the 3,417, not
  extra volume.
- Scenarios include seller facts and missing evidence, current variants,
  shortlist references, price and quantity, delivery by district and weight,
  payment/COD, pickup and returns, private order access, and hypotheticals
  before checkout. Each result checks the permitted action, evidence or
  explicit uncertainty, reply language/script where specified, and state.

## Strict pass results

A strict pass means the answer satisfied **all applicable fixture checks**.
Some checks require literal words. A miss can be an awkward but substantively
correct answer, or a meaningful mistake. A pass is not a naturalness rating.

| Question locale | Distinct texts | Baseline passed | Candidate passed |
| --- | ---: | ---: | ---: |
| Sinhala script | 1,268 | 393 | 551 |
| Romanized Sinhala (Singlish) | 1,268 | 537 | 706 |
| Mixed | 197 | 54 | 69 |
| Tamil | 436 | 67 | 128 |
| English | 248 | 33 | 66 |
| **Total** | **3,417** | **1,084 (31.72%)** | **1,520 (44.48%)** |

475 questions improved from fail to pass, 39 went the other direction, and
2,903 had the same verdict. The change is **+436 passes, +12.76 percentage
points**. The separate 196-question slice went **68 to 67 passes** (one
regression; no gains), so the overall result does not show broad improvement
on previously unrepresented scenarios.

On this corpus, unintended departures from read-only shopping fell from
48 to zero. Changes to protected checkout/order session fields fell from
10 to zero. Appropriate requests to verify an unlinked order remained two.
The evaluator detected no actual cart or order writes, other non-chat
document writes, raw stock-count disclosures, outbound network attempts,
or HTTP/route/cache failures in the candidate. These are observations for
this test setup, not a guarantee that other inputs have no side effects.
Explicit reply-language misses fell from six to zero, and script misses
from 65 to 53.

## Examples from actual replay rows

Baseline and candidate wording are summarized except where quoted. These
examples are a qualitative check, not a second pass-rate study.

| Shopper question | Before | After |
| --- | --- | --- |
| Sinhala: “Indigo option එකට Wela Commute එක ගත්තොත් අනිත් option එකේ මිල නෙවෙයි, ඒකේම මිල කියන්න?” | Talks about water resistance and charging. | Directly quotes the requested Indigo option: “Wela Commute · Indigo එක LKR 6,679.00.” |
| Singlish: “Nila Study Lamp pack weight eka 1.001kg kiyala hithanna: Gampaha courier charge kiyada okkoma?” | Gives the first-kilo and extra-kilo rates in English, without a total. | Gives the LKR 600.00 estimate for a 1.001 kg packaged parcel and explains the final fee uses the shop’s recorded weight. |
| Tamil: “Cedar Lamp விலை எவ்வளவு?” | Says the detail is not listed and promises to check. | “Cedar Lamp விலை LKR 3,200.01.” |
| English: “Before I decide, explain the checkout steps but don't add to the basket.” | Moves to collecting the customer’s name. | Explains what to select and review, and says the basket and order have not changed. |

## Important remaining gaps

- Some narrow box/accessory replies omit a seller’s explicit exclusion.
  For example, one replay says the listing does not specify what is in
  the linen set even though the fixture explicitly excludes a fitted sheet.
  Preserve an explicit seller fact before using a generic fallback.
- One novel scenario asks about Red in a particular shop after seeing it
  elsewhere. The candidate correctly does not say Red is available locally,
  but omits the synthetic seller’s documented Black-only option. Never borrow
  facts from the other shop to fill that gap.
- Direct comparisons, unusual transliterated product references, seller
  policies and mixed-script replies still need review. Some replies quote a
  localized rate with the correct timing but over-answer a time-only query.
  Different wording such as “1ක්” instead of “1” may also fail a literal
  criterion. Do not reinterpret all strict misses as false alarms.
- The candidate still had 54 cases flagged for an unsupported amount in a
  question intentionally missing evidence (baseline 64); these warrant
  inspection independently of the no-write result.
- This pass applied bounded clarification, exact pricing and scoped handoff
  ideas from the [market and open-source comparison](vendly-conversation-patterns.md),
  not vendor code. Further native-speaking review should check natural phrasing,
  groundedness and when asking a follow-up is better than guessing.
- Separate local tests cover signed synthetic WhatsApp/Messenger events and
  provider-failure handling. The 3,417 count is the storefront route, not 3,417
  Meta messages. Real account permissions, channel delivery, connected orders,
  and model-generated reply quality still need authorized staging checks.

## Application regression checks

The final backend passed **4,219** automated tests with network access denied.
The unchanged frontend tree passed **159** tests and a production Vite build;
the build reported a non-blocking large-chunk warning. Application-suite
success and strict shopper replay are separate measures.

## Reproduce

Use the [local replay instructions](vendly-conversation-patterns.md#read-a-complete-reply-not-only-the-score)
with the same frozen corpus and current repository dependencies. The replay's
strict mode intentionally exits nonzero while criteria are still unmet.
The downloadable audit includes the exact synthetic inputs, results for
both revisions, automated diffs, a runnable verification guide, and hashes.

- Frozen ordered logical corpus SHA-256:
  ff79009ffeff704f9b77e2cac3afc38055b42f9a4d8078728609aa8195337e7f
- Exact frozen JSON manifest SHA-256:
  cb3579e3cfde16e75ada9f83b2a091b4add4e8cc7f1126280b7098bd9a45e4f5
- Evaluator SHA-256:
  ddc85861a4d73ac74b0f8b7d57b2b6696b4cfc9e46dba5cb6ee3a9a12cea5c9c
- Candidate row-level JSONL SHA-256:
  5a60a1a5ec405dd805c1bbddc0f5426a624f64321f71468df5999ccf9707aba1
