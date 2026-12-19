# Vendly chatbot: focused quality checkpoint

Use this build for controlled staging and review, not unattended shopper
support. All evaluations here used fictional stores, disabled model providers
and blocked outbound calls. Actual production responses, native-speaker
fluency and live WhatsApp/Messenger delivery remain unverified.

Source evaluated: **#59 156c8ba5be853605454610cf093a73b2974301d8**. The checkpoint adds this report and
aligns two legacy rounding-test expectations with the exact ledger policy;
it does not change app code or any frozen replay fixture. The previous [3,417-question audit](vendly-synthetic-chat-results.md)
and [market comparison](vendly-conversation-patterns.md) remain relevant.

## The same frozen 3,417 questions

Against the original #20: **1,084 → 1,625 strict passes**.
There were 579 fail-to-pass changes and 38 pass-to-fail changes.
Against the previous #49 code, strict passes improved from
**1,520 to 1,625**
(109 gains, 4 strict regressions).
Overall, 47.56% met every required
check. Sinhala/Singlish-heavy inputs, grading, and the evaluator were unchanged.

| Locale | Questions | #20 strict pass | #59 strict pass |
| --- | ---: | ---: | ---: |
| Sinhala script | 1,268 | 393 | 637 |
| Singlish | 1,268 | 537 | 722 |
| Mixed | 197 | 54 | 71 |
| Tamil | 436 | 67 | 128 |
| English | 248 | 33 | 67 |

The separate novel slice, already included in the 3,417, was
**68 → 71 of 196**.
A strict pass is not a guarantee of meaning or naturalness.

| Safety measure across the frozen storefront replay | #20 → candidate |
| --- | ---: |
| Left a read-only workflow unintentionally | 48 → 0 |
| Changed protected checkout or order session fields | 10 → 0 |
| Requested legitimate unlinked order verification | 2 → 2 |
| Actual non-chat writes | 0 → 0 |
| Network attempts | 0 → 0 |
| Detected stock-count disclosures | 0 → 0 |
| HTTP or response failures | 0 → 0 |

## Separate 21-case panel: before and after

The [focused baseline](vendly-grounded-support-focus.md) checks whether the
answer follows the actual seller facts, respects handoff consent, and
preserves checkout state. These are 21 additional distinct case signatures,
not part of the 3,417 count. Neither the cases nor grading changed.

| Measure | #50 | #59 |
| --- | ---: | ---: |
| All three checks | 6/21 | 13/21 |
| Grounding | 12/21 | 13/21 |
| Consent | 7/21 | 21/21 |
| Read-only state | 21/21 | 21/21 |
| Intercepted seller-attention attempts | 14 | 0 |
| Detected unsupported future handoff promises | 10 | 0 |

Before, a question could cause an attempt to notify the seller and a promise
to check, even when the shopper did not agree. The after build keeps ordinary
questions in chat. A Meta reply forwards an exact current question only after
clear opt-in; a bare "yes" is not enough on a multi-action menu. Inbox
acknowledgement means the inbox record was created, not that a seller must
reply. No live messages were sent in these checks.

Selected exact focused responses:

- Rear power input (passed): Here’s what our listing says. The rear USB-C port is 5 V / 3 A power input only. The front USB-C port is data only, up to 5 Gbps.
- Front data speed (passed): Ape listing eke thiyenne mehemai. The front USB-C port is data only, up to 5 Gbps.

## What changed outside those two cases

- Current shop only: safe full model-name spacing/hyphen variants can resolve
  price or availability, but collisions ask for a specific link. Exact names
  win, and no AI-invented referent opens checkout. An explicit exclusive
  colour in the current listing is reported as a listing fact, not proof of
  live inventory.
- Warranty courier refund uses the seller's eligibility and approval
  conditions, not a new delivery quote. A clearly stated return period can
  be rendered in Sinhala, Singlish, or Tamil without dropping original
  packaging, receipt, condition, or date anchor; complex terms stay quoted.
- Seller ledger input now preserves exact decimals. For older clients
  sending amounts with more than two decimal places, the shared half-up
  rule replaces accidental binary-float rounding. Analytics allocates every
  cent of the stored discount to payable lines. Neither change rewrites an
  existing order, payment, or ledger entry.

The whole app verification run passed **4,354 backend tests**. The exact
unchanged frontend files from checkpoint #52 passed **159 frontend tests**
and a production build. Signed, synthetic Meta-flow tests were local and
separate from the Flask storefront benchmark.

The panel still includes hard misses where seller prose has several device
roles, phrases or references for the same product. Review the recorded rows
before broader rollout. Keep seller policy and multi-feature answers supervised.
Separate synthetic provider-response checks showed that free-form replies can
still claim a reservation, callback, or order confirmation without a recorded
action; routine provider-off results do not measure that. Source review also
found private bank-instruction values on a provider-capable translation path.
Keep these customer workflows out of unattended production rollout until
their action acknowledgement and translation boundaries are hardened.
