# Vendly Flask API

This service is the trusted application layer between the React dashboard and
Firebase. It verifies Firebase Authentication tokens before accessing business
data in Firestore. Product media is uploaded to Cloudinary and its secure URL
is saved in Firestore.

The complete project setup and implemented feature list are documented in the
repository root `README.md`.

## Local setup

1. Create a Firebase service-account JSON file from the Firebase console.
2. Keep that JSON file outside the repository.
3. Copy `.env.example` to `.env`.
   On Linux/macOS, run `chmod 600 .env` so only the account running Flask can
   read or change server credentials. Keep `.env` out of Git and apply the same
   permission when creating or replacing it on a server.
4. Set `FIREBASE_SERVICE_ACCOUNT_PATH` to the JSON file's absolute path.
5. Set `FIREBASE_PROJECT_ID` and the allowed frontend origins.
6. Create a free Cloudinary account and set `CLOUDINARY_CLOUD_NAME`,
   `CLOUDINARY_API_KEY` and `CLOUDINARY_API_SECRET`.

Run the API from this directory:

```powershell
.\.venv\Scripts\python.exe run.py
```

The local API starts at `http://127.0.0.1:5000`. Its health endpoint is:

```text
GET http://127.0.0.1:5000/api/v1/health
```

Never put the service-account JSON contents in React, a `VITE_*` variable, or
GitHub.

## Optional Linux staging dependency snapshot

Use this only in an isolated staging virtual environment running Linux x86_64,
glibc 2.41, and CPython 3.12.16. The file records the 65 versions audited for
this environment, including pip 26.3. Constraints only pin versions of packages
already selected by the requirements or dependency resolver; they do not
install the entire inventory or provision pip. Use a staging environment with
that installer already provisioned from an approved package source.

From `backend/`, set `STAGING_PY` to the staging interpreter and run:

```sh
(
  set -eu
  : "${STAGING_PY:?Set this to the interpreter in the isolated staging venv}"
  "$STAGING_PY" -I -B - <<'PYTHON'
import importlib.metadata as metadata
import platform
import sys

expected = ('linux', 'x86_64', 'CPython', '3.12.16', ('glibc', '2.41'))
actual = (sys.platform, platform.machine(), platform.python_implementation(),
          platform.python_version(), platform.libc_ver())
try:
    installer = metadata.version('pip')
except metadata.PackageNotFoundError:
    installer = None
if sys.prefix == sys.base_prefix or actual != expected or installer != '26.3':
    raise SystemExit('Unsupported staging environment for this snapshot; no packages installed.')
PYTHON
  "$STAGING_PY" -m pip install -r requirements.txt \
    -c constraints/staging-linux-x86_64-cpython312.txt
  "$STAGING_PY" -m pip check
)
```

This is an opt-in record of versions, not a hash lock or a current advisory
check. Offline tests checked installed metadata; a fresh install with these
constraints has not been tested. Default setup and deployment are unchanged.

## PayHere sandbox billing

The dashboard Settings menu can start a PayHere sandbox checkout for a paid
Vendly plan. Add these values to `backend/.env`:

```env
PAYHERE_SANDBOX=true
PAYHERE_MERCHANT_ID=your_sandbox_merchant_id
PAYHERE_MERCHANT_SECRET=your_sandbox_merchant_secret
FRONTEND_PUBLIC_URL=http://localhost:5173
BACKEND_PUBLIC_URL=https://your-public-backend.example.com
```

`PAYHERE_MERCHANT_SECRET` must remain in Flask and must never be added to a
`VITE_*` variable. PayHere posts the signed payment result to
`/api/v1/billing/payhere/notify`. Because PayHere cannot call a localhost URL,
use a deployed backend or a temporary HTTPS tunnel while testing the complete
callback flow. The return URL only reopens Billing; the signed callback is what
activates the paid plan.

## Public endpoint rate limits

The catalogue, chatbot and public checkout endpoints are rate limited. The
default `memory://` storage is suitable for local development and one API
process. Before scaling the API to multiple processes or servers, configure a
shared rate-limit storage service through `RATE_LIMIT_STORAGE_URI`.

For an API served directly by Nginx on the same machine, the optional
`GUEST_CHAT_IP_LIMIT_ENABLED=true` adds a per-IP quota across guest chat
sessions. Configure the API's Nginx proxy location to connect to Flask on
loopback and overwrite the header unconditionally:

```nginx
proxy_set_header X-Vendly-Client-IP $remote_addr;
```

Before enabling the flag, verify that Nginx sees the client IP and that the
production Flask listener is reachable only through that proxy. If a CDN or
another proxy is added, recheck that assumption. Flask trusts this custom
header only from a loopback peer. Without a valid header, it counts the peer
address. With `memory://`, limits apply separately in each worker.

### Chatbot checkout contact fields

The public chat endpoint collects a required primary phone and an optional `secondaryPhoneNumber` (customers may reply `skip`), followed by `address.line1`, `address.district`, `address.city`, and optional `deliveryNote`. The session draft is saved after each message and the order is created only after an explicit confirmation.

