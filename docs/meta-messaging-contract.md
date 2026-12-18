# WhatsApp and Messenger delivery in Vendly

## What the backend handles

- WhatsApp and Messenger share Vendly’s shopping and checkout logic. A signed
  webhook is still scoped to the configured phone number or Page. Multiple
  messages can arrive together; malformed items, status updates and Messenger
  echoes are not customer messages.
- Once a reply is ready, Vendly saves it before sending. Retrying that webhook
  reuses the saved reply instead of running checkout again. For supported format
  rejections, Vendly saves the plain-text fallback before attempting it.
- A queued bot reply is checked against the current conversation and seller
  pause state before sending. A pause cannot recall a request already sent to
  Meta. A seller can still reply manually within the channel’s reply window.

## Limits to verify before wider rollout

- **Acceptance is not delivery.** An HTTP success is the API accepting the
  request, not proof the customer received or read it. Vendly does not reconcile
  asynchronous delivery/read statuses. If a request times out after Meta
  accepted it, automatic webhook replay can send that part again. A seller
  seeing an uncertain manual-send result should check the conversation before
  retrying. Do not describe this as exactly-once delivery.
- **WhatsApp usernames:** customer messages in which Meta supplies only a
  business-scoped user ID (BSUID), not a phone number, are not supported by this
  version. Before enabling this audience, verify the selected Cloud API
  version’s inbound and outbound BSUID fields, reconcile a verified BSUID and
  phone number to one existing conversation, and preserve orders, deduplication
  and manual replies. Do not show a BSUID as a phone number or merge
  conversations across stores or Meta accounts.
- **Reply windows:** ordinary manual replies use a 24-hour window. Nothing in
  these changes enables proactive messages outside that window. Out-of-window
  outreach needs its own use case, provider approval where required and tests.

## Verify locally

From the backend directory, using the project’s virtual environment:

    python -m pytest -q tests/test_whatsapp_pilot.py tests/test_messaging_channel_contract.py

These tests use synthetic signed requests, an in-memory Firestore transport
and mocked outbound requests. They do not verify real provider permissions,
subscriptions or device delivery. Use the [WhatsApp pilot setup](../backend/README.md)
and [Messenger setup](../README.md#5-facebook-messenger-setup) for a separate
smoke test with approved test accounts.

Meta references: [Webhook setup](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/),
[Messenger Send API](https://developers.facebook.com/docs/graph-api/reference/page/messages/),
[WhatsApp status callbacks](https://www.postman.com/meta/whatsapp-business-platform/request/rgtfq23/message-status-update-notifications),
and [WhatsApp business-scoped user IDs](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids/).
