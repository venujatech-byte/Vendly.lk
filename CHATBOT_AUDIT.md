# Vendly storefront chatbot and Messenger audit

12 December 2026 · Backend review on main · Changes tested locally

## What a customer should experience

A customer asks “Buds Pro eke playback eka kochchara da? Wessata use karanna puluwanda?” The listing says “Playback up to 8 hours with ANC off” and gives no water rating.

An example storefront reply is “ANC off karala Buds Pro eke playback eka up to 8 hours. Wessata use karanna puluwanda kiyala listing eke sadahan wela na. E gana mama balala kiyannam.”

The storefront flags the unanswered question for the shop. Messenger and WhatsApp first ask “E gana balala kiyannada?” If the customer accepts, the shop receives the original question. A notification cannot guarantee a response time.

## Findings and fixes

| Priority | Failure observed or identified in code | Change and verification |
| --- | --- | --- |
| High | A shorter name could win when a customer asked about Buds Pro. A stale product link could override later choices. | Use the longest overlapping name or code, keep separate comparison targets and resolve follow-ups against the selected item or displayed order. Conversation tests cover overlapping models in four language styles. |
| High | A customer’s guessed 12 hours passed validation against an 8-hour listing. | Focused answers require quoted listing evidence. Check numeric values against evidence, keep model names usable and reject unsupported guesses. The failing 12-hour case now passes. |
| High | A Messenger classifier mistake let a general answer about porcelain replace the shop’s ceramic mug description. | Exact names, references to displayed items and list positions bypass the general answer route. A signed webhook test deliberately misclassifies the first product question. |
| High | A matching battery line could close a second question about rain during an AI outage. | Keep the known spec and request follow-up for a separate question. The Romanized Sinhala regression checks the original message reaches the shop. |
| Medium | Long descriptions and products late in the catalogue could lose the only relevant detail. | Include both saved description fields up to 4,000 characters each for focused questions. Rank larger catalogues before selecting 24 entries. Tests cover late facts, translated search terms and conditional HDMI support. |
| Medium | A Tamil battery question received English even with the correct language classification. | Ask for native script and try one checked translation when a native-script question gets no matching script. Reject changed numeric values and fall back to local handling if the translation fails. |
| Medium | The language menu consumed first questions. Romanized Sinhala switched scripts after handoff confirmation. | Answer first text questions directly, keep greeting and Get Started menus, and use the pending question’s script for confirmation. Signed webhook tests cover these turns. |
| Medium | Messenger could lose the answer when Meta rejected quick replies. | Retry the text alone on HTTP 400, split long text at word boundaries when possible and ignore malformed events. A mocked Send API test checks the retry. |

## How the answer is built

1. [Chat routing](backend/app/services/public_chat_service.py) combines the current message, language, checkout state, selected product and recently displayed products. The classifier can suggest search terms. The shop catalogue determines which items exist.
2. [AI service](backend/app/services/ai_service.py) sends focused product facts, including descriptions, variant prices, availability and warranty. The model supplies an answer, evidence snippets and a missing-detail flag. History helps resolve references. The shopper sees the reply without internal markers.
3. When generation fails, the router can quote relevant passages or use structured facts such as price and stock. Saved shop policies handle shop rules such as warranty claims. A product warranty period alone does not establish the claim procedure.
4. [Messenger](backend/app/services/messenger_service.py) converts Page events to the [shared messaging flow](backend/app/services/whatsapp_service.py). The integration tests exercise signature rejection, Page isolation, echo filtering, duplicate delivery, seller pause and manual replies, and private payment links.

## Verification and remaining limits

**The first 1,329 backend tests passed** in 81.77 seconds. The final live check used the configured AI providers with synthetic data and exercised intent classification and focused answer generation separately from webhook delivery.

| Synthetic question | Final live result |
| --- | --- |
| Do Demo Buds Pro last 12 hours? | Corrected the guess to up to 8 hours with ANC off. |
| How long does the battery last, and can I wear these swimming? | Gave the conditional runtime and flagged swimming suitability as unspecified. |
| Battery එක කොච්චර වෙලා තියෙනවද? | Replied in Sinhala with the runtime and ANC condition. Also mentioned USB-C charging, which was accurate but unnecessary. |
| Battery eka kochchara wela yanawada? | “Battery eka up to 8 hours (ANC off).” |
| பேட்டரி எவ்வளவு நேரம் நீடிக்கும்? | “பேட்டரி ANC ஆஃப் நிலையில் அதிகபட்சம் 8 மணி நேரம் வரை நீடிக்கும்.” |

The primary provider sometimes needed the configured fallback. In an earlier run, the 12-hour question produced no accepted AI answer. The cause could not be reproduced. The chat route can still use saved product text in that case. These examples demonstrate specific behaviors and do not establish an accuracy rate.

Run the backend suite from the repository root with `cd backend && .venv/bin/python -m pytest -q`. The main regression files are [prompt tests](backend/tests/test_ai_prompt.py), [conversation tests](backend/tests/test_chat_conversation.py), [catalogue tests](backend/tests/test_public_catalog.py) and [messaging tests](backend/tests/test_whatsapp_pilot.py).

