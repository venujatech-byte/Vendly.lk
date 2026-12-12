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

**1,329 backend tests passed** in 81.77 seconds. The final live check used the configured AI providers with synthetic data and exercised intent classification and focused answer generation separately from webhook delivery.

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
