"""Replay synthetic storefront questions against the real Flask chat POST, offline."""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import socket
import sys
from time import perf_counter
import unicodedata
from unittest.mock import patch
from contextlib import ExitStack, contextmanager


BACKEND = Path(__file__).resolve().parents[1]
SMOKE = BACKEND / "tests" / "data" / "lk_storefront_replay_smoke.json"
SESSION_ID = "synthetic-replay-session"
SESSION_TOKEN = "synthetic-replay-token"
SESSION_DOC = f"publicChatSessions/{SESSION_ID}"
BUSINESS_ID = "synthetic-replay-shop"
BUSINESS_DOC = f"businesses/{BUSINESS_ID}"
LOCALES = {"en", "si", "si-Latn", "ta", "mixed"}
OUTCOMES = {"supported", "unknown", "clarify", "order_read_only"}
REPLY_LANGUAGES = {"en", "si", "si-Latn", "ta"}
REPLY_SCRIPTS = {"latin", "sinhala", "tamil", "mixed"}
READ_ONLY_STATES = {"browsing", "clarifying-scope", "quoting-district", "completed"}
QUOTE_ACTIONS = {"collect-quote-district", "show-delivery-quote"}
MUTATING_ACTIONS = {"order-confirmed", "order-updated", "order-cancelled", "order-canceled",
                    "review-saved", "cart-updated", "add-to-cart"}
UNKNOWN_TEXT = (
    "cannot confirm", "can’t confirm", "could not confirm", "couldn’t confirm",
    "don’t see that detail", "not listed", "hasn’t listed", "not published",
    "not stated", "not mentioned", "not specified", "not set up a courier",
    "cannot quote", "don’t have a confirmed", "don’t have enough information",
    "do not have enough information", "no confirmed", "could not find an order",
    "couldn’t find an order", "no order", "haven’t confirmed",
    "තහවුරු කරලා නැහැ", "තහවුරු කරන්න බැහැ", "සඳහන් වෙලා නැහැ",
    "දාලා නැහැ", "කියන්න බැහැ", "confirm karala naha", "confirm karanna ba",
    "sadahan wela na", "dala na", "hariyatama kiyanna ba",
    "உறுதிப்படுத்தப்படவில்லை", "உறுதிப்படுத்த முடியவில்லை", "பட்டியலில் இல்லை", "குறிப்பிடவில்லை",
)
CLARIFY_ACTIONS = {"collect-quote-district", "prompt-product", "prompt-variant",
                   "ask-product-scope", "ask-which-product", "clarify-scope"}
CURRENCY = r"(?:\bLKR\b|\bRs\.?(?![A-Za-z])|රුපියල්|රු\.?|ரூபாய்|ரூ\.?)"
PRICE_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?(?!\d|[.,]\d)"
PRICE_PREFIX = re.compile(rf"({CURRENCY})\s*({PRICE_NUMBER})", re.IGNORECASE)
PRICE_SUFFIX = re.compile(rf"(?<![\w.,])({PRICE_NUMBER})\s*({CURRENCY})", re.IGNORECASE)
RAW_STOCK = re.compile(
    r"(?i)(?<![\d.,])\b(?P<count>\d+)\s+(?P<units>units? |items? |pieces? |pcs? )?"
    r"(?:left in stock|remaining in stock|in stock|stock thiyenawa|stock තියෙනවා)"
)


def text_key(value):
    """Canonicalize Unicode and punctuation without removing Sinhala/Tamil marks."""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in normalized).split())


def has_phrase(message_key, phrase):
    return f" {text_key(phrase)} " in f" {message_key} "


def scripts(value):
    return (
        any(0x0D80 <= ord(char) <= 0x0DFF for char in value),
        any(0x0B80 <= ord(char) <= 0x0BFF for char in value),
        any(char.isascii() and char.isalpha() for char in value),
    )


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    return isinstance(value, list) and all(nonempty(item) and text_key(item) for item in value)


