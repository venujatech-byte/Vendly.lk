# Vendly chatimprove release review

This is a defensive source and dependency review, not a penetration-test
report or a production sign-off. It started at branch commit
`28a0b9361e6cc631c74a76484b4ee7ef628466c9`. Testing used fictional storefronts,
synthetic signed webhooks and mocked requests. No live buyer conversations,
real payments, production credentials, real Meta sends or live Firebase
writes were needed.

See the [market comparison and multilingual replay rubric](vendly-conversation-patterns.md)
for the later 3,417-question acceptance work.

## Changes and how to check them

| Area | What changed | Relevant coverage |
|---|---|---|
| Buyer conversations | Separate the answer language from the product's language. English, Sinhala, Tamil and Romanized Sinhala have grounded product-answer paths. Answers keep stated limits, distinguish playback from mAh, and admit when a seller has not disclosed something. Payment and pickup answers preserve published terms without guessing. | [Sri Lankan transaction corpus](LK-STOREFRONT-EVAL.md), `test_product_grounding.py`, `test_product_fallback.py`, `test_lk_payment_grounding.py`, `test_lk_pickup_grounding.py`. |
| Meta channels | Keep good events in mixed signed batches; persist supported format fallbacks before retry; re-check ownership and seller pause before sending; don't consume product questions as language preferences; describe availability reminders as checks on the next inbound message. | `test_whatsapp_pilot.py` and `test_messaging_channel_contract.py`. See [delivery and identity limits](meta-messaging-contract.md). |
| Identity and data | Optional and required paths apply the same verified identity/email rules. Conversation claims coordinate ownership and linked orders in a transaction. Private chat, order history and private media responses prohibit caching. Common contact details and order references in public chat are kept out of optional AI prompts and history. | `test_auth_boundaries.py`, `test_chat_claim_boundaries.py`, `test_guest_order_email_security.py`, `test_public_response_caching.py`, `test_public_chat_ai_privacy.py`. |
| Money and quantity | Budget matching uses exact minor units and the buyable variant's current price. Invalid fractional/oversized cart quantities are rejected rather than silently changed. COD settlement and dashboard changes keep actual zero/partial receipts and don't invent amounts. | `test_chat_money_boundaries.py`, `test_chat_draft_quantities.py`, `test_numbers.py`, `test_order_payments.py`, `test_cod_reconciliation.py`, `frontend/tests/codSettlementAmounts.test.mjs`. |

On Dec 18, 2026 (UTC) the official npm advisory audit reported five affected
names on the original production lock, then zero known advisories on both
the updated production dependency selection and the full updated lock
(193 recorded dependencies). The affected packages updated were DOMPurify,
protobufjs, React Router, React Router DOM and websocket-driver. The Python
PyPA audit against PyPI reported no known advisories among the 65 packages
in the tested backend environment; the branch also raises the Flask floor
to 3.1.3. These are point-in-time results for the tested dependency versions,
not guarantees about other hosts or future advisories. Package lifecycle
scripts were disabled for verification installs.

## Local and staging checks

From `backend/` with the project's test dependencies installed, run
`python -m pytest -q`. From `frontend/`, with dependencies installed from the
lock file, run `node --test src/data/*.test.mjs src/services/*.test.mjs tests/chatAnalytics.test.mjs tests/codSettlementAmounts.test.mjs`
and `npm run build`. Use isolated credentials/config for any subsequent
browser, emulator, or external-provider run. Socket-blocked test results are
not evidence that production Firebase rules or Meta device delivery work.

Before deploying:

1. On a test store, have a native speaker review actual model replies in all
   four languages and the code-switched cases; verify unknown prices,
   compatibility and shop policies aren't invented. Grounding checks are
   intentionally bounded, not general proof of meaning. The contact-data guard
   recognizes common patterns, not every possible form of personal data.
2. Run a live-channel smoke test only with your approved Meta test accounts.
   Verify webhook subscriptions, permissions, connection to the right shop,
   delivery to devices, seller pause and payment-link handoff. Ordinary
   replies don't provide proactive outreach, BSUID-only WhatsApp identities
   aren't supported, and delivery is not guaranteed exactly once.
3. Verify the deployed service uses a shared rate-limit store for multiple
   workers. If opting into the guest IP limit, the local ingress must overwrite
   the trusted client-IP header and keep direct application access private.
   Run the [demo-only real-time rule checks](realtime-access-rollout.md) before
   changing deployed permissions. No live ingress, credentials, permissions,
   Firebase rules or production logs were inspected in this review.
4. Decide how you want existing paid orders repriced after address/courier
   changes, or after tariff changes, before changing that behavior. No
   historical totals, payments, or refund policies were retroactively altered.
