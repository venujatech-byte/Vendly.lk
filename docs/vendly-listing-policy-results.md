# Vendly: listing evidence, seller policies and payment protections

**Staging checkpoint, not a production sign-off.** Application source tested:
`8f9b844b9a2ebc9d28012fbf25c3dc830748a1b7` (exact #80 code candidate). The integrated checkpoint has the same
code and tests, plus this report. Provider settings and frozen inputs are unchanged. [Checkpoint #70](vendly-private-replies-results.md)
describes the preceding private payment and product-fact fixes.

## What customers see

- A current named listing can answer its own verified SKU price, but cannot
  establish a shopper-supplied edition label. A different/unknown model gets
  one request for its exact link, no guessed alternative price.
- Explicit seller text about data-only USB-C, HDMI-only video, or charging input
  and output limits is preserved. Port shape and separate ratings don't prove
  monitor fit, 4K support or simultaneous use.
- Pickup and express questions read their own published conditions instead of
  starting a courier quote. This keeps the basket and checkout intact and
  leaves the prior menu on WhatsApp and Messenger. Missing terms remain unconfirmed.
  An ordinary courier fee for a warranty replacement still asks for the district.
- Warranty and refund questions read bounded, relevant seller terms. They retain
  conditions for approval, proof, eligible components and original payment;
  uploading a photo is not approval. A delivery estimate is not a promise.

Fictional examples from the unchanged focus questions:

> The listing named Luma Link‑4 is priced at LKR 3,890.00. That doesn’t confirm it’s the base model.
>
> Here’s what our listing says. The front USB-C port is data only, up to 5 Gbps. Video output is HDMI only.
>
> This shop is online-only, so there’s no pickup counter.

## Payment and private data

- Authorized customer views project the five approved bank display fields as
  text, including legacy records. An unusable or malformed account is not
  treated as an available Meta checkout option. Stored raw records are unchanged.
- A cash-on-delivery checkout stays unpaid even if an older page carries a
  bank-transfer pending flag. An actual transfer choice stays pending with zero
  recorded payment, until verified through the established seller workflow.
- Recognizable volunteered payment references and active linked receipt-draft
  notes stay out of optional model requests and history. The original remains
  in the authorized chat. These checks are scoped, not a general detector for
  sensitive prose or an assurance about all payment-provider settings.

## Same frozen questions, exact branch

The unchanged **3,417 distinct synthetic questions** (2,609 in Sinhala or
Singlish including mixed questions) scored **1,628 →
1,692** strict passes vs #69/#70 (49.52%,
not production accuracy). **64 improved and 0 regressed**
against the unchanged literal checks. The separate reporting of 196 novel
questions is a subset of 3,417, not extra volume: **71 → 87/196**.

| Locale | Distinct question texts | #70 → #80 strict passes |
| --- | ---: | ---: |
| Sinhala script | 1,268 | 637 → 676 |
| Singlish | 1,268 | 722 → 730 |
| Mixed | 197 | 71 → 73 |
| Tamil | 436 | 131 → 137 |
| English | 248 | 67 → 76 |

Independent focused panel: **16 → 21/21** combined evidence/consent/state
passes, 21/21 consent, 21/21 protected state, and zero seller-notification
attempts. Separate fixed fake-provider panel: **11/11**. Frozen scale
replay saw no unexpected step out of read-only mode, protected order/checkout
changes, non-chat writes or outbound network attempts. The existing unrelated
order-authentication checks are separate from read-only shopping answers.

Verification: **4,770 backend tests** on the exact application tree.
The identical frontend tree passed 159 tests and a production build at #52.
All questions, listings, orders and banking records were fictional. No live
model, Meta delivery, payment, deployment or production rollout was tested.
Literal wording checks can reject a harmless paraphrase or miss a nuanced
unsupported claim; this is not a human fluency review. See the
[rollout and review rubric](vendly-conversation-patterns.md) before enabling
optional model answers on real chats. Two English questions about cash collection at delivery still go to pickup
instead of cash-on-delivery policy; they were already strict misses and do not
change checkout. Some correct warranty exclusions fail the literal score because
“excludes” does not match “not covered.” Many broader catalogue and language
cases still need work outside the focused panel.
