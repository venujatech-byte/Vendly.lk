# Vendly chatbot roadmap

Proposed on 13 December 2026 · Website, WhatsApp and Facebook Messenger

**First release goal** — A shopper can ask for a feature in their own words, compare the results, choose “the second one” and order the exact variant shown. The reply, cards, cart and receipt must agree.

## Branch implementation and rollout

The shared implementation is on `feature/chatbot-roadmap`. The milestones below remain release criteria. A production pilot, provider comparison and real-device delivery checks are pending.

| Area | What is ready for evaluation | Boundary |
|---|---|---|
| Shopping results | The AI can select ordered product IDs from a shop-scoped candidate list. The backend supplies prices, names, cards and the saved order for “second one”. | Older plain-text replies still use name matching. Structured lists show up to 12 website choices or 10 Meta choices per page. Type “show more” for the next page. |
| Seller knowledge | Edit Product shows detected facts and source lines. Edit the description or additional details to correct them. | Extraction uses patterns for supported specifications on the current record. No backfill or AI-generated product claims are required. Unrecognized specifications can still be answered from descriptions. |
| Preferences | The shared router understands selected indirect use cases and carries a feature and price ceiling through short refinements. Settings includes AI tone and length. | Preferences are session-scoped. The presets guide generated replies. Built-in checkout prompts keep their own wording. |
| Search | Keyword ranking now includes multilingual concepts and confirmed listing evidence. A single-shop vector pilot can combine semantic and lexical ranks. | The vector pilot is off by default. Retrieval still starts from the public catalogue. A new inventory revision invalidates the shared catalogue cache. This adds Firestore reads on cache hits. |
| Checkout | An ordinal, named variant and quantity can resolve to a specific cart line. Warranty, saved policies and supported product questions keep an active draft. Customers can say “hari order eka continue karamu” to repeat the pending step. Interrupted final confirmations require an explicit order command. | Other interruptions need further testing. Use the current confirmation buttons or “confirm order”. |
| Availability | Eligible feature searches offer an alert. The seller inbox groups up to 20 recent product and category gaps per loaded conversation. | One watch per session. This dashboard covers loaded conversations, not a historical report. |
| Media | Type “photo search” before sending a product photo. Website voice dictation produces an editable draft. Supported Meta voice messages require a confirmation tap. | Photo search reads printed model labels. It does not identify arbitrary objects by appearance. Provider-dependent features require configuration below. |

### Follow-ups and seller feedback

The existing classifier can return a shopping goal and a list of required capabilities. The server limits the goals to read-only operations, checks capabilities against the listing and resolves choices against the current shop. A one-card recommendation retains the prior group. Recent history sent to AI is limited to six messages of 200 characters each, in addition to the shopping context and listing facts.

The chat also keeps up to eight recently discussed product IDs in the session. A power bank comparison can use those IDs to resolve capacities such as “30000 ekei 20000 ekei”. If several models match, the next reply can complete the comparison within ten minutes. The backend checks the current catalogue again before showing the pair. Cheapest ANC and ENC searches retain the feature and price ceiling for price changes and “show more”. Switching categories clears incompatible filters.

The inbox groups unanswered topics from loaded chats. Selecting a topic filters conversations. Sellers correct information in the product editor. Raw customer replies are never published automatically. During checkout, supported questions about the items in the cart use local evidence. Test unfamiliar interruptions before rollout.

### Seller reporting

Open **Analytics → AI Chatbot** beside Forecast at `/analytics?view=chatbot` with the same `customers:read` permission as Messages. The page reads reporting fields from the shop’s latest 300 sessions, skips hidden chats and flags a truncated result. Refresh to reload. Date and channel filters run locally. Select an unanswered topic to open a matching conversation in Messages.

**All recorded** includes older conversation totals. Daily figures start when dated recording is deployed. The server assigns each reply and its usage to its completion day in Sri Lanka time. Each session keeps the latest 30 active days and 20 recent unanswered topics. No earlier usage is assigned to a guessed date. A chat that starts checkout one day and completes it the next counts once across the combined period. The seller help count shows current status for the measured chats.

Backend timing uses up to 30 recent replies per chat for totals or per chat per day for dated filters. Network delivery time is excluded. Concurrent session updates can overlap. Costs are estimates for text models only and exclude embeddings, speech, vision and Meta charges. Missing usage, unconfigured rates and failed calls mark the affected estimate unavailable. Messages retains its smaller summary of loaded conversations.

Set `SHOPPING_RATES` to a JSON object keyed by the configured provider and model. Each value is a pair of USD prices per million input and output tokens. For example, `{"example/model":[1,2]}` uses fictitious rates. Leave it empty until actual contracted rates have been verified.

### Local verification

Run from `backend/` with the project's virtual environment. The normal suite uses fresh sessions for the 520 listing questions. The expanded run repeats each question with another product selected, a non-empty cart and an outdated product list.

```sh
VENDLY_CHAT_FOLLOWUPS=1 .venv/bin/python -m pytest -q tests/test_listing_questions.py
.venv/bin/python -m pytest -q --ignore=tests/test_listing_questions.py
```