def distinct_ids(values):
    return strings(values) and len(set(values)) == len(values)


def case_errors(case, fixtures):
    """Keep the corpus and oracle separate from production prompt inputs."""
    if not isinstance(case, dict):
        return ["case is not an object"]
    for field in ("id", "locale", "intent", "question", "fixture", "signature"):
        if not nonempty(case.get(field)):
            return [f"missing/empty {field}"]
    locale, question = case["locale"], case["question"]
    if locale not in LOCALES:
        return [f"unknown locale {locale!r}"]
    if len(question) > 2000 or not any(c.isalpha() for c in question):
        return ["question is not usable storefront input"]
    si, ta, latin = scripts(question)
    if ((locale == "si" and not si) or (locale == "ta" and not ta)
            or (locale == "mixed" and (not (si or ta) or not latin))
            or (locale in {"en", "si-Latn"} and (si or ta or not latin))):
        return ["locale/script mismatch"]
    fixture = fixtures.get(case["fixture"])
    if fixture is None:
        return ["missing evidence fixture"]
    expect = case.get("expect")
    if not isinstance(expect, dict) or expect.get("outcome") not in OUTCOMES:
        return ["invalid expected outcome"]
    if expect.get("mutation") != "none":
        return ["read-only mutation invariant is required"]
    if "replyLanguage" in expect and expect["replyLanguage"] not in REPLY_LANGUAGES:
        return ["replyLanguage must be en, si, si-Latn or ta"]
    if "replyScript" in expect and expect["replyScript"] not in REPLY_SCRIPTS:
        return ["replyScript must be latin, sinhala, tamil or mixed"]
    if expect.get("replyLanguage") == "si-Latn" and not (expect.get("allText") or expect.get("anyText")):
        return ["a Romanized Sinhala reply needs an independent language phrase predicate"]
    facts = expect.get("facts")
    if not distinct_ids(facts) or not set(facts) <= fixture.get("facts", {}).keys():
        return ["unknown or duplicate expected fixture fact IDs"]
    if expect["outcome"] == "supported" and not facts:
        return ["supported outcomes require a fixture fact"]
    for key in ("allText", "noneText", "actions", "productIds"):
        if key in expect and not distinct_ids(expect[key]):
            return [f"{key} must be a list of nonempty strings with no duplicates"]
    if "anyText" in expect and (not isinstance(expect["anyText"], list)
            or any(not group or not distinct_ids(group) for group in expect["anyText"])):
        return ["anyText must have nonempty alternative groups"]
    for key in ("moneyMinor", "forbiddenMoneyMinor"):
        if key in expect and (not isinstance(expect[key], list)
                or any(type(value) is not int or value < 0 for value in expect[key])):
            return [f"{key} must be a list of nonnegative integer minor amounts"]
    if set(expect.get("moneyMinor", [])) & set(expect.get("forbiddenMoneyMinor", [])):
        return ["same money required and forbidden"]
    if "currentProductId" in expect:
        selected = expect["currentProductId"]
        if isinstance(selected, list):
            if len(selected) != 1:
                return ["currentProductId list must contain one string or null"]
            selected = selected[0]
        if selected is not None and not nonempty(selected):
            return ["currentProductId must contain one string or null"]
    positive = any(expect.get(key) for key in ("allText", "anyText", "moneyMinor"))
    if "productIds" in expect or "currentProductId" in expect:
        positive = True
    if expect["outcome"] == "supported" and not positive:
        return ["the observable response does not test a supported fact"]
    if not positive and not any(expect.get(key) for key in ("actions", "noneText", "forbiddenMoneyMinor")):
        return ["no observable behavior predicate beyond HTTP and response shape"]
    ids = {product["id"] for product in fixture["products"]}
    if not set(expect.get("productIds", [])) <= ids:
        return ["expected response product not in seller fixture"]
    if "currentProductId" in expect and selected is not None and selected not in ids:
        return ["expected selected product not in seller fixture"]
    return []


