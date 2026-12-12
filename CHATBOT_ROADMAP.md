# Vendly chatbot roadmap

Proposed on 13 December 2026 · Website, WhatsApp and Facebook Messenger

**First release goal** — A shopper can ask for a feature in their own words, compare the results, choose “the second one” and order the exact variant shown. The reply, cards, cart and receipt must agree.

The milestones below are proposed work. Their order reflects dependencies. Dates depend on the team, catalogue size and results of the pilot.

## Starting point

Vendly already has a shared shopping router, seller policy answers, product search, recommendations, cart and checkout, order tracking and receipt generation. Keep those paths operational during the rollout.

- [Chat router](backend/app/services/public_chat_service.py) currently resolves some cards from names in generated text. The numbered-list fix in `0a8ccac` reduces mismatches, but similar names and omitted models remain risks.
- [AI service](backend/app/services/ai_service.py) ranks larger catalogues by word overlap and sends up to 24 candidates for catalogue answers. An indirect request can miss the right item before the model sees it.
- An unavailable-feature request currently alerts the seller. Follow-up is manual. Until automatic subscriptions exist, avoid promising an automatic message.
- The [audit](CHATBOT_AUDIT.md) documents [163 shopping questions](CHATBOT_QUESTIONS.md) and [520 multilingual listing questions](CHATBOT_LISTING_QUESTIONS.md). These provide regression cases. They do not establish live answer quality.

## Milestones

| Order | Deliverable | Depends on | Ready to release when |
|---|---|---|---|
| 0 | Record the baseline and build a repeatable evaluation | Existing audit | The same input, shop snapshot and expected results can be replayed on all three channels. |
| 1 | Use product and variant IDs for replies, cards and selections | 0 | Every numbered choice opens the intended product, including after a stock change or a retry. |
| 2 | Extract seller-backed specifications | 1 | Sellers can inspect supporting text, correct a fact and remove obsolete information. |
| 3 | Understand multilingual requirements and remember preferences | 1, 2 | Follow-ups preserve valid constraints and apply corrections without changing the cart. |
| 4 | Pilot hybrid retrieval and recommendations | 2, 3 | Retrieval improves on unseen questions without weakening factual accuracy, shop isolation or response time. |
| 5 | Make checkout interruption-safe | 1, 3 | A customer can pause, ask a question, edit and resume. A repeated confirmation creates one order. |
| 6 | Add availability subscriptions and seller feedback | 2, 3 | Only opted-in customers receive matching alerts. Sellers can resolve recurring knowledge gaps. |
| 7 | Add image and voice search | 4, 5 | Uncertain matches prompt clarification. A photo or transcript alone never places an order. |

Checkout and seller feedback can proceed independently of the retrieval pilot once their prerequisites pass.

## First sprint — keep the selected product consistent

- [ ] **QA** — Save fixtures with similar names, missing features, duplicate names, multiple variants and two shops selling the same model. Record expected ordered IDs, answer facts, language, cart changes and follow-up targets.
- [ ] **Backend** — In `catalogue_entry`, include stable identifiers for eligible products. Ask the model for ordered product IDs and short supported reasons. Reject unknown, duplicate, unpublished or cross-shop IDs. Keep a deterministic fallback for malformed responses and provider outages.
- [ ] **Backend** — Build names, prices, numbering, images and `lastShownProductIds` from one validated list. Apply channel limits before numbering. Recheck the chosen variant and current price before checkout. Ask again if the offer changed.
- [ ] **Channel integration** — Verify website cards, WhatsApp choices and Messenger buttons against the same fixture. Keep equivalent choices available through pagination when layouts differ.
- [ ] **QA** — Extend [shopping tests](backend/tests/test_shopping_questions.py), [card matching tests](backend/tests/test_products_named_in.py) and [messaging tests](backend/tests/test_whatsapp_pilot.py). Replay the examples below before enabling the new path for a pilot shop.

| Customer input or event | Expected behaviour |
|---|---|
| “ANC thiyena earbuds monawada?” | Only confirmed ANC products appear. If the answer lists R60i NC then P30i, show those two cards in that order. |
| “Deweni eka black dekak denna” | Resolve P30i from the displayed list. Check black stock for two units. Ask if the variant is ambiguous. |
| “Oyala laga SIM danna puluwan smartwatch thiyenavada?” | Search for SIM support. Exclude Bluetooth-only watches. If no listing confirms support, say there is no confirmed match and offer follow-up. |
| Product sells out after the cards appear | Explain the change. Never substitute another model or silently change quantity. |
| AI returns another shop's ID or a nonexistent ID | Discard the invalid selection. Never display or add it to the cart. |

