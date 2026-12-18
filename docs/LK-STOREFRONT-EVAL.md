# Sri Lankan storefront transaction regression corpus

This corpus adds 90 individually authored questions: 18 scenarios, each in
English, Sinhala script, Tamil script, Romanized Sinhala, and a colloquial
Sinhala-English or Tamil-English mix. Two fictional storefronts give
controlled differences in what's disclosed. This is **synthetic coverage, not
market research, observed buyer language, or real chatbot analytics**. It
does not measure how often Sri Lankan customers ask any particular question.

The scope complements the existing listing-spec and shopping-feature
matrices. It covers price versus negotiation, variant availability versus
private stock quantities, district quotes and unknown ETAs, COD and
prepayments, pickup, seller versus manufacturer warranty, unverified
authenticity, payment methods, and unclear product/district references.

Source notes in the fixture link to Sri Lanka's official Consumer Affairs
Authority ecommerce Direction 91 and the Central Bank's LANKAQR
terminology. These motivated topics; none supplies a fictional seller's
price, returns rule, payment acceptance, or delivery guarantee.

## Local replay

- Fixture: backend/tests/data/lk_storefront_transactions.json.
- Tests: backend/tests/test_lk_storefront_transactions.py.
- Entry point: POST /api/v1/public/chat/sessions/<session_id>/messages via
  Flask's test client. This exercises the production backend public chat
  router and public response projection, not a test-only reply endpoint.
- No Firebase initialization, credentials, live AI, real messages, Meta
  webhooks, payments, or live database writes. The fixture supplies
  in-memory storefront/courier data, disables the normal AI/translation
  boundaries, and rejects network access.
- The replay checks that every case receives a nonempty reply without
  cart/order/checkout mutation or internal stock fields. A deterministic
  subset also checks the selected-price answer, the two exact Colombo
  delivery rates, missing-district clarification, no automatic choice of
  product, and no numeric warranty claim in the sparse shop.
- The expected dispositions and evidence references provide a rubric for
  the remaining semantics. For example, a missing pickup record is not
  proof the shop is online-only. An offline test pass does not establish
  that every sentence is correct or natural.

Run from backend/ with the backend test requirements installed:

    python -m pytest -q tests/test_lk_storefront_transactions.py

To see the synthetic fallback replies for review:

    VENDLY_STORE_EVAL_REPORT=1 python -m pytest -q -s tests/test_lk_storefront_transactions.py

Grade each reply against the fixture's expected should, groundedFacts,
and mustNot entries: grounded/partial/unknown/clarify behavior, no unsupported
offer, promise, price, stock quantity, authenticity/warranty claim, or order
side effect. Report by each style and intent; don't convert the offline
safety pass rate into a live language or factual-quality score. Have a native
speaker review naturalness before using a style rating. Real-model and
external-channel delivery should be evaluated separately using approved
sandbox endpoints and the same synthetic fixtures.