### Seller WhatsApp connections

Set `WHATSAPP_CREDENTIAL_KEY` in the Flask service environment to a Fernet
key. Generate it once in a secure terminal with
`python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`.
Keep the key outside the repository and Firestore. All backend instances must
use the same key. Keep a secure copy to restore access to existing connections.
Set `FRONTEND_PUBLIC_URL` and `BACKEND_PUBLIC_URL` to their HTTPS origins.

Each store owner can open **Settings → WhatsApp**, enter the Phone Number ID,
access token and App Secret from the store's Meta app, and choose a webhook
verify token. After saving, copy the callback URL shown in Vendly into that
Meta app, enter the same verify token and subscribe to `messages`.
Log only the webhook path at Nginx and Gunicorn. Meta sends the verify
token as a query parameter during callback verification.
Use a separate Meta app and number for each store. The settings API returns
connection metadata while credentials are encrypted in Firestore. To replace
credentials, enter all fields again. Disconnect removes the stored credentials
and stops webhook routing for that store.

WhatsApp uses the Vendly storefront chatbot and published catalogue. A new
conversation offers English, Sinhala and Tamil. Product details arrive as
a card, full description, photo gallery and the approved review preview.
Customers can use the action menus for cart, similar products, reviews and
delivery fees. Bank transfers still use the private Vendly payment page.
The bot remembers the products it showed, the customer's budget and simple
shopping preferences. It asks one follow-up when it needs a budget or delivery
district, and asks before forwarding an unanswered question to the seller.

The website, Messenger and WhatsApp use the configured storefront AI for
shopping by default. An explicit `WHATSAPP_SHOPPING_AI_ENABLED=false` preserves
the WhatsApp opt-out on existing deployments. Set it to `true` for parity.
The provider receives shopping text, recent shopping context and relevant
catalogue facts. Meta checkout fields and receipt images stay out of model
requests. If the provider fails, local rules still handle selection, prices,
budget matching, delivery and checkout.

Both messaging channels send a PNG order receipt after a successful checkout.
It excludes bank and contact details. A bank transfer still requires verification.
Photos in Messenger use Meta CDN links and the shared private upload flow.
Install DejaVu Sans and Noto Sans Sinhala and Tamil on the backend for image text.

WhatsApp chats show their verified sender number in Vendly Messages. The chat's
pause control stops bot replies while keeping new WhatsApp messages available
in the seller inbox. Sellers can reply from Messages during WhatsApp's
24-hour customer service window, including while the bot is paused. Existing
chats acquire the reply routing fields on their next incoming message.

### Optional server-configured WhatsApp pilot for one store

Use Meta's WhatsApp Cloud API test number and an approved test recipient first.
The pilot uses the existing Vendly catalogue, checkout and seller inbox.
`seller` links to the store's contact page.

1. Put the pilot values in the Flask service environment. Set
   `WHATSAPP_STORE_CODE` to the Vendly code from `/s/<code>`,
   `WHATSAPP_PHONE_NUMBER_ID` to Meta's ID for the connected number,
   and `WHATSAPP_GRAPH_VERSION` to the API version selected in Meta.
   Set `WHATSAPP_APP_SECRET` and `WHATSAPP_ACCESS_TOKEN` using the Meta app,
   and generate a separate random value for `WHATSAPP_VERIFY_TOKEN`. Keep
   those values on the server. Set `FRONTEND_PUBLIC_URL` to the HTTPS origin
   of the matching frontend deployment.
2. Deploy the Flask API and frontend. In Meta, use the Flask API URL
   `https://<api-host>/api/v1/webhooks/whatsapp` as the callback, enter the
   matching verify token and subscribe to the WhatsApp `messages` field for
   the test account.
3. From the approved recipient, send a greeting and ask to order a product
   by name. Finish checkout with COD once, then test a bank transfer order.
   Open the private payment link, send a synthetic receipt and enter the
   amount. Verify the report from the seller's Vendly Messages. Reply
   `payment link` to refresh an expired link for the current order.

The pilot responds to incoming messages within WhatsApp's 24-hour service
window. Automated order updates appear in Vendly. Payment links expire after
one hour and only cover the current order in the conversation. Leave the
WhatsApp settings blank to disable the pilot.

The webhook stores a deduplication record for each incoming message. Before a
wider rollout, configure Firestore TTL for the `expiresAt` field on the
`whatsappEvents` collection group to remove delivery records after seven days.

### Remove old stock counts from chat history

After deploying the backend that removes stock counts from new messages, run
`python scripts/redact_legacy_chat_stock.py --project PROJECT_ID --database-url DATABASE_URL`
from the backend virtual environment. This dry run only prints how many saved
messages would change. Run again with `--apply` to update Realtime Database and
Firestore chat history, then repeat the dry run to check for remaining records.
The script keeps the conversation and removes recognised stock count fields
and wording in older assistant replies.