## Implementation notes for later milestones

### 2. Seller knowledge

Start with earbuds, smartwatches and power banks. Extract features on listing changes and backfill existing products in batches. Store the source field, exact evidence, conditions, listing revision and seller corrections. Distinguish supported, explicitly unsupported and unknown. Keep “8 hours with ANC off” separate from case runtime. Keep shop-wide policies separate from product claims. Invalidate stale evidence on edits and removal.

### 3. Language and memory

Parse English, Sinhala, Romanized Sinhala, Tamil and mixed messages into category, strict requirements, preferences, budget, use case and references to displayed products. Keep the original message for tone. Treat “bus eke sadde adu wenna” as an intent to reduce noise and distinguish it from microphone noise reduction. Ask one short question when the choice depends on it.

Store preferences in the current session. “6000 wenakan balanna” changes the budget while retaining ANC. A new category clears incompatible filters. Use seller-style wording such as “Man meka recommend karanawa” and give a reason grounded in the listing. Allow the seller to configure tone and reply length.

### 4. Hybrid retrieval-augmented generation (RAG)

1. Compare the current search against structured filters plus keyword search. Then add multilingual vector search as a separate experiment. Evaluate Firestore vector search before adding infrastructure.
2. Scope every query to the authorized shop and published catalogue before retrieval. Match model codes exactly. Retrieve relevant seller passages by meaning, merge results by product ID and rank by the shopper's priorities. Apply hard constraints before presenting a recommendation.
3. Retrieve full evidence for shortlisted products. Validate each claim and condition against that product. Fetch stock, prices, delivery and order status from the backend at request time. Keep personal and payment data out of the search index.
4. Test shops with 10, 100 and 1,000 products, including a relevant listing beyond position 24. Add a reranker only if it improves measured relevance enough to justify latency and cost. Keep the simpler search if it wins.

### 5. Checkout and order management

Reuse existing backend operations for cart changes, delivery quotes, order confirmation, tracking and receipts. Let AI propose an action. The backend checks authorization, variant, quantity, total and checkout state. Preserve the pending step during a product or policy question. Never treat “yes” to a warranty question as order confirmation. Deduplicate repeated webhook events and verify receipt retries cannot recreate orders.

### 6. Availability and seller feedback

Offer explicit opt-in by shop, product or required features, budget and channel. Recheck stock, consent and channel eligibility before sending. Deduplicate alerts and provide unsubscribe. Keep manual seller follow-up available. Group unanswered questions by product and missing fact. Publish seller-approved answers only and measure whether repeated questions decline.

### 7. Images and voice

Match photos to catalogue candidates and transcribe voice notes into the same search workflow. Ask for confirmation when a model, quantity or address is ambiguous. Define media retention and deletion before the pilot.

## Evaluation and rollout

Expand the existing 683 questions toward 2,000 distinct scenarios. Running each on three channels gives 6,000 channel checks. Track those separately from live AI calls and real-device delivery tests. Keep an unseen set for release decisions and include native-speaker reviews of all four writing styles.

| Proposed release check | How to measure |
|---|---|
| Zero critical errors in the release suite | Block on cross-shop exposure, unrelated cards, wrong variants, unauthorized changes, duplicate orders or unsupported price and stock claims. |
| At least 95% retrieval recall at five for single-answer cases | Count how often the expected listing appears among the first five candidates. Report by language and shop size. |
| At least 95% correct, supported answers in each language group | Review held-out replies against source facts, conditions and expected handling of unknowns. Score naturalness separately. |
| Operational performance | Record baseline and pilot p95 reply time, provider failure rate, cost per completed order, checkout completion and seller handoffs. Set latency and cost limits before live rollout. |

1. Run the backend suite with `cd backend && .venv/bin/python -m pytest -q --tb=short`. Compare retrieval methods with the same model and catalogue snapshot.
2. Replay candidate replies without sending messages or executing orders. Compare providers separately using identical evidence.
3. Enable one pilot shop. Verify real website, WhatsApp and Messenger interactions with test accounts, including images, choices, handoff and receipts.
4. Expand in stages after review. Keep the previous route available per shop. Roll back on any critical error and preserve existing carts, orders and receipts.

## Design references

[Shopify cart and variant IDs](https://shopify.dev/docs/agents/carts-and-checkout/cart-mcp) · [Gorgias knowledge and actions](https://docs.gorgias.com/en-US/ai-agent-explained-497772) · [Microsoft retrieval guidance](https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/rag/rag-information-retrieval) · [Firestore vector search](https://docs.cloud.google.com/firestore/native/docs/vector-search)