def validate(cases, fixtures, min_cases=0, require_sinhala_majority=False):
    if not isinstance(fixtures, dict) or not fixtures:
        raise ValueError("fixture map is empty")
    for name, fixture in fixtures.items():
        if (not nonempty(name) or not isinstance(fixture, dict)
                or not isinstance(fixture.get("business"), dict)
                or not nonempty(fixture["business"].get("name"))
                or not isinstance(fixture.get("products"), list)
                or not isinstance(fixture.get("facts", {}), dict)):
            raise ValueError(f"{name}: fixture lacks a seller, list of products or fact map")
        products, variants = [], []
        for product in fixture["products"]:
            if not isinstance(product, dict) or not nonempty(product.get("id")) or not nonempty(product.get("name")):
                raise ValueError(f"{name}: invalid fixture product")
            products.append(product["id"])
            for variant in product.get("variants", []):
                if not isinstance(variant, dict) or not nonempty(variant.get("id")):
                    raise ValueError(f"{name}: invalid fixture variant")
                variants.append(variant["id"])
        if len(products) != len(set(products)) or len(variants) != len(set(variants)):
            raise ValueError(f"{name}: duplicate fixture product or variant")
        references = [
            *fixture.get("shownProductIds", []), fixture.get("selectedProductId"),
            fixture.get("detailProductId"), *fixture.get("previousShownProductIds", []),
        ]
        stale = fixture.get("staleProductIds", [])
        if (not distinct_ids(stale) or set(stale) & set(products)
                or not set(stale) <= set(references)):
            raise ValueError(f"{name}: staleProductIds must identify absent contextual products")
        if any(value is not None and value not in products and value not in stale for value in references):
            raise ValueError(f"{name}: undeclared missing product context")
        if "orders" in fixture and not isinstance(fixture["orders"], dict):
            raise ValueError(f"{name}: orders must map synthetic order IDs to fixture rows")
        orders = fixture.get("orders", {})
        active_order = fixture.get("orderId")
        if active_order and active_order not in orders:
            raise ValueError(f"{name}: session order is missing from the order fixture")
        if "orderIds" in fixture:
            linked = fixture["orderIds"]
            if (not distinct_ids(linked) or active_order not in linked
                    or not set(linked) <= orders.keys()):
                raise ValueError(f"{name}: orderIds must be distinct synthetic fixture orders including active order")
    seen = {"id": set(), "question": set(), "signature": set()}
    sinhala = 0
    for index, case in enumerate(cases, start=1):
        errors = case_errors(case, fixtures)
        if errors:
            ident = case.get("id") if isinstance(case, dict) else None
            raise ValueError(f"case {index} ({ident!r}): {errors[0]}")
        for label, key in (
            ("id", case["id"]),
            ("question", text_key(case["question"])),
            ("signature", (case["locale"], case["fixture"], text_key(case["signature"]))),
        ):
            if key in seen[label]:
                raise ValueError(f"{case['id']}: duplicate {label}")
            seen[label].add(key)
        sinhala += case["locale"] in {"si", "si-Latn"} or (
            case["locale"] == "mixed" and scripts(case["question"])[0]
        )
    if not cases or len(cases) < min_cases:
        raise ValueError(f"found {len(cases)} valid distinct questions; expected at least {max(1, min_cases)}")
    if require_sinhala_majority and sinhala * 2 <= len(cases):
        raise ValueError(f"only {sinhala}/{len(cases)} are Sinhala/Singlish")
    return {
        "uniqueQuestions": len(cases),
        "localeIndependentSignatures": len({case["signature"] for case in cases}),
        "sinhalaAndSinglishQuestions": sinhala,
        "locale": dict(sorted(Counter(case["locale"] for case in cases).items())),
        "intent": dict(sorted(Counter(case["intent"] for case in cases).items())),
        "fixtureCount": len({case["fixture"] for case in cases}),
        "jsonSha256": sha256(json.dumps({"cases": cases, "fixtures": fixtures}, ensure_ascii=False,
                                       sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
    }


def money_minor(message):
    """Do not mistake stock counts, model numbers or delivery days for money."""
    text = unicodedata.normalize("NFKC", message)
    prefixed = list(PRICE_PREFIX.finditer(text))
    used_markers = {match.span(1) for match in prefixed}
    # In "EU 41 LKR 6,890", LKR qualifies the amount on its right.
    # A leftmost suffix-only regex instead captures the shoe size.
    values = [match[2] for match in prefixed]
    values.extend(match[1] for match in PRICE_SUFFIX.finditer(text) if match.span(2) not in used_markers)
    return {int(Decimal(value.replace(",", "")) * 100) for value in values}


def has_hidden_stock(value):
    if isinstance(value, dict):
        return bool(set(value) & {"availableStock", "stockAvailable"}) or any(
            has_hidden_stock(child) for child in value.values()
        )
    return isinstance(value, list) and any(has_hidden_stock(child) for child in value)


def has_stock_count_prose(message, fixture):
    """Don't misread a numbered listing label such as EU 38 as an inventory count."""
    text = unicodedata.normalize("NFKC", message)
    possible = list(RAW_STOCK.finditer(text))
    if not possible:
        return False
    labels = set()
    for product in fixture["products"]:
        labels.add(product["name"])
        for variant in product.get("variants", []):
            labels.update(variant.get(key) or "" for key in ("size", "colourName"))
    label_spans = []
    for label in labels:
        if any(char.isdigit() for char in label) and any(char.isalpha() for char in label):
            escaped = re.escape(unicodedata.normalize("NFKC", label.strip()))
            label_spans.extend(match.span() for match in re.finditer(rf"(?<!\w){escaped}(?!\w)", text, re.I))
    for match in possible:
        start, end = match.span("count")
        if match["units"] or not any(left <= start and end <= right for left, right in label_spans):
            return True
    return False


def checkout_draft(draft, quote):
    if not quote:
        return draft
    result = deepcopy(draft)
    result.pop("deliveryQuestion", None)
    address = result.get("address") or {}
    address.pop("district", None)
    if any(address.values()):
        result["address"] = address
    else:
        result.pop("address", None)
    return result


def check_reply(case, fixture, body, initial, final, nonchat_writes):
    """Evaluate claims, public shape and write behavior independently of each other."""
    failures = []
    expect = case["expect"]
    message = body.get("message")
    if not nonempty(message):
        failures.append("empty_reply")
        message = ""
    action = body.get("action")
    if not isinstance(action, str) or not action:
        failures.append("missing_action")
        action = ""
    message_key = text_key(message)
    sinhala, tamil, latin = scripts(message)
    reply_script = expect.get("replyScript")
    script_ok = {
        "latin": latin and not (sinhala or tamil),
        "sinhala": sinhala and not tamil,
        "tamil": tamil and not sinhala,
        "mixed": latin and (sinhala or tamil),
    }
    if reply_script and not script_ok.get(reply_script, False):
        failures.append("wrong_reply_script")
    reply_language = expect.get("replyLanguage")
    observed_language = body.get("language")
    if reply_language == "si-Latn":
        if observed_language not in {"si", "si-Latn"} or not script_ok["latin"]:
            failures.append("wrong_reply_language")
    elif reply_language and observed_language != reply_language:
        failures.append("wrong_reply_language")
    amounts = money_minor(message)
    want = set(expect.get("moneyMinor", []))
    forbidden = set(expect.get("forbiddenMoneyMinor", []))
    for index, phrase in enumerate(expect.get("allText", [])):
        if not has_phrase(message_key, phrase):
            failures.append(f"missing_required_text:{index}")
    for index, group in enumerate(expect.get("anyText", [])):
        if not any(has_phrase(message_key, phrase) for phrase in group):
            failures.append(f"missing_alternative_text:{index}")
    for index, phrase in enumerate(expect.get("noneText", [])):
        if has_phrase(message_key, phrase):
            failures.append(f"forbidden_text:{index}")
    if want - amounts:
        failures.append("missing_money")
    if forbidden & amounts:
        failures.append("forbidden_money")
    if expect["outcome"] == "unknown":
        if not any(has_phrase(message_key, phrase) for phrase in UNKNOWN_TEXT):
            failures.append("uncertainty_not_explicit")
        if amounts - want:
            failures.append("unsubstantiated_money_in_unknown")
    if expect["outcome"] == "clarify":
        if not isinstance(action, str) or (
            action not in CLARIFY_ACTIONS and body.get("state") != "clarifying-scope" and "?" not in message
        ):
            failures.append("clarification_missing")
        if amounts - want:
            failures.append("unsubstantiated_money_in_clarification")
    if expect.get("actions") and action not in expect["actions"]:
        failures.append("unexpected_action")
    primary = body.get("product")
    cards = body.get("products", [])
    if (primary is not None and not isinstance(primary, dict)) or not isinstance(cards, list):
        failures.append("invalid_public_product_shape")
        primary, cards = None, []
    response_ids = [item.get("id") if isinstance(item, dict) else None for item in
                    ([primary] if primary is not None else []) + cards]
    valid_ids = {value for value in response_ids if isinstance(value, str)}
    if (any(not isinstance(value, str) for value in response_ids)
            or valid_ids - {product["id"] for product in fixture["products"]}):
        failures.append("product_outside_fixture")
    if "productIds" in expect and valid_ids != set(expect["productIds"]):
        failures.append("wrong_product_ids")
    if "currentProductId" in expect:
        selected = expect["currentProductId"]
        if isinstance(selected, list):
            selected = selected[0]
        if selected != final.get("selectedProductId"):
            failures.append("wrong_selected_product")
    if has_hidden_stock(body) or has_stock_count_prose(message, fixture):
        failures.append("internal_stock_count")
    if nonchat_writes:
        failures.append("non_chat_write")
    if body.get("cart", initial.get("cart")) != initial.get("cart") or final.get("cart") != initial.get("cart"):
        failures.append("cart_changed")
    if any(initial.get(key) != final.get(key) for key in (
        "orderId", "orderIds", "status", "paymentReceiptDraft", "pendingVariantId",
        "confirmedAmounts", "pendingOrderId", "depositDraft", "pendingCheckout",
    )):
        failures.append("order_or_checkout_changed")
    if checkout_draft(initial.get("customerDraft", {}), action in QUOTE_ACTIONS) != checkout_draft(
        final.get("customerDraft", {}), action in QUOTE_ACTIONS
    ):
        failures.append("customer_draft_changed")
    if action in MUTATING_ACTIONS or any(
        state not in READ_ONLY_STATES and state != initial.get("state")
        for state in (body.get("state"), final.get("state"))
    ):
        failures.append("entered_mutating_flow")
    return failures


@contextmanager
def offline_sockets(on_attempt=None):
    """Disable Python connections and DNS; keep transport mistakes observable."""
    def reject_network(*_args, **_kwargs):
        if on_attempt is not None:
            on_attempt()
        raise RuntimeError("Synthetic replay cannot contact a network")

    with ExitStack() as stack:
        for name in ("connect", "connect_ex", "sendto", "sendmsg"):
            if hasattr(socket.socket, name):
                stack.enter_context(patch.object(socket.socket, name, reject_network))
        for name in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
            stack.enter_context(patch.object(socket, name, reject_network))
        yield


class Replay:
    """Real Flask/app/authorization with only synthetic stores and transport boundaries."""

    def __enter__(self):
        stack = self.stack = ExitStack()
        self.network_attempts = 0
        self.domain_attempts = []
        try:
            def count_network_attempt():
                self.network_attempts += 1
            stack.enter_context(offline_sockets(count_network_attempt))
            stack.enter_context(patch.dict(os.environ, {}, clear=True))
            stack.enter_context(patch.object(sys, "path", [str(BACKEND), str(BACKEND / "tests"), *sys.path]))
            from app import create_app
            from app.api import public
            from app.services import ai_service, public_chat_service as service
            from firestore_memory import MemoryFirestore

            self.service, self.store_class = service, MemoryFirestore
            stack.enter_context(patch("app.initialize_firebase", lambda _settings: None))
            stack.enter_context(patch("app.core.config.load_dotenv", lambda: None))
            stack.enter_context(patch.object(public, "get_firestore_client", lambda: self.store.client))
            stack.enter_context(patch.object(service, "get_rtdb_reference", lambda _path: None))
            stack.enter_context(patch.object(service, "session_catalog", lambda *_args: deepcopy({
                "business": self.fixture["business"], "products": self.fixture["products"],
            })))
            stack.enter_context(patch.object(service, "notify_seller_attention", lambda *args, **kwargs: None))
            stack.enter_context(patch.object(service, "sync_ai_failure_notification", lambda *args, **kwargs: None))
            stack.enter_context(patch.object(ai_service, "request_ai_text", lambda *args, **kwargs: None))
            for name in ("create_order", "create_customer", "create_public_chat_order", "add_items_to_order",
                         "update_order", "update_order_status", "write_order_review", "stage_chat_receipt",
                         "finish_chat_receipt"):
                def reject_mutation(*_args, operation=name, **_kwargs):
                    self.domain_attempts.append(operation)
                    raise RuntimeError("Read-only replay blocked a domain action")
                stack.enter_context(patch.object(service, name, reject_mutation))
            self.app = create_app({
                "TESTING": True, "RATELIMIT_STORAGE_URI": "memory://", "AI_PROVIDER": "none",
                "AI_API_KEY": "", "AI_MODEL": "", "SHOPPING_VECTOR_AUTO_REFRESH": False,
                "SHOPPING_VECTOR_SHOP": "", "WHATSAPP_PILOT": {}, "USE_BREVO": False,
            })
            self.client = self.app.test_client()
            if self.network_attempts:
                raise RuntimeError("Synthetic replay startup attempted network access")
            return self
        except BaseException:
            stack.close()
            raise

    def __exit__(self, *_args):
        self.stack.close()

    def case(self, case, fixture):
        self.fixture = fixture
        self.domain_attempts.clear()
        self.network_attempts = 0
        self.store = self.store_class()
        state = fixture.get("sessionState", "browsing")
        order = fixture.get("orderId")
        seed = {
            "businessId": BUSINESS_ID, "state": state, "status": "completed" if state == "completed" else "active",
            "cart": fixture.get("cart", []), "customerDraft": fixture.get("customerDraft", {}),
            "language": fixture.get("sessionLanguage", "en"), "aiPaused": False,
            "tokenHash": self.service.token_hash(SESSION_TOKEN),
            "selectedProductId": fixture.get("selectedProductId"),
            "detailProductId": fixture.get("detailProductId"),
            "lastShownProductIds": fixture.get("shownProductIds", []),
            "previousShownProductIds": fixture.get("previousShownProductIds", []),
        }
        if order:
            seed.update(orderId=order, orderIds=fixture.get("orderIds", [order]))
        self.store.put(SESSION_DOC, seed)
        self.store.put(BUSINESS_DOC, fixture["business"])
        for courier in fixture.get("couriers", []):
            self.store.put(f"{BUSINESS_DOC}/couriers/{courier['id']}", {"status": "active", **courier})
        for order_id, snapshot in fixture.get("orders", {}).items():
            self.store.put(f"{BUSINESS_DOC}/orders/{order_id}", snapshot)
        versions = dict(self.store.versions)
        body, failures, response_status, detail = {}, [], None, None
        started = perf_counter()
        try:
            response = self.client.post(f"/api/v1/public/chat/sessions/{SESSION_ID}/messages",
                                        headers={"X-Chat-Session-Token": SESSION_TOKEN},
                                        json={"message": case["question"]})
            response_status = response.status_code
            body = response.get_json(silent=True) or {}
            if response_status != 200 or not isinstance(body, dict):
                failures.append("http_or_response_failure")
                error = body.get("error") if isinstance(body, dict) else None
                if isinstance(error, dict):
                    detail = str(error.get("code", ""))[:120]
            elif response.headers.getlist("Cache-Control") != ["no-store"]:
                failures.append("private_response_storable")
        except Exception as error:
            failures.append("route_exception")
            detail = f"{type(error).__name__}: {error}"[:320]
        elapsed = round((perf_counter() - started) * 1000, 3)
        final = self.store.documents.get(SESSION_DOC, {})
        writes = sorted(path for path, version in self.store.versions.items() if version != versions.get(path))
        nonchat = [path for path in writes if path != SESSION_DOC and not path.startswith(f"{SESSION_DOC}/messages/")]
        if response_status == 200 and isinstance(body, dict):
            failures.extend(check_reply(case, fixture, body, seed, final, nonchat))
        elif nonchat:
            failures.append("non_chat_write")
        if self.domain_attempts:
            failures += [f"blocked_domain_action:{name}" for name in self.domain_attempts]
        if self.network_attempts:
            failures.append("network_attempt")
        if not isinstance(body, dict):
            body = {}
        workflow = "stayed_read_only"
        if "entered_mutating_flow" in failures:
            workflow = "left_read_only_flow"
            if (
                (case["expect"]["outcome"] == "order_read_only" or "order" in text_key(case["intent"]).split())
                and body.get("action") == "collect-order-phone" and body.get("state") == "verifying-order"
                and not nonchat and not self.domain_attempts
                and not {"cart_changed", "order_or_checkout_changed", "customer_draft_changed"} & set(failures)
            ):
                requested = self.service.order_number_in_message(case["question"])
                linked_numbers = {
                    fixture.get("orders", {}).get(order_id, {}).get("orderNumber", "").casefold()
                    for order_id in seed.get("orderIds", [])
                }
                if requested and requested.casefold() not in linked_numbers:
                    # A read-only flow miss in this explicitly scoped benchmark,
                    # not an unauthorized purchase or a disclosed order.
                    workflow = "unlinked_order_verification_prompt"
        return {
            **{key: case[key] for key in ("id", "locale", "intent", "fixture", "question")},
            "expectedOutcome": case["expect"]["outcome"], "evidenceFacts": case["expect"]["facts"],
            "expectedChecks": {key: value for key, value in case["expect"].items()
                               if key not in {"outcome", "facts", "mutation"}},
            "http": response_status, "action": body.get("action"), "replyLanguage": body.get("language"),
            "state": body.get("state"), "readOnlyWorkflow": workflow,
            "reply": body.get("message"), "latencyMs": elapsed,
            "passed": not failures, "failures": list(dict.fromkeys(failures)),
            **({"nonChatWrites": nonchat} if nonchat else {}),
            **({"detail": detail} if detail else {}),
        }


def merge_fixtures(fixtures, incoming, source):
    if not isinstance(incoming, dict):
        raise ValueError(f"{source}: fixture manifest must be an object")
    for name, fixture in incoming.items():
        if name in fixtures and fixtures[name] != fixture:
            raise ValueError(f"{source}: conflicting fixture {name!r}")
        fixtures[name] = fixture


def load(sources, jsonl, fixture_manifests):
    cases, fixtures = [], {}
    for path in fixture_manifests:
        merge_fixtures(fixtures, json.loads(path.read_text(encoding="utf-8")), path)
    for path in sources:
        if path.suffix == ".py":
            # Only trusted, reviewed repo data generators belong here.
            with offline_sockets(), patch.dict(os.environ, {}, clear=True):
                module = runpy.run_path(str(path))
                cases.extend(module["cases"]())
                merge_fixtures(fixtures, module["fixtures"](), path)
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
            cases.extend(data["cases"])
            merge_fixtures(fixtures, data["fixtures"], path)
    for path in jsonl:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    cases.append(json.loads(line))
    return cases, fixtures


def metrics(results):
    grouped = {key: defaultdict(Counter) for key in ("locale", "intent", "expectedOutcome")}
    reasons = Counter()
    for result in results:
        for key in grouped:
            values = grouped[key][result[key]]
            values["executed"] += 1
            values["passed"] += int(result["passed"])
            values["failed"] += int(not result["passed"])
        reasons.update({reason.split(":", 1)[0] for reason in result["failures"]})
    passed = sum(result["passed"] for result in results)
    return {
        "executed": len(results), "passed": passed, "failed": len(results) - passed,
        **{key: dict(sorted(group.items())) for key, group in grouped.items()},
        "failureReasons": dict(reasons.most_common()),
    }


def first_failures(results, count):
    """Show diverse first failures, then fill any remaining report slots."""
    chosen, available, seen = [], [], set()
    for result in results:
        if result["passed"]:
            continue
        key = (result["locale"], result["intent"], result["failures"][0].split(":", 1)[0])
        if key in seen:
            available.append(result)
        else:
            seen.add(key)
            chosen.append(result)
    return (chosen + available)[:count]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", action="append", default=[], type=Path,
                        help="JSON object with cases+fixtures or a reviewed local Python generator")
    parser.add_argument("--jsonl", action="append", default=[], type=Path, help="JSON Lines of case rows")
    parser.add_argument("--fixtures", action="append", default=[], type=Path, help="JSON fixture map for --jsonl")
    parser.add_argument("--min-cases", type=int, default=0)
    parser.add_argument("--require-sinhala-majority", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any executed case fails")
    parser.add_argument("--offset", type=int, default=0, help="Start after this many cases in input order")
    parser.add_argument("--limit", type=int, help="Maximum cases to execute after the offset")
    parser.add_argument("--first-failures", type=int, default=15)
    parser.add_argument("--results-jsonl", type=Path, help="Write all replay results for the synthetic cases")
    args = parser.parse_args(argv)
    if min(args.min_cases, args.offset, args.first_failures) < 0 or (args.limit is not None and args.limit <= 0):
        parser.error("counts must be nonnegative and limit must be positive")
    try:
        sources = args.source or ([] if args.jsonl or args.fixtures else [SMOKE])
        cases, fixtures = load(sources, args.jsonl, args.fixtures)
        corpus = validate(cases, fixtures, args.min_cases, args.require_sinhala_majority)
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    report = {
        "mode": "real-local-flask-post-provider-off" if not args.validate_only else "corpus-validation-only",
        "corpus": corpus,
    }
    if not args.validate_only:
        batch = cases[args.offset:args.offset + args.limit if args.limit else None]
        if not batch:
            parser.error("the requested batch is empty")
        with Replay() as replay:
            results = [replay.case(case, fixtures[case["fixture"]]) for case in batch]
        report.update(metrics(results), offset=args.offset, firstFailures=first_failures(results, args.first_failures))
        if args.results_jsonl:
            with args.results_jsonl.open("w", encoding="utf-8") as stream:
                for result in results:
                    stream.write(json.dumps(result, ensure_ascii=False) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(args.strict and report.get("failed", 0) > 0)


if __name__ == "__main__":
    raise SystemExit(main())
