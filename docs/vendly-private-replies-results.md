# Vendly: private payment replies and scoped product facts

**Staging checkpoint, not a production sign-off.** Evaluated application
source: checkpoint #69, 5d68c4951d9044d71e44e84d288243b6be0a15cd. This checkpoint adds the report and
aligns the legacy bank-copy assertions with exact private local rendering;
it changes no app code or frozen fixture.
The [previous focused checkpoint](vendly-focused-quality-results.md)
describes the consent and quality baseline. Vendor, shopper, catalogue and
payment details in these tests are fictional; there were no live providers,
WhatsApp/Messenger deliveries, or real payments.

## The same 3,417 questions

The exact unchanged storefront replays recorded **1,625
→ 1,628 strict passes** vs #59. This is
**47.64%**, not production
accuracy. 3 cases moved to strict pass and 0
moved to strict miss. Sinhala and Singlish remain the majority of the cases.
The measured 196 novel questions are already included above, not extra
volume: **71 → 71 of 196**.

| Locale | Distinct texts | #59 → #69 strict passes |
| --- | ---: | ---: |
| Sinhala script | 1,268 | 637 → 637 |
| Singlish | 1,268 | 722 → 722 |
| Mixed | 197 | 71 → 71 |
| Tamil | 436 | 128 → 131 |
| English | 248 | 67 → 67 |

Unintended departures from the read-only flow: 0 → 0.
Protected order/checkout fields changed: 0 → 0.
Actual non-chat writes: 0 → 0.
Detected inventory-count disclosures: 0 → 0.
Dynamic network attempts: 0 → 0. These measures do
not test live settings or make guarantees about untested language.

## Grounding and permission checks

The separate unchanged [21-case panel](vendly-grounded-support-focus.md)
improved **13 → 16** combined passes vs #59.
Grounding **13 → 16**; consent **21 → 21**;
read-only state **21 → 21**. The candidate attempted
0 seller-attention callbacks in this panel.

One example from the original focused questions: the two named box
accessories are handled separately, so the seller’s explicit exclusion is not
lost in nearby catalogue text:

> The box contains one 0.5 m USB-C cable and a quick-start card. A wall adapter is not included.

The independent optional-provider panel improved **7 → 11/11**.
Fixed fake outputs no longer make the tested unauthorized callback or order
claims. Real linked order answers still communicate recorded paid and
remaining amounts, including the ordinary “How much is left to pay?” on the
website and both mocked Meta channels. Status and provider memory were
checked independently of wording. Fake-provider prompts were intercepted,
not sent outside the test.

## Private payment boundary

- Ordinary payment questions use public policy or say where to find the
  private instructions after placing the order. They neither reveal a
  merchant account nor choose a deposit for the shopper.
- Authorized checkout and receipt prompts retain exact order references,
  cents, and bank labels in four locally rendered languages/registers.
  Private values are not sent to a model or put in model history. A receipt
  starts seller verification; it does not mark a transfer paid.
- Older readily recognizable bank instructions and exact receipt prompts
  are screened out of the provider copy. Authorized saved conversations
  remain unchanged. This is not a general detector for every sensitive
  paraphrase or number.
- Do not treat an internal model marker or a specific unverified completed
  action phrase as proof. Guards cover explicit tested forms, not arbitrary
  passive, quoted, multilingual or paraphrased prose. Keep optional-model
  replies supervised until live integration and language review are approved.

**Verification:** 4,578 backend tests offline. The identical frontend
tree from #52 passed 159 tests and a production build. No GitHub push,
publication, deployment, or live provider evaluation was performed.