- Evidence matching checks text and numbers. It cannot prove that every paraphrase preserves the right unit, negation or condition. Catalogue recommendations and comparison tables have separate generation paths.
- During an outage, matching depends on wording. A second question separated by a question mark can trigger follow-up. Several requests packed into a single clause can still be missed.
- Messenger tests use signed synthetic events and mocked outbound calls. Live Page subscription, permissions and delivery remain unverified. Before rollout, follow the [Messenger setup](README.md), send a product question from a test account, confirm a missing detail reaches the inbox once, then pause automation and send a manual reply.

## Follow-up shopping audit

The [question bank](CHATBOT_QUESTIONS.md) contains 163 distinct customer messages. [178 regression cases](backend/tests/test_shopping_questions.py) exercise filters, comparisons, recommendations, evidence validation, missing information and provider outages. They use synthetic listings and simulated provider responses where needed. They do not represent 178 live model calls.

During the initial test run, 43 of 73 cases failed. The matcher counted “SIM not supported” as a positive and mistook the end of “nano” for “no”. A budget could become an ordinary feature word, and a comparison of two named models could include a third model. Those cases now pass. The filter also distinguishes a notification from the ability to place a call or play a video.

The ten example requests were also exercised through the chat router with the configured AI providers, synthetic listings and a simulated database. Providers sometimes returned rate limits. The results below include rule-based fallbacks.

| Customer request | Observed result |
| --- | --- |
| Best earbud | Echo Pro, citing ANC, playback and other listing details |
| Best power bank | Pocket Max, citing its 20,000 mAh capacity |
| Earbuds with ANC | Echo Pro only, excluding the ENC-only and ANC-negative models |
| Power banks below Rs 2,000 | Pocket Go at Rs 1,990, excluding Pocket Plus at exactly Rs 2,000 |
| Smart watches with SIM | Orbit Ultra with a Nano SIM slot |
| Smart watch eken call ganna puluwanda | Orbit Fit, with the paired phone requirement |
| Smart watch eken YouTube yanna puluwanda | Orbit Ultra with YouTube video playback |
| Mevatin hodama eka mokakda | Echo Pro from the displayed pair, preserving the ANC-off playback condition |
| Better earbud than this | Echo Pro as an alternative to the selected Echo Lite |
| Compare Echo Pro and Echo Lite | Only those two models, with prices, Bluetooth versions, ANC, ENC and conditional playback times |

A recommendation uses a named candidate, a reason and supporting text from that candidate. If the model supplies no usable choice, the fallback can pick by listed playback time for earbuds or capacity for power banks. Charging speed requests use wattage. A named priority can change the answer. Missing data, different test conditions and subjective preferences limit such comparisons. The fallback asks for priorities when it cannot establish a winner. A quoted passage and matching numbers still cannot guarantee that every conclusion is correct.

The shopping audit suite passed all 1,507 tests, including the 178 shopping cases.

## Website, WhatsApp and Messenger checks

All three channels use the store catalogue and the same shopping context, budget follow-ups, recommendation and product-answer functions. WhatsApp shopping AI now defaults to enabled. Existing servers with an explicit `WHATSAPP_SHOPPING_AI_ENABLED=false` still opt out. The website can notify the seller directly. The messaging channels ask before forwarding a question. Their message formats, menu sizes and private payment links remain specific to each channel.

Messenger tests cover product galleries, quick replies, signed incoming photo messages from approved Meta hosts and comparison images. Tests simulate rejected uploads for WhatsApp and Messenger after a cash-on-delivery, deposit or full-transfer checkout. The retry sends an itemized PNG without repeating checkout. Receipt records exclude bank and customer contact details. The image confirms the order and does not assert that a transfer cleared. Meta delivery tests used mocked network calls. No live customer messages were sent.

## Extended multilingual checks

The [additional question bank](CHATBOT_LISTING_QUESTIONS.md) covers 520 messages across 26 synthetic products. The cases group 130 facts into four language styles. They check the selected model, the relevant seller text in the reply, the language setting, the browsing state and an unchanged cart. All three channel types exercise the same cases with the provider unavailable, for 1,560 routing checks. The fallback may quote English seller text within a localized response.

The first website run failed 82 cases. Substring matching treated “laptop” as “top”, questions about USB Power Delivery triggered shipping quotes, and questions about the location of a mouse receiver returned the shop address. Other cases missed battery details and Romanized Sinhala language cues. The fixes also let the answer model use translated search terms from this turn as hints. The validator rejects hints presented as listing evidence.

A separate live experiment shuffled five listing sentences and twenty questions per product. The provider was asked to associate each question with one sentence. Of the first 480 usable classifications, 479 selected the intended sentence. Two batches were unavailable. A retry with clarified instructions matched the remaining 40 questions and corrected the backlight question. These numbers measure evidence selection. They do not measure the correctness of 520 independently generated natural-language replies.

A live follow-up on the backlight question initially inferred that changing the colour was impossible from a listing that only stated white lighting with three brightness levels. Two regression cases reject the observed English and Romanized Sinhala denials even when the model marks its answer complete. A final live run in both languages stated that the backlight is white and colour adjustment is unspecified. The code also retrieves “backlight” when a customer types “light”.

Final verification after the channel and interpretation changes passed all 3,436 backend tests in 88.67 seconds.