The follow-up suite combines 520 direct questions and 1,560 related prompts referring to a selected item, a second card or a third card after a removal. These 2,080 synthetic scenarios exercise 130 source facts across four writing styles and three channels. They are related templates, so keep a separate unseen set for release decisions. Set `VENDLY_CHAT_MATRIX=1` separately to replay direct questions with stale selections and populated carts. Both modes disable live model calls.

Run `.venv/bin/python scripts/evaluate_shopping.py` for 36 offline retrieval checks across four writing styles and catalogue sizes of 10, 100 and 1,000. A JSON snapshot path can replace the smoke cases. Provide one shop's public `products` array with stable IDs and a `cases` array of objects with `question`, `expectedId` and `language`. The report measures keyword and concept ranking, excluding vector and generation latency. The smoke set placed all 36 targets in the top five. It cannot establish real-world accuracy or the benefit of vectors.

Run `npm run build` and `npm run lint` from `frontend/`. The build warns about chunks larger than 500 kB.

### Optional pilot configuration

Keep credentials in the backend environment. Start with synthetic shop data. Review data handling and retention with the operator of each provider before introducing customer data.

1. **Vector search.** Set `SHOPPING_VECTOR_SHOP` to a single business ID. Set `SHOPPING_EMBEDDING_URL` to a full HTTPS endpoint accepting OpenAI-compatible embeddings requests, plus `SHOPPING_EMBEDDING_MODEL` and, if needed, `SHOPPING_EMBEDDING_KEY`. The indexer submits the shop's active product names, brands, categories and both description fields in batches. The lookup submits short classifier search hints. Keep personal data out of both. Configure a Firestore cosine-compatible vector index for the `shoppingVectors` collection on field `embedding` with the model's dimension (up to 2,048). Keep this collection private to the server.
2. From `backend/`, preview changes with `.venv/bin/python scripts/index_shopping_vectors.py BUSINESS_ID`. Adding `--apply` calls the provider and writes or deletes vectors. Set `SHOPPING_VECTOR_AUTO_REFRESH=true` only after approving embedding costs. Active product saves check their revision and synchronously embed changed text for the selected shop. Archiving removes the record. Provider outages leave the product saved. Reconcile using the script after outages, bulk changes or a model change. The script stores a vector and a hash of the model and listing. Search ignores stale or out-of-scope records. Only candidate sets above 24 with shopping hints use the pilot. Clear the shop setting to revert to local ranking.
3. **Availability.** Customers reply “notify me” within 20 minutes to opt in for 30 days. “stop alerts” cancels. A watch can trigger on the next browsing turn. To check between visits, preview with `.venv/bin/python scripts/process_shopping_alerts.py BUSINESS_ID`. Scheduling this command with `--send` enables delivery. It writes website chat messages and uses existing Meta senders only within an eligible inbound window. No scheduler is installed by this branch. The pilot scans the active shop catalogue per eligible watch. Measure reads before scaling. A transaction consumes the watch before delivery to prevent duplicate sends. Unconfirmed Meta delivery flags the chat for manual review.
4. **Media.** Set `SHOPPING_VISION_MODEL` to a compatible vision model on the configured primary AI endpoint. A browsing customer has two minutes after “photo search” to send an uncaptioned product image. Only the resized image is submitted for label reading. The search path saves the response, without storing the original photo in Vendly. Ordinary attachments and payment uploads keep their existing paths. Set `SHOPPING_VOICE_ENABLED=true` and configure `GROQ_API_KEY` to transcribe supported Meta voice notes during browsing. Transcription sends audio to the configured speech endpoint. The preview can be stored in the existing event and menu records. Send or discard within two minutes. Expiration limits use of the menu and does not guarantee deletion of stored data. Website dictation depends on browser speech recognition. Leave the media settings unset to disable external media processing in the backend.

The [initial audit](CHATBOT_AUDIT.md), [163 shopping questions](CHATBOT_QUESTIONS.md) and [520 multilingual listing questions](CHATBOT_LISTING_QUESTIONS.md) document the starting point.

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

- [x] **QA** — Save fixtures with similar names, missing features, duplicate names, multiple variants and two shops selling the same model. Record expected ordered IDs, answer facts, language, cart changes and follow-up targets.
- [x] **Backend** — In `_catalogue_rows`, include stable identifiers for eligible products. Ask the model for ordered product IDs and short supported reasons. Reject unknown, duplicate, unpublished or cross-shop IDs. Keep a deterministic fallback for malformed responses and provider outages.
- [x] **Backend** — Build names, prices, numbering, images and `lastShownProductIds` from one validated list. Apply channel limits before numbering. Recheck the chosen variant and current price before checkout. Ask again if the offer changed.
- [x] **Channel integration** — Verify website cards, WhatsApp choices and Messenger buttons against the same fixture. Keep equivalent choices available through pagination when layouts differ.
- [x] **QA** — Extend [shopping tests](backend/tests/test_shopping_questions.py), [card matching tests](backend/tests/test_products_named_in.py) and [messaging tests](backend/tests/test_whatsapp_pilot.py). Replay the examples below before enabling the new path for a pilot shop.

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
