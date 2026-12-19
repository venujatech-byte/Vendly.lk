import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from time import monotonic

from firebase_admin import auth as firebase_auth, firestore
from flask import current_app, g, has_request_context
from google.api_core.exceptions import GoogleAPICallError, RetryError
from google.protobuf.timestamp_pb2 import Timestamp
from google.cloud import firestore as google_firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.core.errors import ApiError
from app.services.cache_revision_service import mark_cache_changed
from app.services.queued_stock_offer import (
    STOCK_WATCH_CLAIM, bind_queued_stock_offer, clear_stock_watch, queued_stock_offer_current,
)
from app.services.stock_watch_advice import (
    WATCH_LIFETIME_DAYS, local_stock_watch_stop_ack, stock_watch_advice_locale, stock_watch_advice_text,
    stock_watch_advice_topic, stock_watch_stop_locale,
)
from app.core.firebase import get_rtdb_reference
from app.services import realtime_access_service
from app.core.serialization import serialize_snapshot
from app.services.customer_contact_service import customer_order_contact
from app.services.message_service import _message_rows, chat_day
from app.services.linked_public_policy import linked_public_policy_question
from app.services.customer_service import (
    create_customer,
    list_customers,
    normalize_sri_lankan_phone,
    validate_customer,
)
from app.services.listing_specs import (
    BATTERY_CAPACITY, BATTERY_RUNTIME, NOISE_FEATURES, WATER_RESISTANCE, WATCH_FEATURES,
    product_description_lines, product_spec_support, FEATURE_PATTERNS, shopping_concepts,
)
from app.services.ai_service import (
    ANSWERED_MARKER,
    CatalogueSelection,
    money_text,
    MISSING_FACT_MARKER,
    ai_status,
    detect_chat_language,
    description_excerpt,
    evidence_words,
    generate_catalogue_answer,
    generate_comparison_answer,
    generate_product_answer,
    read_product_label,
    generate_storefront_intent,
    generate_general_answer,
    shopping_reply_language,
    translate_chat_message,
)
from app.services.chat_event_service import notify_seller_attention
from app.services.chat_receipt_text import receipt_chat_text
from app.services.checkout_quote_revision import (
    checkout_cart_key, new_checkout_quote, require_checkout_quote, stale_checkout_quote,
    stored_checkout_quote, update_checkout_at_revision,
)
from app.services.media_service import upload_chat_data_url
from app.services.chat_payment_service import (
    chat_payment_report_reference,
    chat_payment_report_summary,
    finish_chat_receipt,
    parse_chat_transfer_amount,
    stage_chat_receipt,
)
from app.services.checkout_preview_text import checkout_preview_text
from app.services.checkout_requote_text import checkout_requote_text
from app.services.conditional_delivery_policy import (
    delivery_policy_locale, delivery_policy_reply, delivery_policy_request,
)
from app.services.courier_service import (
    available_waybill_sequence,
    district_display_name,
    district_first_kg_price,
    exact_district_label,
    find_district_in_text,
    is_known_district,
    normalize_district,
    recommend_couriers,
)
from app.services.delivery_fee_prerequisites import fee_prerequisite_question, fee_prerequisite_reply
from app.services.frame_tabletop_stand import frame_stand_question, frame_stand_reply
from app.services.operations_service import sync_ai_failure_notification
from app.services.numbers import non_negative_integer
from app.services.shopping_parcel_estimate import (
    MAX_ESTIMATE_KG, parcel_estimate_request, parcel_fee_label, parcel_weight_label,
)
from app.services.order_privacy_reply import private_order_scope_text, requests_other_shoppers_order_data
from app.services.order_cancellation_reply import (
    cancellation_locale, cancellation_text, confirms_cancellation,
)
from app.services.order_service import (
    CUSTOMER_CANCELLABLE_STATUSES,
    ORDER_MERGE_TOTAL_BELOW_PAID,
    can_report_chat_transfer,
    add_items_to_order,
    create_order,
    order_accepts_more_items,
    update_order,
    update_order_status,
)
from app.services.local_order_confirmation import placed_order_text
from app.services.private_order_change_reply import explicit_order_escalation, order_change_text, passive_order_action
from app.services.private_payment_reply import (
    bank_details_for_display, bank_transfer_question, confirmed_bank_transfer_text, details_after_checkout,
    explicit_payment_purchase, payment_reply_locale, safe_public_payment_policy,
)
from app.services.public_checkout_help import (
    CHECKOUT_HELP, CHECKOUT_QUANTITY_HELP, checkout_help_locale, checkout_quantity_help_locale,
)
from app.services.public_cash_collection import cash_collection_reply, pre_order_cash_collection_topics
from app.services.public_payment_comparison import preorder_payment_comparison_locale, preorder_payment_comparison_reply
from app.services.public_district_coverage import district_coverage_request, public_district_coverage_reply
from app.services.public_district_eta import district_eta_request, public_district_eta_reply
from app.services.public_catalog_service import (
    customer_catalogue,
    get_public_product,
    get_public_store,
    public_product,
)
from app.services.local_order_total import linked_order_total_reply_request, recorded_order_total_text
from app.services.local_waybill_status import linked_waybill_status_request, linked_waybill_status_text
from app.services.local_order_status import (
    is_linked_status_question, linked_delivery_status_question, order_status_locale, order_verification_text,
    recorded_order_status_text,
    status_reference_excluded,
)
from app.services.linked_receipt_review import (
    own_receipt_review_locale, own_receipt_review_reply, own_receipt_review_state,
)
from app.services.public_order_payment_read import (
    asks_order_payment_status, order_payment_message, order_payment_method_locale,
    order_payment_method_message, payment_verification_locale,
)
from app.services.linked_order_read_consent import (
    linked_only_order_status_request, unconfirmed_linked_order_text,
)
from app.services.pending_order_verification_consent import (
    pending_phone_opt_out_locale, pending_phone_opt_out_text,
)
from app.services.text import optional_text, required_text, word_characters
from app.services.public_seller_contact import seller_contact_information_reply, seller_contact_information_request
from app.services.public_shop_hours import ordinary_shop_hours_locale, public_shop_hours_reply
from app.services.public_current_shop_hours import (
    current_shop_hours_reply, current_shop_hours_request, recurring_sunday_hours_reply,
)
from app.services.review_service import (
    list_public_product_reviews,
    list_public_seller_reviews,
    write_order_review,
)
from app.services.refund_policy_reply import refund_policy_language, refund_policy_reply, refund_policy_topic
from app.services.public_custom_colour_returns import custom_colour_return_question, custom_colour_return_reply
from app.services.public_defect_reporting import (
    defective_reporting_fact, defective_reporting_locale, defective_reporting_reply,
)
from app.services.public_linear_material_quote import (
    public_linear_material_question, public_linear_material_reply, published_linear_material_quote,
)
from app.services.public_swatch_price import (
    public_swatch_price_question, published_swatch_price_minor, swatch_price_reply,
)
from app.services.public_wrong_delivery_review import (
    wrong_delivery_question, wrong_delivery_review_reply, wrong_delivery_review_rule,
)
from app.services.return_policy_reply import is_return_window_question, return_policy_locale, return_policy_text
from app.services.shipping_transport_reply import shipping_transport_ask, shipping_transport_locale, shipping_transport_reply
from app.services.shopping_box_inclusion import (
    box_listing_reference, box_listing_unknown, single_box_reply, single_box_request,
)
from app.services.shopping_clarification import (
    MAX_CHOICES as MAX_LISTING_CHOICES, listing_choice, listing_detail_text, listing_topic,
    buyer_qualified_base_price, scoped_listing_price, shortlist_question, shortlist_romanized,
    single_default_price, unmatched_listing_price, variant_detail_text, variant_question,
)
from app.services.shopping_cold_holding import cold_holding_question, cold_holding_reply
from app.services.shopping_delivered_estimate import (
    checkout_free_estimate_draft, delivered_estimate_reply, delivered_estimate_request,
)
from app.services.shopping_exterior_span import (
    exterior_short_targets, exterior_short_value_labels,
    exterior_span_locale, exterior_span_question, exterior_span_reply, exterior_span_targets,
    exterior_three_model_names, exterior_unresolved_third,
)
from app.services.shopping_holding_capacity import (
    holding_capacity_locale, holding_capacity_question, holding_capacity_reply, holding_capacity_target,
)
from app.services.shopping_item_money import catalogue_price_currency, item_money_question, item_money_reply
from app.services.shopping_item_quote import item_quote_question, item_quote_text
from app.services.shopping_pair_box import paired_box_reply, paired_box_request, paired_box_targets
from app.services.shopping_physical_port import physical_port_reply, physical_port_request
from app.services.shopping_local_budget import (
    local_budget_locale, local_budget_question, local_budget_text, marked_budget_prices_are_lkr,
    marked_budget_text, marked_singlish_budget_question,
)
from app.services.shopping_private_history import has_private_payment_value, is_legacy_private_payment_text
from app.services.shop_voucher_minimum import (
    published_minimum, voucher_minimum_question, voucher_minimum_reply, voucher_reply_locale,
)
from app.services.shopping_split_names import split_name_reference
from app.services.shopping_device_runtime import (
    device_locale, device_model_reference, device_model_unknown, device_question, device_reply, device_slot_unknown,
)
from app.services.shopping_specific_facts import (
    answer_specific_fact, is_pre_purchase_technical_question, requested_specific_fact,
)
from app.services.shopping_variant_choice import (
    matching_variant_sku, matching_variant_sku_pair, variant_choice_locale, variant_choice_reply,
    variant_identity_prompt, variant_listing_prompt, variant_request,
)
from app.services.branch_pickup_reply import branch_pickup_locale, branch_pickup_question, branch_pickup_reply
from app.services.pickup_revalidation_reply import pickup_revalidation_question, public_pickup_revalidation_reply
from app.services.maintenance_scope_reply import maintenance_scope_question, maintenance_scope_reply
from app.services.rental_quote_policy_reply import public_rental_quote_reply, rental_quote_hold_question
from app.services.shop_pickup_feasibility import (
    pickup_confirmation_notice_locale, pickup_confirmation_notice_reply, pickup_feasibility_text,
    pickup_reply_locale, pickup_request_kind,
)
from app.services.shown_price_rank import (
    has_current_rank_only, named_price_categories, rank_member_count, shown_price_direction,
    shown_price_locale, shown_price_reply,
)
from app.services.shopping_stock_count import stock_count_locale, stock_count_reply
from app.services.shopper_language import (
    coarse_language, isolated_reply_locale, language_selection as language_selection, parse_reply_request,
    requested_language, set_turn_reply_locale, turn_reply_locale,
)
from app.services.storefront_policies import (
    STORE_POLICY_QUESTIONS, is_cod_collection_question, is_payment_methods_question, is_sinhala_return_question,
    is_warranty_courier_refund_question, match_store_policy_question, warranty_courier_refund_evidence,
)
from app.services.public_listing_condition import (
    listed_condition, listing_condition_question, listing_condition_reply,
)
from app.services.public_warranty_duration import (
    listed_model_warranty_months, public_warranty_duration_question, public_warranty_duration_reply,
)
from app.services.warranty_policy_reply import warranty_policy_locale, warranty_policy_text, warranty_question
from app.services.whatsapp_messages import comparison_feature_rows, comparison_grid, conversation_text

META_CHAT_CHANNELS = {"whatsapp", "messenger"}

# The review flow. Named `collecting-*` on purpose: those states are excluded
# from intent classification, and here too the message IS the data - a rating,
# a sentence, a photo.
REVIEW_STATES = {
    "collecting-review-product",
    "collecting-review-rating",
    "collecting-review-text",
    "collecting-review-photo",
    "collecting-review-seller-rating",
}

MAX_REVIEW_PHOTOS = 4

RATING_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "terrible": 1, "bad": 2, "ok": 3, "okay": 3, "good": 4, "great": 5,
    "excellent": 5, "perfect": 5,
}

SKIP_WORDS = {"skip", "no", "nope", "done", "finish", "nathi", "epa", "නැහැ", "එපා", "වෙන්න"}


def parse_star_rating(message):
    """Read 1-5 from "4", "4/5", "four stars", four star emoji, or "good"."""
    text = str(message).strip().casefold()
    stars = text.count("⭐") + text.count("★")

    if 1 <= stars <= 5:
        return stars

    digits = re.search(r"\b([1-5])\b", text)
    if digits:
        return int(digits.group(1))

    for word, value in RATING_WORDS.items():
        if word in text.split():
            return value

    return None


def wants_to_skip(message):
    return bool(set(str(message).casefold().split()) & SKIP_WORDS)


PRODUCT_STOP_WORDS = {
    "the",
    "and",
    "for",
    "with",
    "this",
    "that",
    "product",
    "item",
}

# ponytail: these keyword sets are the deterministic intent ladder. They carry
# the Sinhala and Tamil wording customers actually use, plus the romanised
# Sinhala most people type on a phone. Replace the whole ladder with an AI
# intent classifier (see generate_business_assistant_intent) when the phrase
# lists start needing a new entry every week.
ORDER_INTENT_PHRASES = {
    "i want to order",
    "place order",
    "buy this",
    "order this",
    "ready to order",
    "checkout",
    "order karanna",
    "ganna one",
    "ganna ona",
    "mata one",
    "ඕඩර් කරන්න",
    "ගන්න ඕන",
    "ගන්න ඕනේ",
    "මට ඕන",
    "ஆர்டர் செய்ய",
    "வாங்க வேண்டும்",
}

CONFIRMATION_PHRASES = {
    "yes",
    "yes confirm",
    "confirm",
    "confirm order",
    "submit order",
    "place it",
    "ok",
    "okay",
    "ow",
    "ehenam",
    "හරි",
    "ඔව්",
    "ඔව්, තහවුරු කරන්න",
    "තහවුරු කරන්න",
    "ஆம்",
    "சரி",
    "உறுதிப்படுத்து",
}

NEW_ORDER_PHRASES = {
    "another order",
    "new order",
    "order again",
    "place another order",
    "make another order",
    "buy something else",
    "aluth order",
    "තව ඕඩර්",
    "අලුත් ඕඩර්",
    "නව ඇණවුම",
    "மற்றொரு ஆர்டர்",
    "புதிய ஆர்டர்",
}

ORDER_ENQUIRY_WORDS = {
    "status",
    "ship",
    "shipped",
    "shipping",
    "deliver",
    "delivered",
    "delivery",
    "track",
    "tracking",
    "waybill",
    "packed",
    "dispatch",
    "arrive",
    "arrival",
    "තත්ත්වය",
    "බෙදාහැරීම",
    "ලැබුණාද",
    "එවලාද",
    "ට්‍රැක්",
    "நிலை",
    "டெலிவரி",
    "கண்காணி",
    "வந்ததா",
}

# "show my cart" carries no product name, so without this it fell through to
# product resolution and the customer was asked which product they meant.
CART_PHRASES = (
    "my cart",
    "the cart",
    "in cart",
    "my basket",
    "my order so far",
    "what did i add",
    "what have i added",
    "cart eke",
    "cart එකේ",
    "mage cart",
    "මගේ cart",
    "බඩු ලැයිස්තුව",
)

CATALOG_PHRASES = {
    "show products",
    "show catalogue",
    "show catalog",
    "what do you have",
    "mokakda thiyenne",
    "monawada thiyenne",
    "නිෂ්පාදන",
    "මොනවද තියෙන්නේ",
    "බඩු පෙන්නන්න",
    "පෙන්නන්න",
    "பொருட்கள்",
    "என்ன இருக்கு",
    "காட்டுங்கள்",
}

ALTERNATIVE_PHRASES = {
    "not satisfied",
    "not interested",
    "don't like",
    "do not like",
    "something else",
    "similar product",
    "similar items",
    "other option",
    "other item",
    "another product",
    "wenna deyak",
    # Romanised Sinhala for "are there others like this one".
    "me vage",
    "meka wage",
    "mewa vage",
    "vage thawa",
    "wage thawa",
    "thawa ewa",
    "thava ewa",
    "wenath",
    "වගේ තව",
    "වෙන එකක්",
    "වෙනත්",
    "සමාන",
    "කැමති නෑ",
    "வேறு",
    "மாற்று",
    "பிடிக்கவில்லை",
}

GREETING_PHRASES = {
    "hi",
    "hello",
    "hey",
    "goodmorning",
    "goodafternoon",
    "goodevening",
    "ayubowan",
    "kohomada",
    "ආයුබෝවන්",
    "හලෝ",
    "කොහොමද",
    "වணක්කම්",
    "வணக்கம்",
    "ஹலோ",
    "எப்படிஇருக்கிறீர்கள்",
}


MERGE_ORDER_PHRASES = (
    "add to my order",
    "add to that order",
    "add to the order",
    "add to my existing",
    "add to existing",
    "same order",
    "one order",
    "together",
    "add it to",
    "add them to",
    "ekathu karanna",
    "එකතු කරන්න",
    "එකම order",
)

SEPARATE_ORDER_PHRASES = (
    "separate order",
    "separately",
    "new order",
    "another order",
    "different order",
    "wenama",
    "වෙනම",
)


def wants_to_merge_orders(message):
    lowered = str(message or "").casefold()
    return any(phrase in lowered for phrase in MERGE_ORDER_PHRASES)


def wants_separate_order(message):
    lowered = str(message or "").casefold()
    return any(phrase in lowered for phrase in SEPARATE_ORDER_PHRASES)


PAYMENT_CHOICE_PHRASES = (
    ("bank-half", (
        "half bank", "half transfer", "half payment", "part payment",
        "partial", "advance", "deposit", "half deposit",
        "aduma", "baagayak", "බාගයක්", "අඩක්", "පාதி",
    )),
    ("bank-full", (
        "full bank", "full transfer", "full payment", "bank transfer",
        "transfer full", "pay full", "full amount", "online payment",
        "sampurna", "සම්පූර්ණ", "முழு",
    )),
    ("cod", (
        "cash on delivery", "cod", "cash", "on delivery", "pay on delivery",
        "courier ekata", "බඩුව ලැබෙන විට", "මුදලින්", "delivery ekata",
    )),
)


def confirms_chat_order(message, customer_draft):
    """Use the existing exact checkout confirmation, not a model verdict."""
    confirmation = message.strip().casefold().rstrip(" .!")
    if customer_draft.get("explicitConfirmationRequired"):
        return confirmation in {"confirm order", "submit order", "තහවුරු කරන්න", "உறுதிப்படுத்து"}
    return confirmation in CONFIRMATION_PHRASES or confirmation in {"yes, confirm now", "yes, confirm order"}


def chat_payment_method(customer_draft):
    """Map the chat's payment answer onto the order's payment method."""
    choice = customer_draft.get("paymentChoice")

    if choice == "bank-full":
        return "paid"

    if choice == "bank-half":
        return "deposit"

    if choice == "cod":
        return "cod"

    # No explicit answer - an older draft, or a route that skipped the
    # question. Fall back to whatever the conversation inferred.
    return customer_draft.get("paymentMethod", "cod")


def payment_choice_from_message(message, ai_intent=None):
    """Read the payment method from a reply, longest-meaning phrases first.

    "half bank transfer" contains "bank transfer", so the half phrases are
    checked before the full ones - otherwise every half payment would be
    recorded as a promise to send the whole amount.
    """
    lowered = str(message or "").casefold()

    for choice, phrases in PAYMENT_CHOICE_PHRASES:
        if any(phrase in lowered for phrase in phrases):
            return choice

    # The classifier already reads "I will send part only" as a deposit
    # question, so its answer stands in when the wording is unusual.
    intent = (ai_intent or {}).get("intent")

    if intent == "payment_question":
        return "bank-full"

    return None


def is_explicit_new_order_request(message):
    """Only an unmistakable request may reset a completed order chat."""
    clean_message = str(message).strip().casefold()
    return any(phrase in clean_message for phrase in NEW_ORDER_PHRASES)


def is_order_enquiry(message):
    """Recognise delivery, tracking and existing-order questions."""
    clean_message = str(message).casefold()
    words = set(word_characters(clean_message).split())
    return bool(words & ORDER_ENQUIRY_WORDS) or "order info" in clean_message \
        or "order details" in clean_message


def latest_order_for_session(database, session):
    """Find the linked order, or the latest order owned by this customer."""
    orders_reference = (
        database.collection("businesses")
        .document(session["businessId"])
        .collection("orders")
    )
    order_id = session.get("orderId")
    if order_id:
        snapshot = orders_reference.document(order_id).get()
        if snapshot.exists:
            return {"id": snapshot.id, **snapshot.to_dict()}

    customer_uid = session.get("customerUid")
    if not customer_uid:
        return None

    # Fall back to orders owned by this customer when no linked order is found.
    snapshots = orders_reference.where(filter=FieldFilter("customerUid", "==", customer_uid)).stream()
    orders = [{"id": item.id, **item.to_dict()} for item in snapshots]
    if not orders:
        return None
    return max(orders, key=lambda item: str(item.get("createdAt", "")))


def session_order_by_number(database, session, order_number):
    """An order this session already owns, looked up by its number.

    The session records every order it produced in `orderIds`, so ownership is
    already proven for those - naming one is not a guess and must not send the
    customer back through the phone check.
    """
    orders_reference = (
        database.collection("businesses")
        .document(session["businessId"])
        .collection("orders")
    )
    owned = list(session.get("orderIds") or [])
    if session.get("orderId"):
        owned.append(session["orderId"])

    for order_id in dict.fromkeys(owned):
        snapshot = orders_reference.document(order_id).get()
        if snapshot.exists and str(
            snapshot.to_dict().get("orderNumber", ""),
        ).casefold() == str(order_number).casefold():
            return {"id": snapshot.id, **snapshot.to_dict()}

    return None


ORDER_NUMBER_PATTERN = re.compile(r"\b((?:vd|vwb)[- ]?\d+)\b", re.IGNORECASE)

# A guessed order number plus repeated phone guesses is the only way in, so the
# attempts are capped per session.
MAX_ORDER_VERIFICATION_ATTEMPTS = 5

# How many products a reply may carry, how many a comparison may cover, and how
# many stay remembered as "these". Comparison used to reuse the reply cap, so
# "compare these" over six shown products silently dropped two of them.
MAX_RESPONSE_PRODUCTS = 12
MAX_COMPARE_PRODUCTS = 10
MAX_REMEMBERED_PRODUCTS = 12
MAX_SEEN_PRODUCTS = 100


def order_number_in_message(message):
    """Return an order or waybill number the customer typed, normalised."""
    match = ORDER_NUMBER_PATTERN.search(str(message))

    if not match:
        return ""

    return match.group(1).replace(" ", "-").upper()


def find_order_by_number(database, business_id, order_number, phone_number):
    """Look up one order for a customer who has no session link to it.

    A guest who ordered, closed the tab and came back has neither `orderId` on
    the session nor a `customerUid`, so `latest_order_for_session` finds
    nothing and they have to phone the seller - the exact outcome the storefront
    exists to avoid.

    The order number alone is guessable, so the phone on the order must match
    too. This mirrors the check `review_service` already makes.
    """
    try:
        normalized_phone = normalize_sri_lankan_phone(phone_number)
    except ValueError:
        return None

    snapshots = list(
        database.collection("businesses")
        .document(business_id)
        .collection("orders")
        .where(filter=FieldFilter("orderNumber", "==", order_number))
        .limit(1)
        .stream(),
    )

    if not snapshots:
        return None

    order = snapshots[0].to_dict()

    if (order.get("customerSnapshot") or {}).get("normalizedPhone") != normalized_phone:
        return None

    return {"id": snapshots[0].id, **order}


def order_information_message(order):
    status = str(order.get("fulfilmentStatus") or "needs-confirmation").replace(
        "-", " "
    )
    parts = [
        f"Your order {order.get('orderNumber', '')} is currently {status}.",
        f"Order total: LKR {order.get('totalAmountMinor', 0) / 100:,.2f}.",
    ]
    courier = order.get("courierSnapshot") or {}
    courier_name = courier.get("name")
    if courier_name:
        parts.append(f"Courier: {courier_name}.")
    if order.get("waybillNumber"):
        parts.append(f"Waybill number: {order['waybillNumber']}.")

    # Frozen onto the order at checkout, so it stays accurate even if the
    # seller later changes the courier's configured estimate.
    days = courier.get("averageDeliveryDays") or 0
    if days and order.get("fulfilmentStatus") not in {"delivered", "returned", "cancelled"}:
        parts.append(
            f"Expected delivery is about {days} working "
            f"{'day' if days == 1 else 'days'} from dispatch.",
        )
    parts.append("Ask me about this order, or say 'another order' to shop again.")
    return " ".join(parts)


def order_display_seller_currency(database, business_id):
    # Read only the denomination of the already authorized order's shop.
    try:
        seller = database.collection("businesses").document(business_id).get(field_paths=("currency",))
    except (GoogleAPICallError, RetryError):
        # A failed denomination read does not invalidate already-authorized
        # shipment or payment status. It only withholds the amounts.
        return None
    return (seller.to_dict() or {}).get("currency", "LKR") if seller.exists else None


def linked_order_status_reply(database, reference, session, original_message, question, *,
                              preferred=None, delivery_read=None):
    matches = list(ORDER_NUMBER_PATTERN.finditer(question))
    numbers = {match.group(1).replace(" ", "-").upper() for match in matches
               if not status_reference_excluded(question, match.start(), match.end())}
    ambiguous = bool(matches and len(numbers) != 1)
    order = None
    if len(numbers) == 1:
        order = session_order_by_number(database, session, next(iter(numbers)))
        if order is None:
            # Preserve the existing phone-ownership verification for unlinked references.
            return None
    elif not matches:
        snapshot = (database.collection("businesses").document(session["businessId"])
                    .collection("orders").document(session["orderId"]).get())
        order = snapshot.to_dict() if snapshot.exists else None
    locale = order_status_locale(question, stored=session.get("replyLocale") or session.get("language", "en"),
                                preferred=preferred or (delivery_read[0] if delivery_read else None))
    reply = recorded_order_status_text(
        order, locale, multiple=ambiguous, arrival_requested=bool(delivery_read and delivery_read[1] == "arrival"),
        seller_currency=lambda: order_display_seller_currency(database, session["businessId"]),
    )
    state = session["state"]
    metadata = {
        "action": "show-order-info", "language": coarse_language(locale), "state": state,
        "suggestions": chat_suggestions("show-order-info", state, bool(session.get("cart")), bool(session.get("orderId"))),
    }
    save_chat_message(reference, "customer", original_message, session=session, remember_for_ai=False)
    save_chat_message(reference, "assistant", reply, metadata, session=session, remember_for_ai=False)
    return {**metadata, "message": reply, "product": None, "products": [], "cart": session.get("cart", [])}


def linked_order_payment_reply(database, reference, session, message, *,
                               verification_locale=None, method_locale=None, total_read=None):
    # The session already passed the normal token/verified-owner check. Only
    # its recorded order IDs are read; a supplied reference cannot expand them.
    numbers = {match.group(1).replace(" ", "-").upper() for match in ORDER_NUMBER_PATTERN.finditer(message)}
    order = None
    if len(numbers) == 1:
        order = session_order_by_number(database, session, next(iter(numbers)))
    elif not numbers:
        snapshot = (database.collection("businesses").document(session["businessId"])
                    .collection("orders").document(session["orderId"]).get())
        if snapshot.exists:
            order = snapshot.to_dict()

    locale = total_read[0] if total_read else method_locale or verification_locale
    if locale:
        language, reply_language = coarse_language(locale), locale
    else:
        language = conversation_language(message, session.get("language", "en"), allow_ai=False)
        reply_language = shopping_reply_language(language, message)
    seller_currency = lambda: order_display_seller_currency(database, session["businessId"])
    if total_read:
        reply = recorded_order_total_text(order, reply_language, seller_currency=seller_currency,
                                          historical=total_read[1], currency_supported=total_read[2])
    elif method_locale:
        reply = order_payment_method_message(order, reply_language)
    else:
        reply = order_payment_message(order, reply_language, verification_only=bool(verification_locale),
                                      seller_currency=seller_currency)
    metadata = {"action": "show-order-info", "language": language, "state": session["state"]}
    # Keep these private turns visible in the authorized chat only, not in the
    # reusable provider context. Do not change cart, checkout, or order state.
    save_chat_message(reference, "customer", message, session=session, remember_for_ai=False)
    save_chat_message(reference, "assistant", reply, metadata, session=session, remember_for_ai=False)
    return {**metadata, "message": reply, "product": None, "products": [], "cart": session.get("cart", []),
            **({"readOnlyMenu": True} if method_locale or total_read else {})}


def message_tokens(value):
    return {
        token
        for token in word_characters(value).split()
        if len(token) > 2 and token not in PRODUCT_STOP_WORDS
    }


# Below this, a Latin-script message is an answer, not a sentence.
MINIMUM_WORDS_TO_SWITCH_LANGUAGE = 3

GREETING_LANGUAGES = {"en", "si", "ta"}

SINHALA_SCRIPT = re.compile(r"[඀-෿]")
TAMIL_SCRIPT = re.compile(r"[஀-௿]")

def conversation_language(message, current_language, detected_language=None, *, allow_ai=True):
    """Decide which language to answer one customer message in.

    Sinhala and Tamil script are certain, so they are matched directly and cost
    nothing. The AI is asked only about Latin text, which is the genuinely
    ambiguous case: romanised Sinhala and Tamil are indistinguishable from
    English by character range alone. Once a language is established it is kept,
    so a customer typing a phone number or an address does not get switched back
    to English mid-order.
    """
    language = current_language if current_language in {"en", "si", "ta"} else "en"
    explicit_request = requested_language(message)

    if explicit_request:
        return explicit_request

    if SINHALA_SCRIPT.search(str(message)):
        return "si"

    if TAMIL_SCRIPT.search(str(message)):
        return "ta"

    # A short Latin-script reply is nearly always an answer rather than a
    # sentence: a district, a name, a phone number, "yes". There is no language
    # in it to detect, and the model will guess - "Gampaha" was read as Sinhala
    # and switched an English conversation over. Too little signal to act on.
    if len(word_characters(message).split()) < MINIMUM_WORDS_TO_SWITCH_LANGUAGE:
        if allow_ai and re.search(r"[?？]|\b(?:please|kiyada|thiyenawada|tiyenawada|puluwanda|eppadi|irukka)\b", message, re.I):
            if detected_language in {"en", "si", "ta"}:
                return detected_language
        return language

    # The intent classifier already read this message and reported its
    # language, so reuse that instead of paying for a second call. This runs
    # in both directions: the old order returned the settled language before
    # ever reaching here, so a Sinhala conversation could never switch back to
    # English however plainly the customer wrote in it.
    if detected_language in {"en", "si", "ta"}:
        return detected_language

    if language != "en" or not allow_ai:
        return language

    return detect_chat_language(message) or language


# Read checkout details locally because these replies can contain personal data.
CHECKOUT_DETAIL_STATES = {
    "collecting-name",
    "collecting-phone",
    "collecting-secondary-phone",
    "collecting-address",
    "collecting-district",
    "collecting-nearest-city",
    "collecting-delivery-note",
}

# Draft cancellation applies only before the new order is placed.
DRAFT_IN_PROGRESS_STATES = {
    *CHECKOUT_DETAIL_STATES,
    "choosing-payment",
    "choosing-order-merge",
    "awaiting-variant",
    "awaiting-item-quantity",
    "awaiting-confirmation",
}
PRIVATE_REPLY_STATES = CHECKOUT_DETAIL_STATES | {
    "editing-name",
    "editing-phone",
    "editing-address",
    "editing-district",
    "editing-city",
    "verifying-order",
    "confirming-cancel",
}

INTENT_CLASSIFIED_STATES = {
    "browsing",
    "choosing-order-merge",
    "awaiting-variant",
    "awaiting-item-quantity",
    "awaiting-confirmation",
    "completed",
}


def storefront_intent(message, products, state, history=None, shown_products=None):
    """Classify a code-mixed message, or return an empty result on failure."""
    if state not in INTENT_CLASSIFIED_STATES:
        return {}

    category_names = sorted(
        {
            product.get("categoryName", "").strip()
            for product in products
            if product.get("categoryName", "").strip()
        },
    )
    result = generate_storefront_intent(
        message,
        [product.get("name", "") for product in products][:60],
        category_names,
        state,
        history,
        [product.get("name", "") for product in (shown_products or [])],
    )
    return result or {}


# Order-creation failures that mean "the shelf changed", not "the request was
# malformed". Only these are recoverable by re-checking stock and re-asking.
STOCK_CONFLICT_CODES = {
    "insufficient_stock",
    "inactive_variant",
    "variant_not_found",
}


def reconcile_cart_stock(cart, products):
    """Remove unfulfillable lines without setting their quantity to the stock count."""
    variants = {
        variant["id"]: (product, variant)
        for product in products
        for variant in product.get("variants", [])
    }
    updated = []
    sold_out_variant_ids = []
    reduced_lines = []

    for line in cart:
        match = variants.get(line["variantId"])

        if not match:
            sold_out_variant_ids.append(line["variantId"])
            continue

        product, variant = match
        available = variant.get("availableStock", 0)

        if available <= 0:
            sold_out_variant_ids.append(line["variantId"])
            continue

        if line["quantity"] > available:
            reduced_lines.append((product, variant))
        else:
            updated.append(line)

    return updated, sold_out_variant_ids, reduced_lines


def describe_missing_variant(database, business_id, variant_id, products):
    """Name a cart line whose variant has dropped out of the public catalogue.

    Sold-out variants are filtered out of the public payload, so the only way
    to tell the customer *which* item went is to read the variant directly.
    This runs only when a line has actually vanished, which is rare.
    """
    snapshot = (
        database.collection("businesses")
        .document(business_id)
        .collection("productVariants")
        .document(variant_id)
        .get()
    )

    if not snapshot.exists:
        return "An item in your order"

    variant = snapshot.to_dict()
    product = next(
        (item for item in products if item["id"] == variant.get("productId")),
        None,
    )
    name = product["name"] if product else "An item in your order"
    size = variant.get("size", "")
    return f"{name} ({size})" if size else name


CHAT_LINE_QUANTITY_LIMIT = 99
QUANTITY_TOKEN = re.compile(r"(?<![0-9A-Za-z.,+-])[+-]?(?:\d+(?:[.,]\d+)*|\.\d+)(?![0-9A-Za-z]|[.,]\d)")


def stated_quantity(message):
    """Return whether a number was typed, and its supported whole count if valid."""
    match = QUANTITY_TOKEN.search(str(message))
    if not match:
        return False, None
    token = match[0]
    if not token.isdecimal() or len(token) > 2:
        return True, None
    return True, int(token)


def quantity_from_message(message, ai_quantity=0):
    """Read a quantity sent as its own reply: "2", "two", "dekak".

    The number must stand alone. A bare `\\d+` matched the "2" inside "GM2 pro"
    and read a product name as a quantity. Suffixed Sinhala forms like "3k" and
    "2ak" deliberately fall through to the classifier, which reads them as
    numbers rather than guessing from the digits.
    """
    typed, quantity = stated_quantity(message)
    if typed:
        return quantity or 0
    return ai_quantity if type(ai_quantity) is int and 0 <= ai_quantity <= CHAT_LINE_QUANTITY_LIMIT else 0


def find_variant(products, variant_id):
    """Locate a cart line's product and variant in the loaded catalogue."""
    for product in products:
        for variant in product.get("variants", []):
            if variant.get("id") == variant_id:
                return product, variant

    return None, None


def choose_variant(product, size_query):
    """Pick the variant the customer meant, or None when it is ambiguous."""
    variants = product.get("variants", [])

    if not variants:
        return None

    if len(variants) == 1:
        return variants[0]

    wanted = normalized_phrase(size_query)

    if not wanted:
        return None

    for variant in variants:
        if normalized_phrase(variant.get("size", "")) == wanted:
            return variant

    return None


def variant_labels(product):
    """The choices a customer picks between, in the order the seller set them."""
    return [
        option.get("size")
        for option in product.get("variants", [])
        if option.get("size")
    ]


def match_variant_in_message(product, message):
    """Find the variant a bare reply names: "orange", "the black one", "42mm".

    `choose_variant` reads the model's `sizeQuery`, which is empty for a
    one-word reply the classifier saw no order intent in. That left the
    customer answering the question correctly and being asked it again.
    """
    variants = product.get("variants", []) if product else []

    if not variants:
        return None

    whole = normalized_phrase(message)
    words = message_word_alias_set(message) | message_phrase_aliases(message)

    for variant in variants:
        label = normalized_phrase(variant.get("size", ""))

        if not label:
            continue

        # Whole-word only. A substring match would let "large" claim a
        # variant named "XL" inside some other word.
        if label == whole or label in words:
            return variant

    return None


def set_variant_quantity(cart, variant_id, quantity, available_stock, mode="total"):
    """Put a line in the chat cart at the quantity the customer actually meant.

    `mode="total"` sets the line to `quantity`; `mode="add"` adds to whatever is
    already there. Total is the default because a stated quantity - "mata 3k
    ona", "I want 3" - is a total, and treating it as an addition silently puts
    more in the order than the customer asked for.

    A quantity of 0 in total mode removes the line, so "remove it" works.

    A rejected quantity returns the original cart and no quantity. The order
    transaction checks stock again before committing.
    """
    if type(quantity) is not int or not 0 <= quantity <= CHAT_LINE_QUANTITY_LIMIT:
        return cart, None

    updated = [dict(line) for line in cart]
    existing = next(
        (line for line in updated if line["variantId"] == variant_id),
        None,
    )
    current_quantity = existing["quantity"] if existing else 0

    if mode == "add":
        if quantity == 0:
            return cart, None
        requested = current_quantity + quantity
    else:
        requested = quantity if quantity > 0 else (0 if existing else 1)

    if requested <= 0:
        return [line for line in updated if line["variantId"] != variant_id], 0

    if requested > min(available_stock, CHAT_LINE_QUANTITY_LIMIT):
        return cart, None

    if existing:
        existing["quantity"] = requested
    else:
        updated.append({"variantId": variant_id, "quantity": requested})

    return updated, requested


# Below this many products, asking the customer to narrow down is friction:
# they can just look. Above it, a full dump buries the conversation on a phone.
BROWSABLE_CATALOGUE_SIZE = 6


def catalogue_categories(products):
    """Category names that actually have products, in a stable order."""
    seen = []
    for product in products:
        name = product.get("categoryName", "").strip()
        if name and name not in seen:
            seen.append(name)
    return seen


CANCEL_ORDER_PHRASES = (
    "cancel my order",
    "cancel the order",
    "cancel order",
    "cancel this order",
    "i want to cancel",
    "dont want it anymore",
    "don't want it anymore",
    "order eka cancel",
    "cancel karanna",
    "epa cancel",
    "අවලංගු",
    "අවලංගු කරන්න",
    "ଇரத்து",
    "ரத்து செய்",
)

def is_cancel_order_request(message):
    text = str(message).casefold()
    return any(phrase in text for phrase in CANCEL_ORDER_PHRASES)


def requested_customer_detail(message):
    """Return the one contact/delivery field the customer wants to change."""
    tokens = set(word_characters(message).split())
    if "name" in tokens:
        return "name"
    if tokens & {"phone", "mobile", "number"}:
        return "phone"
    if tokens & {"address", "street"}:
        return "address"
    if "district" in tokens:
        return "district"
    if tokens & {"city", "town"}:
        return "city"
    return None


DEPOSIT_REQUEST_PHRASES = (
    "bank transfer",
    "bank deposit",
    "deposit",
    "advance payment",
    "pay online",
    "pay in advance",
    "prepay",
    "account number",
    "bank details",
    "bank account",
    "කරුව",
    "බැංකු",
    "ගිණුම",
    "வங்கி",
    "முன்பணம்",
    "கணக்கு",
)


def is_deposit_request(message):
    """Recognise a customer asking to pay by transfer rather than on delivery."""
    return any(phrase in str(message).casefold() for phrase in DEPOSIT_REQUEST_PHRASES)


def catalog_business_name(database, business_id):
    """The shop's own name, for a message written outside a catalogue load."""
    snapshot = database.collection("businesses").document(business_id).get()

    if not snapshot.exists:
        return "the seller"

    return (snapshot.to_dict() or {}).get("name") or "the seller"


FULL_DEPOSIT_PHRASES = (
    "full", "whole", "entire", "all of it", "complete payment", "full amount",
    "sampurna", "සම්පූර්ණ", "මුළු", "முழு", "முற்றிலும்",
)

PART_DEPOSIT_PHRASES = (
    "half", "part", "partial", "advance", "deposit only",
    # Not a bare "delivery fee" - that is the wording of a price question and
    # would be misread as a payment amount during the transfer flow.
    "delivery fee only", "only the delivery", "delivery only", "just the delivery",
    "baagayak", "බාගයක්", "කොටසක්", "பாதி", "ஒரு பகுதி",
)


def deposit_choice(message):
    """Read whether the customer is transferring everything or only a part.

    Returned as a label rather than an amount: the customer says "half" or
    "just the delivery", and turning that into money is the seller's call once
    the transfer actually lands.
    """
    text = str(message).casefold()

    # Checked first - "not the full amount" is a part payment.
    if any(phrase in text for phrase in PART_DEPOSIT_PHRASES):
        return "part"

    if any(phrase in text for phrase in FULL_DEPOSIT_PHRASES):
        return "full"

    return ""


def chat_suggestions(action, state, has_items, has_order, shown_count=0):
    """Pick the next things worth offering, given where the conversation is.

    Ids only. The storefront turns them into localised labels from its own
    table and sends a fixed English command back, so these cost no AI call and
    still work when the provider is down.

    `shown_count` is how many products this reply is putting on screen, so a
    list of several can offer to compare them.
    """
    if action == "checkout-delivery-unavailable":
        return []

    if state == "awaiting-item-quantity":
        return ["qty-1", "qty-2", "qty-3", "skip"]

    if state == "choosing-payment":
        return ["pay-cod", "pay-bank-full", "pay-bank-half"]

    if state == "choosing-order-merge":
        return ["merge-order", "separate-order"]

    if state == "awaiting-confirmation":
        return ["confirm-order", "change-order"]

    if state == "quoting-district":
        return []

    # Mid-checkout the answer is a name or a phone number; a chip would only
    # get in the way of typing it.
    if state in DRAFT_IN_PROGRESS_STATES:
        return ["skip"] if action in {
            "collect-secondary-phone",
            "collect-delivery-note",
        } else []

    if state == "completed" or has_order and action == "show-order-info":
        return ["order-status", "another-order", "cancel-order"]

    if action == "show-bank-details":
        return ["pay-full", "pay-part"]

    if action in {"show-product", "product-answer"}:
        return ["order-this", "similar-products", "reviews", "delivery-fee"]

    # Several products on screen. Comparing them is the next thing a customer
    # wants and the hardest thing to ask for by typing, so it leads.
    if shown_count > 1:
        return ["compare-these", "show-products", "delivery-fee"]

    if has_items:
        return ["checkout", "show-products", "delivery-fee"]

    return ["show-products", "delivery-fee", "reviews"]


LOCATION_QUESTION_PHRASES = (
    "where are you", "where is your shop", "where is the shop", "your address",
    "shop address", "physical shop", "physical store", "have a shop",
    "have a store", "can i come", "can i visit", "come to the shop",
    "walk in", "showroom", "located", "location",
    "kohedha", "koheda", "thiyenne kohe",
    "කොහේද", "කොහෙද", "සාප්පුව", "ලිපිනය",
    "எங்கே", "கடை", "முகவரி",
)


PICKUP_QUESTION_PHRASES = (
    "pickup", "pick up", "self collection", "collect in person", "collect this in person",
    "collect it in person", "can i collect", "collect from the shop", "gihin ganna",
    "awilla ganna", "collect karanna", "pickup karanna",
    "ගිහින් ගන්න", "ඇවිත් ගන්න", "කඩේට එන්න",
    "நேரில் வந்து", "நேரில வந்து", "எடுத்துக்கலாமா", "எடுக்கலாமா",
)
_PICKUP_POLICY_HEADING = re.compile(r"^\s*(?:[-*]\s*)?(?:store\s+)?(?:pick[ -]?up|self.collection|collection)\s*:\s*(.+)$", re.I)


def _has_phrase(message, phrases):
    padded = f" {' '.join(word_characters(message).split())} "
    return any(f" {' '.join(word_characters(phrase).split())} " in padded for phrase in phrases)


def is_location_question(message):
    """Recognize shop visits with Unicode word boundaries, not substrings."""
    return _has_phrase(message, LOCATION_QUESTION_PHRASES + PICKUP_QUESTION_PHRASES)


def published_pickup_note(policy_answers, policy_notes):
    """Read pickup-specific seller text without guessing from opening times."""
    opening_hours = policy_answers.get("openingHours") or ""
    if _has_phrase(opening_hours, PICKUP_QUESTION_PHRASES):
        return opening_hours.strip()
    for line in str(policy_notes or "").splitlines():
        match = _PICKUP_POLICY_HEADING.fullmatch(line)
        if match and match[1].strip():
            return match[1].strip()
    return ""


_LOCATION_REPLIES = {
    "en": {
        "unknown": "I don't have a confirmed shop address or pickup details for {name}. Please check with the seller before travelling.",
        "online": "{name} is an online store, so there is no shop to visit.",
        "address": "{name} lists this address: {address}.",
        "hours": "Listed hours: {hours}.",
        "map": "Map: {url}",
        "pickup": "{note}",
        "confirm": "Please confirm pickup with the seller before travelling.",
    },
    "si": {
        "unknown": "{name} එකේ ලිපිනය හෝ ඇවිත් ගන්න පුළුවන්ද කියලා තහවුරු කරලා නැහැ. යන්න කලින් විකුණුම්කරුගෙන් අහන්න.",
        "online": "{name} online වෙළඳසැලක්. යන්න පුළුවන් සාප්පුවක් නැහැ.",
        "address": "{name} දීලා තියෙන ලිපිනය: {address}.",
        "hours": "සඳහන් වෙලාව: {hours}.",
        "map": "සිතියම: {url}",
        "pickup": "Pickup ගැන විකුණුම්කරු සඳහන් කරලා තියෙන්නේ: {note}",
        "confirm": "යන්න කලින් pickup ගැන විකුණුම්කරුගෙන් තහවුරු කරගන්න.",
    },
    "si-Latn": {
        "unknown": "{name} eke shop address eka hari pickup karanna puluwanda kiyala hari confirm karala naha. Yanna kalin seller gen ahanna.",
        "online": "{name} online store ekak. Yanna puluwan shop ekak naha.",
        "address": "{name} deela thiyena address eka: {address}.",
        "hours": "Deela thiyena welaawa: {hours}.",
        "map": "Map eka: {url}",
        "pickup": "Pickup gana seller kiyala thiyenne: {note}",
        "confirm": "Yanna kalin pickup eka seller gen confirm karaganna.",
    },
    "ta": {
        "unknown": "{name} கடையின் முகவரியோ நேரில் பொருளைப் பெற்றுக்கொள்ள முடியுமா என்பதோ உறுதிப்படுத்தப்படவில்லை. போகும் முன் விற்பனையாளரிடம் கேளுங்கள்.",
        "online": "{name} ஓர் ஆன்லைன் கடை. நேரில் செல்லக் கடை இல்லை.",
        "address": "{name} கொடுத்துள்ள முகவரி: {address}.",
        "hours": "குறிப்பிட்ட நேரம்: {hours}.",
        "map": "வரைபடம்: {url}",
        "pickup": "நேரில் பொருளைப் பெறுவது பற்றி விற்பனையாளர் குறிப்பிட்டது: {note}",
        "confirm": "போகும் முன் நேரில் பொருளைப் பெற முடியுமா என்று விற்பனையாளரிடம் உறுதிப்படுத்துங்கள்.",
    },
}


def store_location_message(location, business_name, *, language="en", pickup=False, pickup_note=""):
    """Keep unknown, online-only policy, and published pickup facts distinct."""
    location = location if isinstance(location, dict) else {}
    text = _LOCATION_REPLIES.get(language, _LOCATION_REPLIES["en"])
    if location.get("isOnlineOnly") is True:
        return text["online"].format(name=business_name)
    if pickup and pickup_note:
        # Keep the seller's timing, confirmation and other conditions verbatim.
        return text["pickup"].format(note=pickup_note)

    street = str(location.get("addressLine") or "").strip()
    if not street:
        return text["unknown"].format(name=business_name)
    parts = [street, *(str(location.get(key) or "").strip() for key in ("city", "district"))]
    lines = [text["address"].format(name=business_name, address=", ".join(filter(None, parts)))]
    if location.get("openingHours"):
        lines.append(text["hours"].format(hours=location["openingHours"]))
    if location.get("mapUrl"):
        lines.append(text["map"].format(url=location["mapUrl"]))
    if pickup:
        lines.append(text["confirm"])
    return " ".join(lines)

SUPERLATIVE_PHRASES = (
    "best", "which one", "recommend", "suggest", "top", "good one",
    "cheapest", "most popular", "worth", "which should i choose",
    # Common Latin-script Sinhala spellings used for recommendations.
    "hodama", "hoodama", "hondama", "better than", "wada honda", "wada hoda", "vasima", "wasima", "waasima", "හොඳම", "වරේම", "சிறந்த", "எது",
)


COMPARISON_PHRASES = (
    "compare",
    "comparison",
    "difference between",
    "differences",
    "what is the difference",
    "side by side",
    " vs ",
    " vs.",
    "versus",
    "sasandanna",
    "sasadanna",
    "සසඳන්න",
    "වෙනස මොකක්ද",
    "වෙනස්කම්",
    "ஒப்பிடு",
    "வித்தியாசம்",
)


def wants_a_comparison(message):
    """True when the customer asked to see the differences, not for a verdict.

    "Which is best" and "compare these" read alike but want opposite answers:
    one picks a winner, the other lays the specifications out and lets the
    customer decide. Answering a comparison with a verdict hides the very
    differences that were asked for.
    """
    return any(phrase in str(message).casefold() for phrase in COMPARISON_PHRASES)


def wants_a_recommendation(message, *, allow_identity_words=True):
    """"Which is the best one?" wants an answer, not the whole shelf."""
    text = str(message).casefold()
    return any(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) for phrase in SUPERLATIVE_PHRASES
               if allow_identity_words or phrase not in {"which one", "எது"})


MORE_PRODUCTS_PHRASES = (
    "show more",
    "more products",
    "more items",
    "any more",
    "anything else",
    "other products",
    "others",
    "next",
    "thawa",
    "thava",
    "තව",
    "වෙන",
    "wena",
)


def wants_more_products(message):
    """"Show me more" asks for the ones that were left out, not a repeat."""
    lowered = str(message).casefold()
    return any(phrase in lowered for phrase in MORE_PRODUCTS_PHRASES)


def products_named_in(answer, products):
    """The catalogue items an answer actually mentions, in catalogue order.

    A recommendation names specific products; showing the first few items of
    the whole catalogue underneath it contradicts the words directly - the text
    said "WIWU P-08B and ASPOR A337" while the cards showed a Xiaomi power
    bank, some earbuds and a smart watch.

    The whole name had to appear verbatim, which almost never survives the
    model writing naturally: the answer said "Anker Soundcore R60i NC" while
    the catalogue read "Anker Soundcore R60i NC Earbuds". Nothing matched, so
    the reply fell back to the previously shown items and recommended one
    product while picturing two others.
    """
    text = " ".join(word_characters(str(answer or "")).split())

    if not text:
        return []

    answer_words = set(text.split())

    matched = [
        product
        for product in products
        if name_appears_in(product.get("name", ""), text, answer_words)
    ]

    return matched


def cards_for_answer(answer, products):
    """Resolve each numbered choice separately so card positions match follow-ups."""
    rows = re.findall(r"^[ \t]*(?:\*\*)?\d+[.)](?:\*\*)?[ \t]+([^\n]+)", answer, re.M)
    if not rows:
        return exact_product_mentions(answer, products) or products_named_in(answer, products)

    cards = {}
    for row in rows:
        matches = exact_product_mentions(row, products) or products_named_in(row, products)
        if len(matches) != 1 or matches[0]["id"] in cards:
            # Skipping a missing or ambiguous row would shift every later choice.
            return []
        cards[matches[0]["id"]] = matches[0]
    return list(cards.values())


def products_the_customer_named(message, products):
    """Products a customer's own message points at, read generously.

    Deliberately looser than `products_named_in`, because the two do different
    jobs. That one decides which cards sit under an answer the model wrote, so
    a wrong match shows the customer a product the text never mentioned. This
    one reads what a person typed, where "compare t800 ultra and zeblace" names
    two products and only one survives a strict reading.
    """
    text = " ".join(word_characters(str(message or "")).split())
    matched = exact_product_mentions(message, products) or products_named_in(message, products)
    identified = {product.get("id") for product in matched}

    return matched + [
        product
        for product in unique_products_for(set(text.split()), products)
        if product.get("id") not in identified
    ]


def unique_products_for(message_words, products):
    """Products identified by a word that belongs to no other product.

    Used alongside the full-name match, never instead of it: "zeblace" is one
    word of five in "Zeblace Gts 3 Smart Watch", so it fails every full-name
    rule while being the only thing anyone would actually type.

    Self-tuning against the seller's own catalogue: "smart" and "watch" sit in
    several names so they identify nothing, while "zeblace" and "aspor" sit in
    one. No word list to maintain - the catalogue decides.
    """
    # Words that name a category identify a kind of product, not a particular
    # one. In a shop with a single earbud, "earbuds" is unique to it - so "we
    # have several earbuds" would have pulled up its card as though the
    # sentence had named it.
    category_words = set()

    for product in products:
        category_words |= message_word_alias_set(product.get("categoryName", ""))

    owners = {}

    for product in products:
        for word in message_word_alias_set(product.get("name", "")):
            if len(word) > 2 and word not in category_words:
                owners.setdefault(word, set()).add(product.get("id"))

    named = {
        next(iter(owners[word]))
        for word in message_words
        if len(owners.get(word, ())) == 1
    }

    return [product for product in products if product.get("id") in named]


# Words that carry no identity in a product name, so their absence from an
# answer says nothing about whether that product was meant.
NAME_FILLER_WORDS = {"the", "a", "an", "and", "with", "for", "of", "in", "new"}


def squashed(value):
    """Letters and digits only, lowercased - punctuation and spacing removed.

    Long enough to be safe: an eight-character run of a product's own name is
    not going to appear inside an unrelated answer by chance.
    """
    return "".join(
        character
        for character in str(value or "").casefold()
        if character.isalnum()
    )


def name_appears_in(name, text, answer_words):
    """True when an answer names this product, allowing for natural phrasing.

    Every part bearing a digit - "R60i", "EZ10", "A337", "20000mah" - must be
    present: those are what separate one model from the next, and matching
    without them would put a sibling product's card under the answer. The rest
    only needs a majority, which absorbs a dropped trailing word like
    "Earbuds" or a "The" the seller typed and the model did not.
    """
    # Punctuation-blind first. A model writes "P-08B" with a non-breaking
    # hyphen and "10000mAh" as "10,000 mAh", so no token of the catalogue name
    # survives intact - the whole name is there, spelled the way a person
    # would. Squashing both sides to letters and digits sees it.
    squashed_name = squashed(name)

    if len(squashed_name) > 7 and squashed_name in squashed(text):
        return True

    words = [
        word
        for word in word_characters(str(name)).casefold().split()
        if word not in NAME_FILLER_WORDS
    ]

    if not words:
        return False

    # The exact name still counts, however it is worded around. Padded so the
    # comparison lands on whole words: as a bare substring test, a product
    # called "Pro" matched inside "professional".
    if f" {' '.join(words)} " in f" {text} ":
        return True

    # A model code mixes letters and digits - "R60i", "EZ10", "A337",
    # "10000mah". A bare number does not: the "6" in "Redmi buds 6 play"
    # identifies nothing on its own and appears in half the answers written.
    model_words = [
        word
        for word in words
        if any(letter.isdigit() for letter in word)
        and any(letter.isalpha() for letter in word)
    ]
    matched = [word for word in words if word in answer_words]

    if model_words:
        # The code pins the model; one more word confirms it is this seller's
        # product and not a number quoted from somewhere else in the sentence.
        return all(word in answer_words for word in model_words) and len(
            matched,
        ) > len(model_words)

    # No code to rely on, so the name itself has to be mostly present. Two
    # thirds absorbs a dropped trailing word without letting "buds" alone
    # claim every earbud in the catalogue.
    return len(matched) * 3 >= len(words) * 2


def message_word_alias_set(message):
    """Words the customer typed, with singular and plural forms of each.

    Matching a name against these keeps it a whole-word match. Substring
    matching once made "show" resolve to the "Shoes" category.
    """
    words = message_tokens(message)
    aliases = set(words)

    for word in words:
        if word.endswith("s"):
            aliases.add(word[:-1])
        if word.endswith("es"):
            aliases.add(word[:-2])

    return aliases


def message_phrase_aliases(message, sizes=(2, 3)):
    """Joined runs of consecutive words, so "power bank" matches "Powerbanks"."""
    words = word_characters(message).split()
    joined = {
        "".join(words[start:start + size])
        for size in sizes
        for start in range(len(words) - size + 1)
    }

    # Singular forms too: "smart watches" joins to "smartwatches", which must
    # still match a category stored as "Smart watch".
    aliases = set(joined)
    for phrase in joined:
        if phrase.endswith("es"):
            aliases.add(phrase[:-2])
        if phrase.endswith("s"):
            aliases.add(phrase[:-1])

    return aliases


# Words that lead a product name often enough to look like a brand, but that a
# customer types when asking to see the shop rather than naming a maker. A
# catalogue of "Product 1", "Product 2" would otherwise answer "show products"
# with "here is what we have from Product".
NEVER_A_BRAND = {"product", "products", "item", "items", "new", "the"}


def find_brand_request(message, products):
    """Return the brand named in a message, if this seller carries it.

    Customers shop by brand as readily as by category - "show me Lenovo
    products", "any Baseus earbuds". Without this the message matched no
    product name and no category, so it fell through to the category picker
    and the brand was ignored entirely.
    """
    words = message_word_alias_set(message)
    phrases = message_phrase_aliases(message)
    brands = {
        product.get("brand", "").strip()
        for product in products
        if product.get("brand", "").strip()
    } | implied_brands(products)

    for brand in sorted(brands, key=len, reverse=True):
        aliases = {normalized_phrase(brand)}
        if aliases & (words | phrases):
            return brand

    return None


def implied_brands(products):
    """Brands sellers never typed into the brand field, read off the names.

    The field is optional and most sellers skip it, so "Lenovo" existed only
    inside "Lenovo GM 2 pro". Brand requests then matched nothing and the
    customer got the whole catalogue instead of that brand.

    A leading word counts only when two or more products share it. One product
    already resolves by its own name, so nothing is lost by requiring two.

    Products sharing the second word too are a descriptive phrase, not a
    brand: "Fast Charge Power Bank" and "Fast Charge Cable" would otherwise
    make "Fast" a brand, and "is delivery fast?" would answer with a product
    list. Real brands are followed by different model names.
    """
    leading_words = {}

    for product in products:
        words = str(product.get("name", "")).split()

        if not words:
            continue

        entry = leading_words.setdefault(words[0].strip(), {"ids": set(), "seconds": set()})
        entry["ids"].add(product.get("id"))
        entry["seconds"].add(words[1].casefold() if len(words) > 1 else "")

    return {
        word
        for word, entry in leading_words.items()
        if word
        and word.casefold() not in NEVER_A_BRAND
        and len(entry["ids"]) > 1
        and len(entry["seconds"]) > 1
    }


def brand_products(products, brand, excluded_product_id=None):
    """Every product of a brand, whether the seller recorded it or not.

    Matching the brand field alone returned nothing for the brands read off
    product names, so the request was recognised and then answered with an
    empty list.
    """
    wanted = str(brand).strip().casefold()

    return [
        product
        for product in products
        if (
            product.get("brand", "").strip().casefold() == wanted
            or str(product.get("name", "")).strip().casefold().startswith(
                f"{wanted} ",
            )
        )
        and product.get("id") != excluded_product_id
    ]


def message_is_only_a_product_name(message, product):
    """True when the customer typed a product name and nothing else.

    "lenovo gm2 pro" is a request to see that product, not an instruction to
    order it. The classifier reads a bare product name as start_order, which
    sent the customer straight to "how many would you like?" before they had
    seen the price, the specs or a photo.
    """
    if not product:
        return False

    if product.get("shortCode") and normalized_phrase(message) == normalized_phrase(product["shortCode"]):
        return True

    words = message_tokens(message)

    if not words:
        return False

    name = product.get("name", "")
    if "?" in message and set(word_characters(message).split()) - set(word_characters(name).split()):
        return False
    return words <= message_tokens(name)


def seller_contact_message(business):
    """Compatibility entry point for published contact guidance, not a handoff.

    The legacy "phone" key is ambiguous on raw business records. Only explicit
    public fields can be shown, and a phone does not establish WhatsApp access.
    """
    fields = business if isinstance(business, dict) and business.get("status", "active") == "active" else {}
    return seller_contact_information_reply("en", "any", fields)


PRICE_CONSTRAINT_PATTERN = re.compile(
    r"(?:below|under|less than|cheaper than|up to|within|max|maximum|"
    r"above|over|more than|between|"
    r"හා|අතර|අඩු|කුඩා|ගත|"
    r"rs\.?|lkr|රු\.?)\s*[\d,]{3,}|[\d,]{3,}\s*(?:rs\.?|lkr|රු\.?|කින්)",
    re.IGNORECASE,
)

# Read a budget from an explicit upper limit or the answer to the budget prompt.
PRICE_AMOUNT = r"(?:lkr|rs\.?|රු\.?)?\s*(\d{1,7}(?:\.\d{1,5})?k|(?:\d{1,3}(?:,\d{3}){1,2}|\d{1,8})(?:\.\d{1,2})?)"
SHOPPING_BUDGET = re.compile(
    r"\b(?:under|below|less than|up to|within|max(?:imum)?|budget(?: is)?|අඩුවෙන්|வரை)\s*" + PRICE_AMOUNT
    + r"(?![\w,]|\.\d|\s*(?:mah|watts?|hours?|hrs?)\b)", re.I,
)
PRICE_SUFFIX = re.compile(
    r"(?<![\w.,+-])" + PRICE_AMOUNT + r"\s*(?:or less|wenakan|venakan|ta adu(?:wen)?|ට අඩු(?:වෙන්)?|க்கு கீழ்|வரை)(?!\w)", re.I,
)


def budget_minor_amount(match):
    token = match[1].lower().replace(",", "")
    if token.endswith("k"):
        return int(Decimal(token[:-1]) * 100_000)
    return int(Decimal(token) * 100)


def budget_amount(match):
    # Preserve old whole-rupee preferences; represent fractional amounts exactly.
    major, minor = divmod(budget_minor_amount(match), 100)
    return f"{major}.{minor:02d}" if minor else major


def budget_ceiling(match):
    ceiling = budget_minor_amount(match)
    if re.search(r"under|below|less than|ta adu|ට අඩු|க்கு கீழ்|අඩුවෙන්", match[0], re.I):
        ceiling -= 1
    return ceiling


def within_budget(items, match):
    return priced_stock(items, budget_ceiling(match))


def priced_stock(items, ceiling):
    """Use the buyable variant's current price, not the catalogue's base price."""
    def eligible(item):
        price = item.get("sellingPriceMinor")
        return (type(price) is int and price > 0 and item.get("availableStock", 0) > 0
                and (ceiling is None or price <= ceiling))

    result = []
    for item in items:
        variants = item.get("variants", [])
        if variants:
            available = [variant for variant in variants if eligible(variant)]
            if available:
                # Project the offer for this response only. Leave the original
                # catalogue and checkout's independent variant quote unchanged.
                result.append({**item, "sellingPriceMinor": min(v["sellingPriceMinor"] for v in available),
                               "variants": available})
        elif eligible(item):
            result.append(item)
    return result


def local_budget_offers(candidates, budget, limit):
    offers = priced_stock(candidates, budget.ceiling_minor)
    if not budget.shown_only:
        offers.sort(key=lambda item: item["sellingPriceMinor"])
    return offers[:limit]


CAPACITY_TERM = re.compile(r"[1-9]\d{1,7}mah")
WHATSAPP_AMOUNT = re.compile(PRICE_AMOUNT, re.I)
WHATSAPP_PREFERENCES = {"black", "white", "blue", "red", "pink", "green", "anc", "waterproof", "fast charging"} | set(FEATURE_PATTERNS)
WHATSAPP_COUNTS = {"one": 1, "two": 2, "three": 3, "ekak": 1, "dekak": 2, "thunak": 3,
                   "ஒன்று": 1, "இரண்டு": 2, "மூன்று": 3, "එකක්": 1, "දෙකක්": 2, "තුනක්": 3}
WHATSAPP_CART_CHANGE = re.compile(
    r"(?:make|change|set) (.{1,180}?) (?:to )?([0-9]{1,2}|" + "|".join(WHATSAPP_COUNTS) + r")(?: please)?",
)
WHATSAPP_CART_REMOVE = re.compile(r"(?:remove (.{1,180}?)|cancel (this item|that item))(?: please)?")
WHATSAPP_CART_EDIT_STATES = CHECKOUT_DETAIL_STATES | {"choosing-payment"}


def has_price_constraint(message):
    """Spot "below Rs 2000", "under 5000", "anything up to 3000".

    A price filter is not a browse request, even though it usually starts with
    "show me". Left to the catalogue branch it produced the category picker
    instead of the products that actually fit the budget.
    """
    return bool(PRICE_CONSTRAINT_PATTERN.search(str(message)))


REFERS_TO_SHOWN_PHRASES = (
    "these", "those", "both", "among them", "of them", "any of these", "of these", "of those",
    "among these", "among those",
    "from the above", "above products", "products above", "above items", "items above",
    "mevatin", "mewatin", "mewalin", "mevalin", "මේවලින්", "mevagen", "mewagen", "mavagen", "mevagenuth", "mewagenuth", "mvagenuth",
    "me wagen", "me vagen", "මේවාගෙන්", "මේවගෙන්", "meken", "මේවා", "මේකෙන්", "දෙකම", "இவை", "இரண்டும்",
    "uda", "උඩ",
    # Sinhala points at a list by counting it: "me hatharen" is "out of these
    # four", "me deken" is "out of these two". Without these the question was
    # scoped by whatever category happened to be remembered instead of by what
    # the customer was actually looking at.
    "me hatharen", "mehatharen", "hatharen", "me deken", "medeken", "deken",
    "me tunen", "tunen", "me paheN", "pahen", "meyin", "meva", "mewa",
    "mekenma", "me okkoma", "okkoma",
    "මේ හතරෙන්", "හතරෙන්", "මේ දෙකෙන්", "දෙකෙන්", "තුනෙන්", "මේයින්",
    "ඔක්කොම", "මේ ඔක්කොම",
    "இவற்றில்", "ivatril", "ivarril", "இதில்",
)


SHOWN_REFERENCE = re.compile(
    r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(REFERS_TO_SHOWN_PHRASES, key=len, reverse=True))) + r")(?!\w)",
    re.I,
)
SHOWN_ORDINALS = {
    "first": 0, "second": 1, "third": 2, "fourth": 3,
    "palaweni": 0, "deweni": 1, "dewani": 1, "thunweni": 2,
    "පළවෙනි": 0, "දෙවෙනි": 1, "දෙවන": 1, "තුන්වෙනි": 2, "හතරවෙනි": 3,
    "முதலாவது": 0, "இரண்டாவது": 1, "மூன்றாவது": 2, "நான்காவது": 3,
}
SHOWN_ORDINAL = re.compile(
    r"^(?:(?:show me|is|does|has|and|what about|how about)\s+)?(?:the\s+)?("
    + "|".join(SHOWN_ORDINALS) + r")(?=\s|[?.,!]|$)(?:\s+(?:one|item|product|eka|එක|பொருள்)(?=\s|[?.,!]|$))?",
    re.I,
)
CHEAPEST_SHOWN = re.compile(
    r"(?:(?:which|what)\s+(?:(?:one|is)\s+){0,2})?(?:the\s+)?"
    r"(?:cheapest|cheaper)(?:\s+one)?|aduma(?:\s+eka)?|අඩුම එක", re.I,
)
TOO_EXPENSIVE = re.compile(r"\b(?:too expensive|too pricey|out of my budget|ganan wadi|gana wadi)\b|ගණන් වැඩි", re.I)
DISLIKES_ITEM = re.compile(r"\b(?:don['’]t like|do not like|not for me|kamathi na|kemathi na)\b|කැමති නැහැ", re.I)


def refers_to_shown_products(message):
    return bool(SHOWN_REFERENCE.search(message))


def products_by_ids(products, ids):
    # The stored order is the order the shopper saw, even if inventory has been reordered.
    by_id = {product["id"]: product for product in products}
    return [by_id[key] for key in (ids or []) if key in by_id]


# Words that carry no feature meaning, so what remains after removing them and
# the category name is what the customer is actually filtering on.
FEATURE_STOP_WORDS = {
    "send", "show", "give", "me", "us", "my", "i", "want", "need", "looking",
    "for", "from", "with", "have", "having", "has", "that", "which", "what", "the", "a", "an",
    "carry", "currently", "stock", "available", "among", "does", "had", "about", "information", "instead", "now",
    "monavalada", "monawaladda", "monawala", "monawalada", "මොනවලද",
    "any", "some", "all", "of", "and", "or", "is", "are", "do", "you", "your",
    "please", "product", "products", "item", "items", "one", "ones", "thing",
    "get", "find", "see", "list", "under", "in", "on", "at", "to", "can",
    # Words that frame a question rather than describe a product. "I meant are
    # there watches with sim support" filtered on "meant" and "support" as
    # though they were features, so the reply read "Smart watch with meant sim
    # support" and matched nothing.
    "meant", "mean", "means", "actually", "sorry", "want", "wanted", "need",
    "needed", "asking", "ask", "tell", "know", "details", "support", "supports",
    "supported", "feature", "features", "facility", "wondering", "maybe",
    "there", "it", "this", "these", "those", "only", "also", "like", "good",
    # Sinhala and Tamil carry the request in words the customer types in Latin
    # letters. Left in, "sim danna puluwan" filtered on "danna" and "puluwan"
    # as though they were features, so nothing could ever match.
    "ekak", "ona", "oni", "one", "mata", "mage", "api", "oyage", "eken", "yanna", "make",
    "thiyenawada", "thiyenavada", "tiyenavada", "thiyenawa", "thiyenne", "tiyenawada", "nadda", "natha",
    "nathi", "naha", "danna", "denna", "puluwan", "puluwanda", "ewa", "eka",
    "ewanna", "evanna", "ewanavada", "evanavada", "ewanawada", "evanawada",
    "pennanna", "balanna", "hoyanna", "karanna", "tikak",
    "vala", "wala", "visthara", "vistara", "wisthara", "wistara", "dana", "ganna", "danaganna",
    "wage", "saha", "harida", "kiyanna", "monawada", "mokakda", "kohomada",
    "meka", "meke", "oyala", "laga", "langa", "gawa", "oyalage", "oyalaga", "oyalalanga", "oyalalaga", "thiyena",
    "tiyena", "monada", "irukka", "irukku", "anuppu", "venum", "kaattu", "enna",
    "idhu", "ithu", "ungalidam", "உங்களிடம்", "என்னென்ன",
    "ඔයාලගේ", "ඔයාලගෙ", "ඔයාලගාව", "ඔයාලාගේ", "තියෙන", "මොනවාද",
    "තියෙනවද", "තියෙනවා", "නැද්ද", "නැහැ", "දාන්න", "දෙන්න", "පුළුවන්",
    "එවන්න", "පෙන්නන්න", "බලන්න", "ඕන", "ඕනේ", "මට", "එකක්", "මොනවද",
    "இருக்கா", "அனுப்பு", "காட்டு", "வேண்டும்", "எனக்கு",
}

# A customer says "waterproof"; the seller writes "IP68" or "water resistant".
# Matching the exact word alone found nothing and reported that no product had
# a feature the seller had described in different words.
FEATURE_SYNONYMS = {
    "waterproof": ("waterproof", "water resistant", "water-resistant", "ip67", "ip68", "ipx7", "ipx8", "splash"),
    "water": ("waterproof", "water resistant", "water-resistant", "ip67", "ip68", "ipx", "splash"),
    "resistant": ("resistant", "resistance", "waterproof"),
    "calling": ("calling", "call", "bluetooth calling", "phone call"),
    "call": ("call", "calls", "calling"),
    "calls": ("call", "calls", "calling"),
    "gaming": ("gaming", "game", "low latency"),
    "light": ("light", "backlight", "lighting"),
    "backlight": ("backlight", "backlit", "lighting"),
    "fabric": ("fabric", "cotton", "polyester", "linen", "silk", "nylon", "wool", "viscose"),
    "material": ("material", "ceramic", "stoneware", "steel", "glass", "plastic", "silicone", "leather",
                 "aluminium", "aluminum", "polyester", "cotton", "wood"),
    "noise": ("noise", "anc", "noise cancelling", "noise cancellation"),
    "fast": ("fast", "quick", "rapid"),
    "fast charging": ("fast charging", "fast charge", "quick charge", "quick charging", "rapid charging", "fast-charging"),
    "charging": ("charging", "charge", "charger"),
    "sim": ("sim", "sim slot", "sim card"),
    "battery": ("battery", "mah"),
    "warranty": ("warranty", "guarantee"),
}

def normalized_specs(text):
    text = re.sub(r"(?<=\d),(?=\d{3}\b|\d{3}mah)", "", text, flags=re.I)
    text = re.sub(r"(\d+)k\s*mah\b", r"\g<1>000mah", text, flags=re.I)
    return re.sub(r"(\d+)\s+(mah|w|wh|gb|hz)\b", r"\1\2", text, flags=re.I)


def feature_terms(message, category_name):
    """The feature words left once the request and the category are removed.

    "send me smart watches with water resistant" is a category request AND a
    filter. Reading only the category answered it with every smart watch,
    including the ones without the feature the customer asked for.
    """
    # Plural and singular both, so the "watches" of "smart watches" is
    # recognised as part of the category "Smart watch" rather than surviving as
    # a feature the customer never asked for.
    category_words = message_word_alias_set(str(category_name or ""))
    # Sellers write compounds as one word ("PowerBanks") and customers type
    # them as two ("power banks"). Word matching alone left both halves behind
    # as features nothing could satisfy.
    category_collapsed = normalized_phrase(str(category_name or ""))

    def belongs_to_category(word):
        if message_word_alias_set(word) & category_words:
            return True

        # Only for words that could be part of a name. A capacity like
        # "20000mah" must never be absorbed into the category.
        if any(letter.isdigit() for letter in word):
            return False

        return bool(category_collapsed) and (
            word.rstrip("s") in category_collapsed
            or category_collapsed in word
        )

    # Keep decimal specs such as Bluetooth 5.3 together across punctuation cleanup.
    parts = re.split(r"(\b\d+(?:\.\d+)+[a-z]*\b)", normalized_specs(message).casefold())
    return [
        word
        for index, part in enumerate(parts)
        for word in ([part] if index % 2 else word_characters(part).split())
        if word not in FEATURE_STOP_WORDS
        and len(word) > 1
        and not belongs_to_category(word)
    ]


def direct_spec_evidence(question, product):
    """Quote the actual rating or charging spec without inferring safe uses."""
    query = re.sub(re.escape(product["name"]), " ", question, flags=re.I)
    terms = set(feature_terms(query, "")) - {"da", "ද", "ආ", "මේක", "இது"}
    if "water" in terms and terms & {"resistant", "resistance"} and terms <= {"water", "resistant", "resistance"}:
        pattern = re.compile(r"\b(?:water[- ]?resistan(?:t|ce)|waterproof|ip[0-6x][1-9]|splash[- ]resistan(?:t|ce))\b", re.I)
    elif terms in ({"fast", "charging"}, {"fast", "charge"}):
        pattern = re.compile(r"\b(?:fast|quick|rapid)[- ]charg(?:e|ing)\b", re.I)
    else:
        return []
    facts = product_description_lines(product, pattern)
    return facts if len(product_spec_support(facts, pattern)) == 1 else []


def product_mentions_feature(product, term):
    """Match complete terms and keep negation within the same clause."""
    if term in {"call", "calls"}:
        term = "calling"
    pattern = FEATURE_PATTERNS.get(term.casefold())
    if pattern:
        return product_spec_support(product_description_lines(product, pattern), pattern) == {True}

    candidates = FEATURE_SYNONYMS.get(term, (term,))
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(c) for c in candidates) + r")s?\b", re.I)
    for field in ("description", "aiDescription", "productSize", "brand", "colourName", "name"):
        source = normalized_specs(str(product.get(field) or ""))
        lines = [line for line in re.split(r"\n+|(?<=[.!?])\s+", source) if pattern.search(line)]
        if lines:
            return product_spec_support(lines, pattern) == {True}
    return False


def shared_category_name(products):
    """The category these products have in common, if they share one."""
    names = {
        product.get("categoryName", "")
        for product in products
        if product.get("categoryName")
    }
    return names.pop() if len(names) == 1 else ""


def products_with_features(products, terms):
    """Products whose descriptions cover every feature word the customer used.

    Deterministic on purpose: the seller's text either contains the feature or
    it does not, and reading it here costs nothing and cannot hallucinate. The
    model is only worth calling when this finds nothing, in case the seller
    described the feature in words this does not know.
    """
    if not terms:
        return []
    if "wireless" in terms and "charging" in terms:
        terms = [term for term in terms if term not in {"wireless", "charging"}] + ["wireless charging"]
    elif "fast" in terms and "charging" in terms:
        terms = [term for term in terms if term not in {"fast", "charging"}] + ["fast charging"]

    return [
        product
        for product in products
        if all(product_mentions_feature(product, term) for term in terms)
    ]


def availability_match(watch, products):
    scope = category_products(products, watch["category"])
    # An out-of-stock product should not trigger a one-shot alert even if a
    # contradictory stale variant summary still reports inventory.
    candidates = (p for p in products_with_features(scope, watch["terms"]) if p.get("availableStock", 0) > 0)
    return next(iter(priced_stock(candidates, watch.get("ceilingMinor"))), None)


def claim_availability_alert(database, reference, watch, *, queued_offer=None):
    # A second browser tab or concurrent webhook must not consume the same alert twice.
    @google_firestore.transactional
    def claim(transaction):
        current = reference.get(transaction=transaction).to_dict() or {}
        if (current.get("availabilityWatch") != watch or current.get("aiPaused")
                or current.get("state") != "browsing" or current.get("status") != "active"
                or current.get("businessId") != watch.get("businessId")
                or watch["expiresAt"] <= datetime.now(timezone.utc)):
            return False
        updates = {"availabilityWatch": None}
        if queued_offer:
            # Bind the one-shot claim only while the authoritative, projected
            # public offer still matches the cached shortlist and consent.
            if not queued_stock_offer_current(database, current["businessId"], queued_offer, transaction=transaction):
                return False
            updates[STOCK_WATCH_CLAIM] = queued_offer
        transaction.update(reference, updates)
        return True

    return claim(database.transaction())


def comparison_capacities(message):
    text = normalized_specs(message.casefold())
    if re.search(r"\b(?:rs|lkr|rupees|budget|price)\b|රු\.", text):
        return []
    return list(dict.fromkeys(re.findall(r"(?<![\w.])([1-9]\d{3,5})(?:mah)?\b", text)))


def bank_choices(products, capacity):
    matches = []
    for item in products:
        if "powerbank" not in normalized_phrase(f"{item.get('categoryName', '')} {item['name']}"):
            continue
        # A description may advertise other models or mention another device's battery.
        for field in ("name", "productSize", "description", "aiDescription"):
            source = normalized_specs(str(item.get(field) or "").casefold())
            sizes = set(re.findall(r"\b(\d+)mah\b", source))
            if sizes:
                if sizes == {capacity} and product_mentions_feature(item, capacity + "mah"):
                    matches.append(item)
                break
    return matches


def charging_output(item):
    # Input wattage describes recharging the bank, not charging the phone.
    for field in ("description", "name", "aiDescription"):
        ratings = set()
        for part in re.split(r"[,;!\n]|\.\s+|(?=\boutput\s*[:=-]?\s*\d)", item.get(field) or "", flags=re.I):
            if re.search(r"\b(?:input|recharge|adapter|not|unsupported|without)\b", part, re.I):
                continue
            if field == "name" or re.search(r"\b(?:output|charg(?:ing|e)|pd)\b", part, re.I):
                ratings.update(float(w) for w in re.findall(r"\b(\d+(?:\.\d+)?)\s*W\b", part, re.I))
        if ratings:
            return ratings.pop() if len(ratings) == 1 else None
    return None


def measurable_pick(items, question, language, reference=None):
    """Use only comparable, explicit ratings when a general recommendation has no AI answer."""
    options = [*items, reference] if reference else items
    category = normalized_phrase(shared_category_name(options))
    if not category:
        return None
    if re.search(r"\b(?:cheapest|lowest price|aduma)\b|අඩුම", question, re.I):
        priced = [item for item in items if item.get("sellingPriceMinor", 0) > 0]
        if priced and not reference:
            pick = min(priced, key=lambda item: item["sellingPriceMinor"])
            return pick, conversation_text("shown-cheapest", language, product=pick["name"],
                                           amount=money_text(pick["sellingPriceMinor"]))
        return None
    if re.search(r"\b(?:gaming|calls?|mic|music|bass|sound|waterproof|wireless|warranty|lightweight)\b", question, re.I):
        return None
    if "earbud" in category:
        label = "Battery life"
    elif "powerbank" in category:
        label = "Charging power" if re.search(r"\b(?:fast|watts?|speed)\b", question, re.I) else "Battery capacity"
    else:
        return None
    rows = {key: values for key, *values in comparison_feature_rows(options)}
    feature_request = re.search(r"features?|විශේෂාංග|அம்ச", question, re.I)
    if feature_request and not reference:
        # Only recommend on breadth when one model has more documented specs.
        scores = [sum(row[i] != "-" for row in rows.values()) for i in range(len(items))]
        if not scores or max(scores) < 2 or scores.count(max(scores)) != 1:
            return None
        index = scores.index(max(scores))
        item = items[index]
        spec = ", ".join(row[index] for row in rows.values() if row[index] != "-")
        reason = conversation_text("spec-pick", language, spec=spec)
        return item, f"{item['name']} · {money_text(item['sellingPriceMinor'])}\n{reason}"
    values = rows.get(label, [])
    # Multiple ratings (e.g. case vs earbud) cannot be ranked as one number.
    ratings = [re.findall(r"\d+(?:\.\d+)?", value.replace(",", "")) for value in values]
    if not any(ratings) or (reference and len(ratings[-1]) != 1):
        return None
    scores = [float(numbers[0]) if len(numbers) == 1 else 0 for numbers in ratings]
    high = max(scores)
    index = scores.index(high)
    if not high or scores.count(high) != 1 or index >= len(items):
        return None
    item = items[index]
    reason = conversation_text("spec-pick", language, spec=values[index])
    return item, f"{item['name']} · {money_text(item['sellingPriceMinor'])}\n{reason}"


def comparison_table(products, *, whatsapp=False, markdown=""):
    """Format technical specs from seller descriptions when a table is needed."""
    if len(products) < 2:
        return ""

    rows = comparison_grid(products, markdown)
    if whatsapp:
        # Reuse the image rows so the text also has the specs if delivery fails.
        sections = []
        for index, product in enumerate(products, start=1):
            facts = [f"{row[0]}: {row[index]}" for row in rows if row[index] not in {"", "-", "—", "–"}]
            sections.append(f"*{product['name']}*\n" + "\n".join(facts or ["No comparable specs listed."]))
        return "*Product comparison*\n\n" + "\n\n".join(sections)

    names = [" ".join(item.get("name", "").replace("|", "/").split()) for item in products]
    lines = [
        "| Spec | " + " | ".join(names) + " |",
        "|" + "---|" * (len(names) + 1),
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def exact_product_mentions(message, products):
    # Match whole model names, keeping "Buds Pro" over "Buds" at the same mention.
    name_matches = {}
    normalized = f" {' '.join(word_characters(message).split())} "
    for product in products:
        for value in (product.get("name"), product.get("shortCode")):
            name = " ".join(word_characters(value or "").split())
            if not name:
                continue
            for match in re.finditer(rf"(?= {re.escape(name)} )", normalized):
                start = match.start()
                name_matches.setdefault((start, start + len(name) + 1), []).append(product)
    exact = {}
    for (start, end), matches in name_matches.items():
        if not any(left <= start and end <= right and (left, right) != (start, end)
                   for left, right in name_matches):
            exact.update((product["id"], product) for product in matches)
    return list(exact.values())


def find_matching_products(message, products):
    """Every catalogue item that matches the customer's wording equally well."""
    clean_message = str(message).strip().casefold()
    numbered_choice = re.fullmatch(r"(?:product|item)?\s*#?\s*(\d+)", clean_message)
    if numbered_choice:
        product_index = int(numbered_choice.group(1)) - 1
        if 0 <= product_index < len(products):
            return [products[product_index]]

    exact = exact_product_mentions(clean_message, products)
    if exact:
        return exact

    customer_tokens = message_tokens(clean_message)
    scored_products = []

    for product in products:
        product_words = message_tokens(product.get("name", ""))
        matching_words = customer_tokens & product_words

        if matching_words:
            scored_products.append((len(matching_words), product))

    if not scored_products:
        return []

    scored_products.sort(key=lambda item: item[0], reverse=True)
    highest_score = scored_products[0][0]

    # One shared word is not an identification. "How long does it take to
    # charge" overlaps "Fast Charge Power Bank" on "charge" alone, which
    # selected the wrong product and made a feature question look like a
    # request for that product's full details. A single-word match only counts
    # when the message is essentially just that word.
    if highest_score < 2 and len(customer_tokens) > 2:
        return []

    return [product for score, product in scored_products if score == highest_score]


def find_product_in_message(message, products):
    """Resolve a catalogue choice by number, name, short code or useful words."""
    matches = find_matching_products(message, products)
    return matches[0] if len(matches) == 1 else None


def is_catalog_number_choice(message):
    """Return True when the customer only selects a numbered catalogue item."""
    return bool(
        re.fullmatch(
            r"(?:product|item)?\s*#?\s*\d+",
            str(message).strip().casefold(),
        ),
    )


def normalized_phrase(value):
    return "".join(word_characters(value).split())


def is_finished_selecting_items(message):
    """Recognise a short reply that means the customer's cart is complete."""
    clean_message = str(message).strip().casefold()
    compact_message = normalized_phrase(clean_message)

    return compact_message in {
        "no",
        "nothanks",
        "nothingelse",
        "thatiseverything",
        "thatsall",
        "thatwillbeall",
        "done",
        "enough",
        "continue",
        "proceed",
        "checkout",
    } or compact_message in {
        "නැහැ",
        "නෑ",
        "එපා",
        "වෙනමොනවත්එපා",
        "ඇති",
        "ඉවරයි",
        "இல்லை",
        "வேண்டாம்",
        "போதும்",
        "முடிந்தது",
    }


def find_category_request(message, products, require_cue=True):
    """Resolve an explicit request for a whole product category."""
    clean_message = str(message).strip().casefold()
    compact_message = normalized_phrase(clean_message)
    category_cues = {"show", "list", "all", "category", "categories", "have"}
    message_words = message_tokens(clean_message)
    # Singular and plural forms of what the customer actually typed, so a
    # category alias has to match a whole word rather than any run of letters.
    message_word_aliases = message_word_alias_set(clean_message)
    categories = {
        product.get("categoryName", "").strip()
        for product in products
        if product.get("categoryName", "").strip()
    }

    phrase_aliases = message_phrase_aliases(clean_message)

    for category in categories:
        compact_category = normalized_phrase(category)
        category_aliases = {compact_category}
        if compact_category.endswith("s"):
            category_aliases.add(compact_category[:-1])
        if compact_category.endswith("es"):
            category_aliases.add(compact_category[:-2])
        category_words = message_tokens(category)
        exact_category = compact_message in category_aliases
        # Match whole words, not substrings of the squashed message. Stripping
        # "es" off "Shoes" leaves the stub "sho", which is inside "show" - so
        # "show products" resolved to the Shoes category.
        # A category written as one token ("Powerbanks") is often typed as two
        # ("power bank"), so joined runs of consecutive words are compared too.
        # This keeps whole-word matching - unlike substring matching, which
        # made "show" resolve to the Shoes category.
        category_is_named = bool(category_aliases & message_word_aliases) or bool(
            category_aliases & phrase_aliases
        ) or (
            bool(category_words) and category_words.issubset(message_words)
        ) or (
            # A distinctive word is enough when it points at one category and
            # one only. Requiring every word meant "routers" could not reach
            # "Routers and modems" and "watches" could not reach "Smart watch"
            # - the customer has to type the seller's exact wording or get
            # nothing. Uniqueness is what keeps this from guessing.
            category == unique_category_for(message, products)
        )
        has_category_cue = bool(category_cues & message_words)

        # On the ordering path the intent is already known, so naming the
        # category is enough - "I want to order a powerbank" carries no
        # "show"/"list" cue and used to fall through to the whole catalogue.
        if exact_category or (category_is_named and (has_category_cue or not require_cue)):
            return category

    return None


CATEGORY_CORRECTION = re.compile(
    r"(?<!\w)(?:neme(?:i|y)?|nemeyi|neweyi|නෙමේ|නෙමෙයි|නෙවෙයි)(?!\w)"
    r"|\bbut\b",
    re.I,
)


def corrected_category_request(message, products):
    # Accept a correction only when both sides resolve to different catalogue categories.
    for marker in CATEGORY_CORRECTION.finditer(message):
        before, after = message[:marker.start()], message[marker.end():].strip(" ,:;")
        if marker.group().casefold() == "but" and not re.search(r"\bnot\b", before, re.I):
            continue
        rejected = find_category_request(before, products, require_cue=False)
        requested = find_category_request(after, products, require_cue=False)
        if rejected and requested and rejected != requested:
            return after, requested
    return message, None


# Words that appear in so many category names they identify nothing on their
# own. "smart" matches Smart watch and a smart bulb; "power" matches PowerBanks
# and a power cable.
WEAK_CATEGORY_WORDS = {"smart", "power", "wireless", "mini", "pro", "new", "and"}


def unique_category_for(message, products):
    """The single category a distinctive word in the message points at.

    Shared by the matcher and the "did you mean" fallback, so a word that is
    good enough to ask about is good enough to act on when nothing else
    matched.
    """
    message_words = message_word_alias_set(message)
    candidates = set()

    for product in products:
        category = product.get("categoryName", "").strip()

        if not category:
            continue

        distinctive = {
            word
            for word in message_word_alias_set(category)
            if word not in WEAK_CATEGORY_WORDS and len(word) > 2
        }

        if distinctive & message_words:
            candidates.add(category)

    return candidates.pop() if len(candidates) == 1 else None


def closest_category(message, products):
    """The one category a half-named request is probably reaching for.

    "watches" does not match "Smart watch": the matcher needs every word of the
    category, and rightly so - a partial match is a guess. But a guess offered
    as a question costs nothing, while "I did not catch which product you
    meant" ends the conversation.

    Returns a category only when exactly one is a candidate. Two candidates
    means the guess would be a coin flip, and the customer is better served by
    the category list.
    """
    return unique_category_for(message, products)


def closest_product(message, products):
    """The one product a half-remembered name is probably reaching for.

    Model codes carry the identity - "aspor a337", "gm2" - so a message sharing
    one with exactly one product is almost certainly about it, even when the
    rest of the name is wrong or missing.
    """
    message_words = message_word_alias_set(message)
    candidates = [
        product
        for product in products
        if any(
            any(letter.isdigit() for letter in word)
            and any(letter.isalpha() for letter in word)
            and word in message_words
            for word in message_word_alias_set(product.get("name", ""))
        )
    ]

    return candidates[0] if len(candidates) == 1 else None


def category_products(products, category_name, excluded_product_id=None):
    return [
        product
        for product in products
        if product.get("categoryName") == category_name
        and product.get("id") != excluded_product_id
    ]


def related_products(products, selected_product, limit=4):
    """Recommend catalogue items without allowing the AI to invent products.

    Same category first, then the rest of the catalogue. Within each group the
    closest price comes first, because a shopper looking at a LKR 3,000 bag is
    far more likely to want the LKR 3,500 one than the LKR 25,000 one.
    """
    if not selected_product:
        return []

    selected_id = selected_product.get("id")
    target_price = selected_product.get("sellingPriceMinor", 0)

    def price_distance(product):
        return abs(product.get("sellingPriceMinor", 0) - target_price)

    same_category = sorted(
        category_products(
            products,
            selected_product.get("categoryName"),
            selected_id,
        ),
        key=price_distance,
    )
    same_category_ids = {product.get("id") for product in same_category}
    other_products = sorted(
        (
            product
            for product in products
            if product.get("id") != selected_id
            and product.get("id") not in same_category_ids
        ),
        key=price_distance,
    )
    # A cross-sell should reach beyond the shelf they are already looking at,
    # so at least a third of the strip comes from other categories when they
    # exist. All same-category made it a duplicate of the listing above it.
    # A cross-sell should reach past the shelf they are already looking at, so
    # a slot or two is reserved for other categories when any exist. All
    # same-category made the strip a duplicate of the listing above it.
    reserved = min(len(other_products), max(1, limit // 3)) if other_products else 0
    picked = same_category[: limit - reserved] + other_products[:reserved]

    # Backfill if either side ran short, without repeating anything.
    for product in same_category + other_products:
        if len(picked) >= limit:
            break
        if product not in picked:
            picked.append(product)

    return picked[:limit]


def normalize_chat_cart(value):
    """Keep only variant identifiers and safe positive quantities in chat state."""
    if value is None:
        return None
    if not isinstance(value, list):
        raise ApiError("validation_error", "The order draft must be a list.", 422)
    if len(value) > 50:
        raise ApiError(
            "too_many_order_items",
            "An order can contain no more than 50 item rows.",
            422,
        )

    quantities = {}

    for item in value:
        if not isinstance(item, dict):
            continue
        variant_id = str(item.get("variantId") or "").strip()
        if not variant_id:
            continue

        try:
            quantity = non_negative_integer(item.get("quantity", 0), "Draft item quantity")
        except ValueError as error:
            raise ApiError("validation_error", str(error), 422) from error

        if quantity:
            total = quantities.get(variant_id, 0) + quantity
            if total > 999:
                raise ApiError("validation_error", "Draft item quantity cannot exceed 999.", 422)
            quantities[variant_id] = total

    return [
        {"variantId": variant_id, "quantity": quantity}
        for variant_id, quantity in quantities.items()
    ]


def summarize_chat_cart(cart, products):
    variants = {}

    for product in products:
        for variant in product.get("variants", []):
            variants[variant.get("id")] = (product, variant)

    summary = []

    for item in cart:
        match = variants.get(item.get("variantId"))

        if not match:
            continue

        product, variant = match
        quantity = item["quantity"]
        # create_order prices and weighs each line from the variant. Using the
        # product's price here showed the customer one subtotal and charged
        # another whenever a size was priced differently.
        unit_price = variant.get("sellingPriceMinor") or product.get(
            "sellingPriceMinor",
            0,
        )
        unit_weight_grams = variant.get("weightGrams") or product.get(
            "weightGrams",
            0,
        )
        summary.append(
            {
                "variantId": variant.get("id"),
                "productId": product.get("id"),
                "productName": product.get("name", ""),
                "size": variant.get("size", ""),
                "sku": variant.get("sku", ""),
                "quantity": quantity,
                "unitPriceMinor": unit_price,
                "lineTotalMinor": unit_price * quantity,
                "unitWeightGrams": unit_weight_grams,
                "lineWeightGrams": unit_weight_grams * quantity,
                "imageUrl": (product.get("media") or [{}])[0].get("url", ""),
            },
        )

    return summary


DELIVERY_FEE_PHRASES = (
    "delivery fee",
    "delivery charge",
    "delivery cost",
    "delivery price",
    "delivery kiyada",
    "shipping fee",
    "shipping charge",
    "shipping cost",
    "courier fee",
    "courier charge",
    "courier cost",
    "postage",
    "gasthuwa",
    "gaasthuwa",
    "ගාස්තු",
    "බෙදාහැරීමේ",
    "කුරියර්",
    "கட்டணம்",
    "டெலிவரி",
)


DELIVERY_TIME_PHRASES = (
    "how long",
    "how many days",
    "how soon",
    "delivery time",
    "delivery days",
    "when will i get",
    "when will it",
    "kochchara kalak",
    "koccara kalak",
    "kiyaa dawasak",
    "kiya dawasak",
    "කොනතරු",
    "දවස්",
    "කාලයක්",
    "எத்தனை நாட்",
    "எவ்வளவு நாள்",
)


def is_delivery_time_question(message):
    """Recognise "how long will it take", the other half of every delivery ask.

    Sellers configure averageDeliveryDays per courier and it is snapshotted
    onto every order, but it was never shown to a customer - so the most common
    pre-purchase question after price had no answer at all.
    """
    text = str(message).casefold()

    if (not any(phrase in text for phrase in DELIVERY_TIME_PHRASES)
            or is_sinhala_return_question(text) or is_warranty_courier_refund_question(text)):
        return False

    # The Sinhala send verbs start a word. Searching for "යව" anywhere
    # matched the tail of "ස්වයංක්‍රීයව" (automatically) in stock-alert asks.
    if re.search(r"(?:^|[\s.,!?;:(])(?:යව|එව)", text):
        return True
    return any(
        word in text
        for word in (
            "deliver",
            "delivery",
            "shipping",
            "courier",
            "arrive",
            "order",
            "ලැබෙ",
            "ඩෙලිවරි",
            "ඩිලිවරි",
            "டெலிவரி",
            "வர",
        )
    )


def is_delivery_fee_question(message):
    """Recognise a delivery-price question in English, Sinhala or Tamil."""
    if (item_quote_question(message) or is_warranty_courier_refund_question(message)
            or is_sinhala_return_question(message)):
        return False
    text = str(message).casefold()

    if any(phrase in text for phrase in DELIVERY_FEE_PHRASES):
        return True

    asks_price = any(
        word in text for word in ("how much", "kiyada", "how many", "එවනවද", "කීයද")
    )
    return asks_price and any(
        word in text for word in ("delivery", "shipping", "courier", "deliver")
    )


def cart_contents_message(cart_summary):
    """List what is in the cart, priced, so "show my cart" has a real answer."""
    if not cart_summary:
        return (
            "Your cart is empty at the moment. Tell me what you are looking "
            "for and I will show you what we have."
        )

    lines = [
        f"- {item['quantity']} x {item['productName']}"
        + (f" ({item['size']})" if item["size"] else "")
        + f" - LKR {item['lineTotalMinor'] / 100:,.2f}"
        for item in cart_summary
    ]
    subtotal = sum(item["lineTotalMinor"] for item in cart_summary)

    return (
        "Here is what is in your cart:\n"
        + "\n".join(lines)
        + f"\nItems total: LKR {subtotal / 100:,.2f} (delivery is added once "
        "I know your district). Anything else, or shall we continue?"
    )


def cart_weight_grams(cart_summary):
    return sum(item.get("lineWeightGrams", 0) for item in cart_summary)


def session_catalog(database, session):
    """Load the seller's public catalogue for one chat session."""
    business_snapshot = (
        database.collection("businesses").document(session["businessId"]).get()
    )
    business = business_snapshot.to_dict()
    if not business:
        raise ApiError("store_not_found", "This Vendly store is unavailable.", 404)
    catalog = get_public_store(database, business.get("shortCode"))
    if catalog["business"].get("id") != session["businessId"]:
        raise ApiError("chat_store_changed", "Please reopen this shop to continue.", 409)
    fresh_location = business.get("storeLocation")
    if isinstance(fresh_location, dict):
        fresh_location = {key: fresh_location[key] for key in ("openingHours", "isOnlineOnly") if key in fresh_location}
    return {
        **catalog,
        # Only recurring hours consumes this internal current business view.
        # Catalogue location can be cached even after a seller policy edit.
        "_hoursAuthority": {"status": business.get("status"), "storeLocation": fresh_location},
        "business": {
            **catalog["business"],
            "chatStyle": business.get("chatStyle", "friendly"),
            "chatLength": business.get("chatLength", "balanced"),
            "storefrontFaq": business.get("storefrontFaq", ""),
            "storefrontPolicyAnswers": business.get("storefrontPolicyAnswers", {}),
        },
    }


def cheapest_courier_quote(database, business_id, district, weight_grams):
    """The lowest delivery fee for one district across the seller's couriers.

    Customers are quoted, and orders are assigned, the cheapest courier for
    their district. Delivery quality only breaks a price tie, unlike the seller
    dashboard recommendation which weighs success rate first.
    """
    if not str(district or "").strip():
        return None

    quotes = recommend_couriers(
        database,
        business_id,
        max(int(weight_grams or 0), 1000),
        district,
    )

    # A courier can still be active after the last configured waybill was
    # assigned. Don't display or pick an option checkout cannot fulfill.
    eligible = (quote for quote in quotes if available_waybill_sequence(quote["courier"]) is not None)
    return min(eligible, key=lambda quote: (quote["deliveryFeeMinor"], -quote["score"]), default=None)


def delivery_quote(database, business_id, district, weight_grams):
    """Price one delivery with the courier the order would actually use."""
    quoted_weight = max(int(weight_grams or 0), 1000)
    best = cheapest_courier_quote(database, business_id, district, weight_grams)

    if not best:
        return None

    courier = best["courier"]

    return {
        "courierId": courier.get("id", ""),
        "district": district_display_name(district),
        "courierName": courier.get("name", ""),
        "averageDeliveryDays": courier.get("averageDeliveryDays", 0),
        "firstKgPriceMinor": district_first_kg_price(
            courier,
            normalize_district(district),
        ),
        "extraKgPriceMinor": courier.get("extraKgPriceMinor", 0),
        "weightGrams": quoted_weight,
        "isEstimate": not weight_grams,
        "deliveryFeeMinor": best["deliveryFeeMinor"],
    }


def delivery_rates_message(quote, language):
    courier = quote.get("courierName")
    return conversation_text(
        "delivery-rates" if courier else "delivery-rates-unnamed", language,
        district=quote["district"], courier=courier,
        first=money_text(quote["firstKgPriceMinor"]), extra=money_text(quote["extraKgPriceMinor"]),
    )


def delivery_quote_message(quote, asked_about_time=False, *, language="en"):
    """Explain the district price and the extra-kilogram rate that built it.

    `asked_about_time` puts the days first. The customer who asked how long it
    takes should not have to read a price breakdown to reach their answer.
    """
    days = quote.get("averageDeliveryDays") or 0
    if language != "en":
        rates = delivery_rates_message(quote, language)
        timing = conversation_text(
            "delivery-time" if days else "delivery-time-unknown",
            language, district=quote["district"], days=days,
        )
        if asked_about_time:
            return f"{timing} {rates}"
        if quote["isEstimate"]:
            fee = f"{rates} {conversation_text('delivery-estimate-weight', language)}"
        else:
            total = conversation_text("delivery-total", language, district=quote["district"],
                                      amount=money_text(quote["deliveryFeeMinor"]))
            fee = f"{total} {rates}"
        return f"{fee} {timing}" if days else fee

    courier_text = f" with {quote['courierName']}" if quote.get("courierName") else ""
    if asked_about_time:
        lead = (
            f"{quote['courierName'] or 'The courier'} usually delivers to "
            f"{quote['district']} in about {days} working "
            f"{'day' if days == 1 else 'days'}."
            if days
            else f"The seller has not recorded a delivery time for "
            f"{quote['district']} yet, so I do not want to guess at one."
        )
        price = (
            f"Delivery there is LKR {quote['firstKgPriceMinor'] / 100:,.2f} for "
            f"the first 1 kg, plus LKR {quote['extraKgPriceMinor'] / 100:,.2f} "
            "for each extra 1 kg."
        )
        return f"{lead} {price}"

    parts = [
        f"Delivery to {quote['district']}{courier_text} is LKR "
        f"{quote['firstKgPriceMinor'] / 100:,.2f} for the first 1 kg, plus LKR "
        f"{quote['extraKgPriceMinor'] / 100:,.2f} for each extra 1 kg.",
    ]

    if quote["isEstimate"]:
        parts.append(
            "That is the price for a 1 kg parcel. Add items to your order and I "
            "will confirm the exact delivery fee for their total weight.",
        )
    else:
        parts.append(
            f"Delivery for your selected items is LKR {quote['deliveryFeeMinor'] / 100:,.2f}.",
        )

    # "When will it come?" is the question that follows "how much?" every time.
    if days:
        parts.append(
            f"{quote['courierName'] or 'The courier'} usually delivers to "
            f"{quote['district']} in about {days} working "
            f"{'day' if days == 1 else 'days'}.",
        )

    return " ".join(parts)


def parse_customer_name(message):
    clean_name = re.sub(
        r"^(?:my name is|name is|i am|i'm)\s+",
        "",
        str(message).strip(),
        flags=re.IGNORECASE,
    ).strip()

    if len(clean_name) < 2 or not any(character.isalpha() for character in clean_name):
        raise ValueError("Please enter a valid full name.")

    return required_text(clean_name, "Customer name", 160)


def parse_delivery_address(message):
    clean_address = re.sub(
        r"^(?:my address is|deliver to|delivery address is)\s+",
        "",
        str(message).strip(),
        flags=re.IGNORECASE,
    ).strip()
    parts = [part.strip() for part in clean_address.split(",") if part.strip()]

    if len(parts) < 3:
        raise ValueError(
            "Please send the street address, nearest city and district separated "
            "by commas. Example: No. 45 Park Road, Dehiwala, Colombo.",
        )

    return {
        "line1": ", ".join(parts[:-2]),
        "line2": "",
        "city": parts[-2],
        "district": parts[-1],
        "postalCode": "",
    }


def is_optional_phone_skip(message):
    """Return True when the customer intentionally has no second number.

    The prompt asks them to type 'skip', and the translation keeps that command
    in English, but a Sinhala or Tamil speaker will often answer in their own
    words instead. Both are accepted.
    """
    return str(message).strip().lower() in {
        "skip", "no", "none", "n/a", "na", "no second number",
        "i don't have one", "i do not have one", "continue",
        "නෑ", "නැහැ", "එපා", "නැත", "අවශ්‍ය නැහැ", "දෙවෙනි නම්බර් නෑ",
        "இல்லை", "வேண்டாம்", "தவிர்", "கிடையாது",
    }


def parse_required_location(message, field_name):
    """Validate a single free-text location field collected by the chatbot."""
    value = str(message).strip()
    if len(value) < 2 or not any(character.isalpha() for character in value):
        raise ValueError(f"Please enter a valid {field_name}.")
    return required_text(value, field_name, 120)


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _shared_customer_chat(database, business_id, customer_uid, new_reference, new_session):
    """Reserve one conversation per verified customer/store without merging old histories."""
    pointer = database.collection("businesses").document(business_id).collection("customerChats").document(customer_uid)

    @google_firestore.transactional
    def save(transaction):
        pointer_snapshot = pointer.get(transaction=transaction)
        snapshot = None
        if pointer_snapshot.exists:
            reference = database.collection("publicChatSessions").document(pointer_snapshot.to_dict()["sessionId"])
            snapshot = reference.get(transaction=transaction)
            if snapshot.exists:
                current = snapshot.to_dict()
                if current.get("customerUid") != customer_uid or current.get("businessId") != business_id:
                    raise ApiError("chat_session_owner_mismatch", "The saved conversation does not belong to this customer and store.", 409)
        else:
            # First use only: adopt the latest matching legacy chat, without reading its messages.
            candidates = list(database.collection("publicChatSessions")
                .where(filter=FieldFilter("customerUid", "==", customer_uid))
                .where(filter=FieldFilter("businessId", "==", business_id))
                .stream(transaction=transaction))
            if candidates:
                snapshot = max(candidates, key=lambda item: str(item.to_dict().get("updatedAt") or item.to_dict().get("createdAt") or ""))

        # A deleted shared chat starts fresh; older archived conversations stay untouched.
        if snapshot is not None and snapshot.exists:
            reference = snapshot.reference
            current = snapshot.to_dict()
            updates = {
                "tokenHash": new_session["tokenHash"], "expiresAt": new_session["expiresAt"],
                "status": "active", "updatedAt": new_session["updatedAt"], "sharedConversation": True,
                "productId": None,
            }
            if new_session.get("productId"):
                updates["selectedProductId"] = new_session["productId"]
            transaction.update(reference, updates)
            current = {**current, **updates}
        else:
            reference = new_reference
            current = {**new_session, "productId": None, "sharedConversation": True}
            transaction.set(reference, current)
        if not pointer_snapshot.exists or pointer_snapshot.to_dict().get("sessionId") != reference.id:
            transaction.set(pointer, {"sessionId": reference.id})
        return reference, current

    return save(database.transaction())


def create_public_chat_session(database, payload, customer_uid=None, *, share_customer_chat=False,
                               channel_token=None, channel_details=None):
    store_code = payload.get("storeCode")
    product_code = payload.get("productCode")

    if product_code:
        catalog = get_public_product(database, product_code)
        business = catalog["business"]
        product = catalog["product"]
    elif store_code:
        catalog = get_public_store(database, store_code)
        business = catalog["business"]
        product = None
    else:
        raise ApiError(
            "public_link_required",
            "A store or product code is required.",
            422,
        )

    # The greeting is written before the customer has said anything, so there is
    # nothing to detect a language from. A returning visitor's browser sends the
    # language it settled on last time; a first-time visitor gets a short
    # trilingual line, which is what Sri Lankan shops actually do, rather than
    # an English wall.
    requested = str(payload.get("language") or "").strip().casefold()
    greeting_language = requested if requested in GREETING_LANGUAGES else ""
    english_greeting = (
        f"Welcome to {business['name']}. What would you like to know about "
        f"{product['name']}?"
        if product
        else f"Welcome to {business['name']}. What product would you like to know about?"
    )

    session_reference = database.collection("publicChatSessions").document()
    session_token = channel_token or secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    new_session = {
        "businessId": business["id"],
        "productId": product["id"] if product else None,
        "selectedProductId": product["id"] if product else None,
        "tokenHash": token_hash(session_token),
        "state": "browsing",
        # A returning visitor's browser supplies this; otherwise the first
        # customer message settles it.
        "language": greeting_language or "en",
        "cart": [],
        "customerDraft": {},
        "customerUid": customer_uid,
        "status": "active",
        "unreadBySeller": 0,
        "aiPaused": False,
        "needsSellerAttention": False,
        "createdAt": now,
        "updatedAt": now,
        "expiresAt": now + timedelta(hours=24),
    }
    if channel_token:
        # The signed webhook supplies the reply address. Checkout contact fields are separate.
        new_session.update(channel_details)
    if customer_uid and share_customer_chat:
        session_reference, saved_session = _shared_customer_chat(
            database, business["id"], customer_uid, session_reference, new_session,
        )
    else:
        session_reference.set(new_session)
        saved_session = new_session

    # Publish private chat ownership before the browser subscribes or sellers see activity.
    realtime_access_service.sync_chat_access(session_reference.get())
    try:
        activity_ref = get_rtdb_reference(f"businessChatActivity/{business['id']}")
        if activity_ref is not None:
            activity_ref.set({
                "lastUpdated": now.isoformat(),
                "sessionId": session_reference.id,
                "action": "session_created",
            })
    except Exception:
        pass

    if greeting_language in {"si", "ta"}:
        greeting = translate_chat_message(english_greeting, greeting_language)
    elif greeting_language == "en":
        greeting = english_greeting
    else:
        greeting = (
            f"Welcome to {business['name']}. How can I help you today? "
            "සිංහලෙන් හෝ தமிழில் கேட்கலாம්."
        )

    response = {
        "sessionId": session_reference.id,
        "sessionToken": session_token,
        "business": business,
        "product": product,
        "message": greeting,
        "action": "show-product" if product else "prompt-product",
        # A normal storefront conversation starts with a short question. The
        # catalogue is returned only after the customer asks for products or a
        # category. A product-specific link still opens that product directly.
        "products": [product] if product else [],
    }
    if saved_session.get("sharedConversation"):
        # Restore the adopted customer's cart without fetching any old message history.
        cart = saved_session.get("cart", [])
        products = get_public_store(database, business["shortCode"])["products"] if cart else []
        response.update({
            "sharedConversation": True, "state": saved_session.get("state", "browsing"),
            "orderId": saved_session.get("orderId"),
            "cart": cart, "customerDraft": saved_session.get("customerDraft", {}),
            "cartSummary": summarize_chat_cart(cart, products),
        })
    return response


def authorize_public_chat_session(
    database,
    session_id,
    provided_token,
    allow_closed=False,
    *,
    transaction=None,
):
    if not provided_token:
        raise ApiError(
            "chat_session_token_required",
            "A chat session token is required.",
            401,
        )

    reference = database.collection("publicChatSessions").document(session_id)
    snapshot = reference.get(transaction=transaction) if transaction is not None else reference.get()

    if not snapshot.exists:
        raise ApiError("chat_session_not_found", "Chat session not found.", 404)

    session = snapshot.to_dict()

    # Shared chats remain usable across devices after token rotation, using verified ownership.
    verified_uid = (getattr(g, "current_user", None) or {}).get("uid") if has_request_context() else None
    verified_shared_owner = session.get("sharedConversation") and verified_uid and session.get("customerUid") == verified_uid
    if not verified_shared_owner and not hmac.compare_digest(
        session.get("tokenHash", ""),
        token_hash(provided_token),
    ):
        raise ApiError("invalid_chat_session", "Chat session is invalid.", 401)
    # A completed order does not end the customer conversation. Customers must
    # still be able to ask about delivery, tracking and their order status.
    # Only explicitly closed sessions are blocked from receiving messages.
    if not allow_closed and session.get("status") not in {"active", "completed"}:
        raise ApiError("chat_session_closed", "Chat session is closed.", 409)

    expires_at = session.get("expiresAt")

    if expires_at and expires_at < datetime.now(timezone.utc):
        raise ApiError("chat_session_expired", "Chat session has expired.", 401)

    return snapshot, session


def get_public_chat_messages(database, session_id, provided_token, limit=10, before=None, since=None,
                             *, include_checkout=False):
    """Return one customer's own chat messages after token verification."""
    snapshot, _session = authorize_public_chat_session(
        database,
        session_id,
        provided_token,
        allow_closed=True,
    )
    checkout_view = {}
    if include_checkout:
        quote = stored_checkout_quote(_session)
        revision = None
        if quote:
            try:
                require_checkout_quote(_session, quote["revision"])
            except ApiError:
                pass  # Closed, unavailable or otherwise no longer authoritative.
            else:
                revision = quote["revision"]
        checkout_view["checkout"] = {
            "state": _session.get("state", "browsing"), "quoteRevision": revision,
            "basket": quote["cart"] if revision else None,
        }
    session_updated_at = _session.get("updatedAt")
    session_updated_iso = session_updated_at.isoformat() if session_updated_at else ""
    if since and session_updated_iso and since == session_updated_iso and not before:
        return {
            "messages": [],
            "nextCursor": None,
            "hasMore": False,
            "changed": False,
            "updatedAt": session_updated_iso,
            **checkout_view,
        }

    # Share bounded history paging and the existing Firestore fallback with the seller inbox.
    rows, has_more, cursor = _message_rows(snapshot.reference, limit=limit, before=before)
    return {
        "messages": rows,
        "nextCursor": cursor,
        "hasMore": has_more,
        "changed": True,
        "updatedAt": session_updated_iso,
        **checkout_view,
    }


# Stored history. The provider copy is filtered and capped separately.
CONVERSATION_MEMORY_TURNS = 12

# Long enough for a real question or a short answer. A full product answer is
# truncated rather than dropped: what it referred to survives, which is all the
# next turn needs.
CONVERSATION_MEMORY_CHARS = 400
AI_HISTORY_VERSION = 1


def remembered_turns(session):
    """Versioned rolling conversation turns, before making a provider copy."""
    # Older workers can append checkout details without the new per-turn marker.
    return [
        turn for turn in (session.get("recentTurns") or [])
        if turn.get("aiHistoryVersion") == AI_HISTORY_VERSION
    ][-CONVERSATION_MEMORY_TURNS:]


def save_chat_message(
    session_reference, role, message, metadata=None, session=None, session_updates=None,
    *, remember_for_ai=True,
):
    metadata = customer_catalogue(metadata or {})
    session_id = getattr(session_reference, "id", None) or "session"
    now_iso = datetime.now(timezone.utc).isoformat()
    msg_data = {
        "role": role,
        "message": message,
        "metadata": metadata or {},
        "createdAt": now_iso,
    }

    # Primary write to RTDB (WebSocket-backed, zero Firestore read/write cost)
    rtdb_ref = get_rtdb_reference(f"chatMessages/{session_id}")
    saved_to_rtdb = False
    if rtdb_ref is not None:
        try:
            rtdb_ref.push(msg_data)
            saved_to_rtdb = True
        except Exception as err:
            current_app.logger.warning("Failed to save chat message to RTDB: %s", err)

    # Fallback to Firestore subcollection only if RTDB write could not complete
    # shortcut: Outage messages stay in Firestore; add split-history recovery when approved.
    if not saved_to_rtdb:
        session_reference.collection("messages").document().set(
            {
                "role": role,
                "message": message,
                "metadata": metadata or {},
                "createdAt": firestore.SERVER_TIMESTAMP,
            },
        )

    # Keep a small conversation summary on the parent document. The seller
    # inbox can list chats without downloading every message in every session.
    session_changes = {
        "lastMessage": message,
        "lastMessageRole": role,
        "updatedAt": firestore.SERVER_TIMESTAMP,
    }

    # A rolling window of the conversation, kept on the session so a follow-up
    # can be answered without reading the whole message subcollection back on
    # every turn. Written as a whole list rather than appended: ArrayUnion
    # deduplicates, and a conversation is full of repeated turns - "skip",
    # "2", "yes" - which would silently vanish from the history.
    # Automated notices did not change AI memory before using this shared writer.
    if session is not None and remember_for_ai and not (metadata or {}).get("automated"):
        turns = remembered_turns(session)
        turns.append(
            {
                "role": role,
                "text": str(message or "")[:CONVERSATION_MEMORY_CHARS],
                "aiHistoryVersion": AI_HISTORY_VERSION,
            },
        )
        turns = turns[-CONVERSATION_MEMORY_TURNS:]
        # The in-memory session is read again later in the same request, so it
        # has to agree with what was just written.
        session["recentTurns"] = turns
        session_changes["recentTurns"] = turns
    if role == "customer":
        # A new customer message brings an inbox-hidden conversation back.
        session_changes["hiddenFromSellerInbox"] = False
        session_changes["unreadBySeller"] = firestore.Increment(1)
    # Keep automated delivery-review state and the conversation preview in one write.
    session_changes.update(session_updates or {})
    session_reference.set(session_changes, merge=True)

    # Signal activity after updating inbox visibility so the seller can see the reopened chat.
    business_id = (session or {}).get("businessId")
    if business_id:
        try:
            act_ref = get_rtdb_reference(f"businessChatActivity/{business_id}")
            if act_ref is not None:
                act_ref.set({
                    "lastUpdated": now_iso,
                    "sessionId": session_id,
                    "lastMessage": str(message or "")[:120],
                    "role": role,
                })
        except Exception:
            pass


def claim_public_chat_session(database, session_id, provided_token, customer_uid, customer_email="",
                              *, checkout_quote_revision=None):
    """Bind an authorized conversation and its current order to one customer."""
    if not customer_uid:
        raise ApiError("unauthorized", "You must be signed in to claim chats.", 401)

    def check_owner(owner_uid):
        if owner_uid not in (None, "", customer_uid):
            raise ApiError(
                "chat_session_owner_mismatch",
                "This chat belongs to another customer account.",
                403,
            )

    if not customer_email:
        # Verify access before an optional Firebase lookup, outside transaction retries.
        _, session = authorize_public_chat_session(
            database, session_id, provided_token, allow_closed=True,
        )
        check_owner(session.get("customerUid"))
        if checkout_quote_revision is not None:
            require_checkout_quote(session, checkout_quote_revision)
        try:
            user_record = firebase_auth.get_user(customer_uid)
            customer_email = (user_record.email or "").strip()
        except Exception:
            pass

    updates = {
        "customerUid": customer_uid,
        "updatedAt": firestore.SERVER_TIMESTAMP,
    }
    if customer_email:
        updates["customerEmail"] = customer_email

    @google_firestore.transactional
    def claim(transaction):
        # A retry must see the winning owner and the current token/expiry.
        snapshot, session = authorize_public_chat_session(
            database, session_id, provided_token, allow_closed=True, transaction=transaction,
        )
        check_owner(session.get("customerUid"))
        if checkout_quote_revision is not None:
            require_checkout_quote(session, checkout_quote_revision)
        business_id = session.get("businessId")
        order_id = session.get("orderId")
        order = None
        if business_id and order_id:
            order = (
                database.collection("businesses")
                .document(business_id)
                .collection("orders")
                .document(order_id)
                .get(transaction=transaction)
            )
            if order.exists:
                # Another authorized path may already have transferred the order.
                check_owner(order.to_dict().get("customerUid"))

        transaction.update(snapshot.reference, updates)
        if order is not None and order.exists:
            order_update = {"customerUid": customer_uid}
            if customer_email:
                order_update["customerEmail"] = customer_email
                order_update["customerSnapshot.email"] = customer_email
            transaction.update(order.reference, order_update)
            mark_cache_changed(database, business_id, "orders", transaction)
        return snapshot.reference

    reference = claim(database.transaction())
    # Publish only committed ownership, not a snapshot from a failed retry.
    realtime_access_service.sync_chat_access(reference.get())
    return {"sessionId": reference.id, "claimed": True}

def resume_public_chat_session(database, session_id, customer_uid, customer_email=""):
    """Resume an existing chat session owned by the authenticated customer and issue an active token."""
    if not customer_uid:
        raise ApiError("unauthorized", "You must be signed in to resume chats.", 401)

    snapshot = database.collection("publicChatSessions").document(session_id).get()
    if not snapshot.exists:
        raise ApiError("chat_session_not_found", "Chat session not found.", 404)

    session = snapshot.to_dict()
    if session.get("customerUid") != customer_uid:
        raise ApiError("forbidden", "You cannot access this chat session.", 403)

    if not customer_email and customer_uid:
        try:
            user_record = firebase_auth.get_user(customer_uid)
            customer_email = (user_record.email or "").strip()
        except Exception:
            pass

    session_token = secrets.token_urlsafe(32)
    # Renew the owned chat for the same 24-hour window used by new sessions.
    updates = {
        "tokenHash": token_hash(session_token),
        "status": "active",
        "expiresAt": datetime.now(timezone.utc) + timedelta(hours=24),
        "updatedAt": firestore.SERVER_TIMESTAMP,
    }
    if customer_email and not session.get("customerEmail"):
        updates["customerEmail"] = customer_email
    snapshot.reference.update(updates)

    # Restore metadata for existing chats before returning the refreshed session.
    realtime_access_service.sync_chat_access(snapshot.reference.get())
    return {
        "sessionId": snapshot.id,
        "sessionToken": session_token,
        "status": "active",
        "state": session.get("state", "browsing"),
        "cart": session.get("cart", []),
        "orderId": session.get("orderId"),
        "businessId": session.get("businessId"),
        "productId": session.get("productId"),
        "language": session.get("language", "en"),
        "sharedConversation": bool(session.get("sharedConversation")),
    }


def public_order_confirmation(order):
    """Return only the order fields that the customer is allowed to see."""
    # Keep internal risk flags and future private snapshot fields out of customer responses.
    public_customer, delivery_address = customer_order_contact(order)
    return {
        "id": order.get("id"),
        "orderNumber": order.get("orderNumber", ""),
        "items": [
            {
                "productId": item.get("productId"),
                "variantId": item.get("variantId"),
                "name": item.get("name", ""),
                "size": item.get("size", ""),
                "sku": item.get("sku", ""),
                "quantity": item.get("quantity", 0),
                "unitPriceMinor": item.get("unitPriceMinor", 0),
                "lineTotalMinor": item.get("lineTotalMinor", 0),
                "mediaUrl": item.get("mediaUrl", ""),
            }
            for item in order.get("items", [])
        ],
        "itemCount": order.get("itemCount", 0),
        "subtotalMinor": order.get("subtotalMinor", 0),
        "discountTotalMinor": order.get("discountTotalMinor", 0),
        "deliveryFeeMinor": order.get("deliveryFeeMinor", 0),
        "taxTotalMinor": order.get("taxTotalMinor", 0),
        "totalAmountMinor": order.get("totalAmountMinor", 0),
        "paidAmountMinor": order.get("paidAmountMinor", 0),
        "balanceAmountMinor": order.get("balanceAmountMinor", 0),
        "paymentMethod": order.get("paymentMethod", "cod"),
        "paymentPending": order.get("paymentPending", False),
        "paymentStatus": order.get("paymentStatus", "unpaid"),
        "bankDetails": bank_details_for_display(order.get("bankDetails")),
        "customerSnapshot": public_customer,
        "customerEmail": public_customer["email"],
        "customerName": public_customer["name"],
        "fulfilmentStatus": order.get("fulfilmentStatus", "needs-confirmation"),
        "deliveryAddress": delivery_address,
        "courier": order.get("courierSnapshot", {}),
        "waybillNumber": order.get("waybillNumber", ""),
        "createdAt": order.get("createdAt"),
    }


def _answer_chat_receipt_amount(database, session_reference, session, draft, message):
    locale = payment_reply_locale(stored=session.get("language", "en"), preferred=session.get("replyLocale"))
    language = coarse_language(locale)
    amount_minor = None
    skipped = normalized_phrase(message) in {"skip", "cancelreceipt"}
    if not skipped:
        try:
            amount_minor = parse_chat_transfer_amount(message)
        except ValueError:
            return {
                "message": receipt_chat_text("retry", locale),
                "state": session["state"],
                "language": language,
            }

    # The amount and receipt are private checkout data. Store them without invoking AI.
    report = finish_chat_receipt(database, session_reference, draft, amount_minor)
    save_chat_message(
        session_reference, "customer", message, {"paymentReport": report} if report else None,
        session=session, remember_for_ai=False,
    )
    reply = receipt_chat_text("reported" if report else "skipped", locale)
    save_chat_message(session_reference, "assistant", reply, remember_for_ai=False)
    return {"message": reply, "state": session["state"], "language": language}


# Reuse the same conservative identifier screen for all storefront channels.
# This is a local privacy guard, not a general-purpose PII detector.
_PRIVATE_CHAT_TEXT = re.compile(r"@|\bVD-[\w-]+|(?:\d[ +().-]*){8}", re.I)


def model_conversation_history(session):
    """Screen the full stored text before truncating the provider copy."""
    safe = []
    for turn in remembered_turns(session):
        role, text = turn.get("role"), turn.get("text")
        if (role not in {"customer", "assistant", "seller"} or not isinstance(text, str)
                or _PRIVATE_CHAT_TEXT.search(text) or is_legacy_private_payment_text(text)):
            continue
        # Do not copy arbitrary fields from a historical record into a prompt.
        safe.append({"role": role, "text": text[:200], "aiHistoryVersion": AI_HISTORY_VERSION})
    return safe[-6:]


def validate_checkout_button(session, payload):
    if "checkoutQuoteRevision" not in payload:
        return None
    revision = payload["checkoutQuoteRevision"]
    message = payload.get("message")
    if (session.get("channel") in META_CHAT_CHANNELS or not isinstance(message, str)
            or message.strip().casefold() not in {"confirm order", "change order"}):
        raise stale_checkout_quote()
    quote = require_checkout_quote(session, revision)
    if "cart" in payload and checkout_cart_key(normalize_chat_cart(payload["cart"])) != quote["cart"]:
        raise stale_checkout_quote()
    return revision


def _phone_check_snapshot_version(snapshot):
    serialize = getattr(getattr(snapshot, "update_time", None), "timestamp_pb", None)
    # Native Firestore timestamps can use either SDK class. Python datetime
    # equality ignores their sub-microsecond version precision.
    stamp = serialize() if callable(serialize) else None
    return (stamp.seconds, stamp.nanos) if isinstance(stamp, Timestamp) else None


def stop_pending_phone_check(database, session_id, provided_token, expected_number, expected_version):
    """Clear only the currently authorized pending check, not an order or quote."""
    @firestore.transactional
    def stop(transaction):
        snapshot, current = authorize_public_chat_session(database, session_id, provided_token, transaction=transaction)
        if current.get("state") != "verifying-order" or current.get("pendingOrderNumber") != expected_number:
            return "stale", snapshot.reference, current
        if current.get("aiPaused") or current.get("checkoutQuote") is not None or current.get("paymentReceiptDraft"):
            # A contradictory stored state is not permission to drop, restore,
            # or replace an outstanding checkout or receipt action.
            return "protected", snapshot.reference, current
        # A new phone check may have restarted for the very same number.
        # A transaction retry must not treat that as the observed pending check.
        if expected_version is None or _phone_check_snapshot_version(snapshot) != expected_version:
            return "changed", snapshot.reference, current
        changes = {"state": "browsing", "pendingOrderNumber": "", "orderVerificationAttempts": 0,
                   "orderVerificationLocale": ""}
        transaction.update(snapshot.reference, changes)
        return "stopped", snapshot.reference, {**current, **changes}

    return stop(database.transaction())


@isolated_reply_locale
def answer_public_message(database, session_id, provided_token, payload, *,
                          whatsapp_product_id=None, whatsapp_button=False, channel_stock_queue=False):
    session_snapshot, session = authorize_public_chat_session(
        database,
        session_id,
        provided_token,
    )

    checkout_revision = validate_checkout_button(session, payload)
    try:
        message = required_text(payload.get("message"), "Message", 2000)
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    stop_locale = stock_watch_stop_locale(message)
    if stop_locale and stop_locale != "en" and not (whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")):
        # A complete, localized opt-out is a stock control, not checkout or
        # receipt text. Keep the existing English and other routes intact.
        reference = session_snapshot.reference
        clear_stock_watch(reference)
        save_chat_message(reference, "customer", message, session=session, remember_for_ai=False)
        state = session.get("state", "browsing")
        if session.get("aiPaused"):
            notify_seller_attention(database, reference, session["businessId"], message, reason="ai-paused")
            return {"message": "", "action": "waiting-for-seller", "state": state, "aiPaused": True}
        reply = local_stock_watch_stop_ack(stop_locale)
        metadata = {"action": "conversation", "state": state, "language": coarse_language(stop_locale)}
        save_chat_message(reference, "assistant", reply, metadata, session=session, remember_for_ai=False)
        return {"message": reply, **metadata, "readOnlyMenu": True}

    if not (session.get("aiPaused") or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")):
        scope_request = parse_reply_request(message)
        scope_message = scope_request.question or message
        pending = session.get("pendingOrderNumber")
        if (session.get("state") == "verifying-order" and isinstance(pending, str)
                and ORDER_NUMBER_PATTERN.fullmatch(pending)
                and (phone_locale := pending_phone_opt_out_locale(scope_message))):
            kind, reference, current = stop_pending_phone_check(
                database, session_id, provided_token, pending, _phone_check_snapshot_version(session_snapshot),
            )
            locale = scope_request.locale or phone_locale
            reply = pending_phone_opt_out_text(kind, locale)
            metadata = {"action": "conversation", "state": current.get("state", "browsing"),
                        "language": coarse_language(locale)}
            save_chat_message(reference, "customer", message, session=current, remember_for_ai=False)
            save_chat_message(reference, "assistant", reply, metadata, session=current, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

        if linked_consent := linked_only_order_status_request(scope_message):
            state = session.get("state")
            checkout_draft = session.get("customerDraft")
            receipt = session.get("paymentReceiptDraft")
            active_checkout = state == "awaiting-confirmation" and (
                session.get("checkoutQuote") or
                isinstance(checkout_draft, dict) and checkout_draft.get("confirmedAmounts")
            )
            active_receipt = (state == "completed" and session.get("orderId") and isinstance(receipt, dict)
                              and receipt.get("orderId") == session["orderId"])
            can_read = (state in {"browsing", "completed"} and not receipt
                        and session.get("checkoutQuote") is None)
            if (session.get("status") in {"active", "completed"} and (can_read or active_checkout or active_receipt)
                    and "checkoutQuoteRevision" not in payload):
                detected_locale, order_number = linked_consent
                locale = scope_request.locale or detected_locale
                if can_read and (session.get("orderId") or session.get("orderIds")):
                    # This helper only checks order IDs authorized by this chat.
                    status_reply = linked_order_status_reply(
                        database, session_snapshot.reference, session, message, order_number, preferred=locale,
                    )
                    if status_reply is not None:
                        return {**status_reply, "readOnlyMenu": True}
                # A pending quote/receipt must not be replaced by verification
                # or an order summary. Keep its state and current controls.
                reply = unconfirmed_linked_order_text(locale)
                metadata = {"action": "conversation", "state": state, "language": coarse_language(locale)}
                save_chat_message(session_snapshot.reference, "customer", message, session=session, remember_for_ai=False)
                save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                                  session=session, remember_for_ai=False)
                return {"message": reply, **metadata, "readOnlyMenu": True}

        if requests_other_shoppers_order_data(scope_message):
            reply, locale = private_order_scope_text(scope_message, scope_request.locale,
                                                   session.get("replyLocale") or session.get("language", "en"))
            metadata = {"action": "conversation", "state": session.get("state", "browsing"),
                        "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", message, session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    receipt_draft = session.get("paymentReceiptDraft")
    receipt_amount_pending = bool(
        session.get("state") == "completed" and session.get("orderId") and isinstance(receipt_draft, dict)
        and receipt_draft.get("orderId") == session["orderId"]
    )
    # A receipt draft is private even when a delivery/status phrase selects
    # local order help instead of the receipt amount parser.
    private_payment_input = receipt_amount_pending or has_private_payment_value(message)
    # Explicit order changes already have local routing. The edit menu and
    # purchase-choice text may contain a volunteered name or contact detail.
    order_change_input = session.get("state") == "editing-order" or (
        session.get("state") == "choosing-order-merge"
        and (wants_to_merge_orders(message) or wants_separate_order(message))
    )
    # An exact checkout confirmation is local; even a transaction re-quote
    # must not send the shopper's calculated amounts for model translation.
    deterministic_confirmation = session.get("state") == "awaiting-confirmation" and confirms_chat_order(
        message, session.get("customerDraft") or {},
    )
    # Recognized payment choices are local purchase decisions, not shopping
    # history or language-detection input. Keep the authorized transcript.
    local_payment_choice = (session.get("state") == "choosing-payment"
                            and bool(payment_choice_from_message(message)))
    local_cancellation = session.get("state") == "confirming-cancel"
    if (not local_cancellation and not (session.get("aiPaused") or whatsapp_button or whatsapp_product_id
                                       or payload.get("overviewProductId")) and confirms_cancellation(message)):
        locale = cancellation_locale(message, session.get("replyLocale") or session.get("language", "en"))
        reply = cancellation_text("mismatch", locale)
        metadata = {"action": "conversation", "state": session.get("state", "browsing"), "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", message, session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session, remember_for_ai=False)
        return {"message": reply, **metadata, "readOnlyMenu": True}

    # Treat every spelling accepted by the order-reference parser, not just
    # the common VD- form, as private before any model/history boundary.
    verifying_input = session.get("state") == "verifying-order" or bool(ORDER_NUMBER_PATTERN.search(message))
    private_input = (private_payment_input or order_change_input or deterministic_confirmation
                     or local_payment_choice or local_cancellation or verifying_input
                     or bool(_PRIVATE_CHAT_TEXT.search(message)))
    if has_request_context():
        g.shopping_private_input = private_input

    if not (session.get("aiPaused") or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")):
        help_request = parse_reply_request(message)
        help_prompt = help_request.question or message
        quantity_help = checkout_quantity_help_locale(help_prompt)
        if detected_help_locale := (quantity_help or checkout_help_locale(help_prompt)):
            # A request to explain checkout is not permission to accept form
            # details, reconcile a submitted basket or advance a draft.
            help_locale = help_request.locale or detected_help_locale
            reply = (CHECKOUT_QUANTITY_HELP if quantity_help else CHECKOUT_HELP)[help_locale]
            language = "si" if help_locale == "si-Latn" else help_locale
            metadata = {"action": "conversation", "state": session.get("state", "browsing"), "language": language}
            save_chat_message(session_snapshot.reference, "customer", message, session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {**metadata, "message": reply, "cart": session.get("cart", []), "product": None, "products": [],
                    "readOnlyCheckoutHelp": True}

        if (session.get("state", "browsing") in {"browsing", "completed"}
                and not (private_input or receipt_draft or payload.get("productCode")
                         or session.get("checkoutQuote") is not None or checkout_revision is not None)
                and (notice_locale := pickup_confirmation_notice_locale(help_prompt))):
            # This question is about the meaning of two notifications, not
            # the individual order. Do not fetch readiness, open a seller
            # request, replace a signed menu, or admit the turn to AI history.
            locale = help_request.locale or notice_locale
            reply = pickup_confirmation_notice_reply(locale)
            metadata = {"action": "conversation", "state": session.get("state", "browsing"),
                        "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", message, session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    if (session.get("state") in {"completed", "browsing"} and session.get("orderId")
            and not (session.get("aiPaused") or receipt_amount_pending or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or payload.get("productCode") or is_cancel_order_request(message))):
        total_request = parse_reply_request(message)
        # While browsing, allow only the explicit currency-qualified form to
        # reach a prior linked order before the legacy cart/order-start logic.
        if recorded_total := linked_order_total_reply_request(
            total_request.question or message,
            allow_unqualified=session.get("state") == "completed",
        ):
            locale, historical, currency_supported = recorded_total
            return linked_order_payment_reply(
                database, session_snapshot.reference, session, message,
                total_read=(total_request.locale or locale, historical, currency_supported),
            )

    if (session.get("state") == "completed" and session.get("orderId") and not session.get("aiPaused")
            and not (whatsapp_button or whatsapp_product_id or is_cancel_order_request(message))):
        payment_request = parse_reply_request(message)
        payment_question = payment_request.question or message
        if (not (payload.get("overviewProductId") or payload.get("productCode"))
                and (receipt_locale := own_receipt_review_locale(payment_question))):
            locale = payment_request.locale or receipt_locale
            review = own_receipt_review_state(database, session_snapshot.reference, session,
                                              receipt_amount_pending=receipt_amount_pending)
            reply = own_receipt_review_reply(locale, review)
            metadata = {"action": "show-order-info", "language": coarse_language(locale), "state": session["state"]}
            save_chat_message(session_snapshot.reference, "customer", message, session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session, remember_for_ai=False)
            # A receipt-review read changes neither the basket nor the current
            # controls. Its status payload does not need to disclose the basket.
            return {**metadata, "message": reply, "readOnlyMenu": True}
        # Keep the existing amount and non-receipt verification behavior.
        if not (receipt_amount_pending or payload.get("overviewProductId")):
            if not payload.get("productCode") and (detected := order_payment_method_locale(payment_question)):
                return linked_order_payment_reply(
                    database, session_snapshot.reference, session, message,
                    method_locale=payment_request.locale or detected,
                )
            if detected := payment_verification_locale(payment_question):
                return linked_order_payment_reply(
                    database, session_snapshot.reference, session, message,
                    verification_locale=payment_request.locale or detected,
                )
        if asks_order_payment_status(message):
            return linked_order_payment_reply(database, session_snapshot.reference, session, message)

    if (session.get("state") == "completed" and session.get("orderId") and not session.get("aiPaused")
            and not (whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or is_cancel_order_request(message) or is_explicit_new_order_request(message))):
        status_request = parse_reply_request(message)
        question = status_request.question or message
        if not payload.get("productCode") and (waybill_status := linked_waybill_status_request(question)):
            detected_locale, code = waybill_status
            locale = status_request.locale or detected_locale
            reply = linked_waybill_status_text(database, session, code, locale)
            metadata = {"action": "show-order-info", "state": session["state"], "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", message, session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session, remember_for_ai=False)
            return {**metadata, "message": reply, "cart": session.get("cart", []), "product": None, "products": [],
                    "readOnlyMenu": True}
        named_only = ORDER_NUMBER_PATTERN.fullmatch(question.strip().rstrip(".?!？"))
        delivery_read = linked_delivery_status_question(question)
        linked_status = delivery_read or named_only or is_linked_status_question(
            question, named=bool(ORDER_NUMBER_PATTERN.search(question)),
        )
        if (linked_status and (not receipt_amount_pending or delivery_read or is_order_enquiry(question))
                and not bank_transfer_question(question)):
            status_reply = linked_order_status_reply(
                database, session_snapshot.reference, session, message, question, preferred=status_request.locale,
                delivery_read=delivery_read,
            )
            if status_reply is not None:
                if delivery_read and receipt_amount_pending:
                    # Keep an in-progress receipt's signed channel controls.
                    return {**status_reply, "readOnlyMenu": True}
                return status_reply
            # Do not give unlinked identifiers to the model on the route to phone verification.
            private_input = True
            if has_request_context():
                g.shopping_private_input = True

    if receipt_amount_pending and not is_cancel_order_request(message) and not is_order_enquiry(message):
        return _answer_chat_receipt_amount(database, session_snapshot.reference, session, receipt_draft, message)

    # Captured before this message joins the window: the model is given the
    # turns BEFORE the one it is answering, and the current message separately.
    # Including it twice makes the prompt read as though it was asked twice.
    current_state = session.get("state", "browsing")
    private_reply = current_state in PRIVATE_REPLY_STATES or current_state.startswith("editing-draft-")
    original_message = message
    if not whatsapp_button and current_state in {"browsing", "clarifying-scope", "completed", "quoting-district"}:
        reply_request = parse_reply_request(message)
        if reply_request.locale:
            set_turn_reply_locale(reply_request.locale)
            if reply_request.question:
                message = reply_request.question
    if (current_state == "browsing" and session.get("status") == "active"
            and not (session.get("aiPaused") or session.get("orderId") or session.get("orderIds")
                     or session.get("cart") or payload.get("cart") or session.get("customerDraft")
                     or session.get("pendingOrderNumber") or session.get("orderVerificationAttempts")
                     or session.get("pendingCancelOrderId") or session.get("pendingVariantId")
                     or receipt_draft or private_input or private_reply or whatsapp_button
                     or whatsapp_product_id or payload.get("overviewProductId") or payload.get("productCode"))
            and session.get("checkoutQuote") is None and checkout_revision is None
            and (payment_locale := preorder_payment_comparison_locale(message))):
        # This is a seller-policy read, never a choice of payment or a private
        # bank instruction. Keep the buyer's existing channel controls intact.
        policy = None
        try:
            catalog = session_catalog(database, session)
            shop = catalog["business"]
            status = catalog.get("_hoursAuthority", {}).get("status", shop.get("status", "active"))
            answers = shop.get("storefrontPolicyAnswers")
            if status == "active" and isinstance(answers, dict):
                policy = answers.get("paymentMethods")
        except ApiError as error:
            if error.status_code not in {404, 409}:
                raise
        except (GoogleAPICallError, RetryError):
            pass
        locale = turn_reply_locale() or payment_locale
        reply = preorder_payment_comparison_reply(policy, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") == "active"
            and not (session.get("aiPaused") or session.get("orderId") or session.get("orderIds")
                     or session.get("cart") or payload.get("cart") or session.get("customerDraft")
                     or session.get("pendingOrderNumber") or session.get("orderVerificationAttempts")
                     or session.get("pendingCancelOrderId") or session.get("pendingVariantId")
                     or receipt_draft or private_input or private_reply or whatsapp_button
                     or whatsapp_product_id or payload.get("overviewProductId") or payload.get("productCode"))
            and session.get("checkoutQuote") is None and checkout_revision is None
            and (coverage := district_coverage_request(message))):
        # Coverage is a seller policy read, not a fee or delivery-address edit.
        district, asked_locale = coverage
        locale = turn_reply_locale() or asked_locale
        reply = public_district_coverage_reply(database, session["businessId"], district, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") == "active"
            and not (session.get("aiPaused") or session.get("orderId") or session.get("orderIds")
                     or session.get("cart") or payload.get("cart") or session.get("customerDraft")
                     or session.get("pendingOrderNumber") or session.get("orderVerificationAttempts")
                     or session.get("pendingCancelOrderId") or session.get("pendingVariantId")
                     or session.get("selectedProductId") or session.get("productId")
                     or receipt_draft or private_input or private_reply or whatsapp_button
                     or whatsapp_product_id or payload.get("overviewProductId") or payload.get("productCode"))
            and session.get("checkoutQuote") is None and checkout_revision is None
            and (eta := district_eta_request(message))):
        # A public timing fact is not a courier quote or a new saved address.
        district, asked_locale = eta
        locale = turn_reply_locale() or asked_locale
        reply = public_district_eta_reply(database, session["businessId"], district, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state in {"browsing", "clarifying-scope", "quoting-district", "completed"}
            and not (session.get("aiPaused") or private_input or private_reply or whatsapp_button
                     or whatsapp_product_id or payload.get("overviewProductId") or payload.get("productCode"))):
        if contact := seller_contact_information_request(message):
            # The customer asked how to reach the seller, not about their
            # order and not for us to send a notification or arrange a call.
            published = (database.collection("businesses").document(session["businessId"])
                         .get(field_paths=("status", "publicPhone", "publicEmail")))
            fields = published.to_dict() if published.exists else {}
            locale = turn_reply_locale() or contact[0]
            reply = seller_contact_information_reply(locale, contact[1], fields if fields.get("status") == "active" else {})
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message,
                              session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    parcel_estimate = None
    if (current_state in {"browsing", "quoting-district"} and session.get("status") != "completed"
            and not (private_reply or private_input or session.get("orderId") or
                     payload.get("overviewProductId") or whatsapp_button or whatsapp_product_id or
                     is_cancel_order_request(message))):
        parcel_estimate = parcel_estimate_request(message)
    if (current_state in {"browsing", "clarifying-scope", "quoting-district", "completed"}
            and not (session.get("aiPaused") or private_input or private_reply or whatsapp_button
                     or whatsapp_product_id or payload.get("overviewProductId") or parcel_estimate
                     or order_number_in_message(message))):
        if (watch_topic := stock_watch_advice_topic(message)) and (
            watch_topic == "stop" or not is_cancel_order_request(message)
        ):
            # Do not enter the offer/consent path or consume an existing watch.
            # This reply doesn't load products, change an order or call a provider.
            locale = turn_reply_locale() or stock_watch_advice_locale(
                message, session.get("replyLocale") or session.get("language", "en")
            )
            reply = stock_watch_advice_text(watch_topic, locale)
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message,
                              session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or parcel_estimate or receipt_draft
                     or session.get("orderId") or session.get("orderIds") or order_number_in_message(message)
                     or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or payload.get("productCode") or explicit_payment_purchase(message)
                     or is_cancel_order_request(message)) and (count_locale := stock_count_locale(message))):
        # Count questions do not need the catalogue, offer state or model.
        locale = turn_reply_locale() or count_locale
        reply = stock_count_reply(locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message, session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session, remember_for_ai=False)
        return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or parcel_estimate or receipt_draft
                     or session.get("orderId") or session.get("orderIds") or order_number_in_message(message)
                     or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or explicit_payment_purchase(message) or is_cancel_order_request(message))
            and (rental_hold := rental_quote_hold_question(message))):
        detected, implicit = rental_hold
        faq = session_catalog(database, session)["business"].get("storefrontFaq")
        locale = turn_reply_locale() or detected
        reply = public_rental_quote_reply(faq, implicit=implicit, locale=locale)
        if reply is not None:
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message,
                              session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or parcel_estimate or receipt_draft
                     or session.get("orderId") or session.get("orderIds") or order_number_in_message(message)
                     or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or explicit_payment_purchase(message) or is_cancel_order_request(message))
            and (detected := maintenance_scope_question(message))):
        source = (database.collection("businesses").document(session["businessId"])
                  .get(field_paths=("status", "storefrontFaq")))
        published = (source.to_dict() or {}) if source.exists else {}
        faq = published.get("storefrontFaq") if published.get("status") == "active" else None
        locale = turn_reply_locale() or detected
        reply = maintenance_scope_reply(faq, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or parcel_estimate or receipt_draft
                     or session.get("orderId") or session.get("orderIds") or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or payload.get("productCode")
                     or explicit_payment_purchase(message) or is_cancel_order_request(message))
            and shipping_transport_ask(message)):
        shop = session_catalog(database, session)
        named = exact_product_mentions(message, shop["products"])
        if len(named) == 1:
            policy = (shop["business"].get("storefrontPolicyAnswers") or {}).get("deliveryAreas")
            locale = shipping_transport_locale(message, turn_reply_locale())
            reply = shipping_transport_reply(policy, named[0]["name"], locale)
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message,
                              session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    is_meta_chat = session.get("channel") in META_CHAT_CHANNELS
    transfer_question = bank_transfer_question(message)
    existing_order_number = order_number_in_message(message)
    cash_collection = (pre_order_cash_collection_topics(message)
                       if current_state in {"browsing", "clarifying-scope", "quoting-district"}
                       and session.get("status") != "completed"
                       and not (transfer_question or existing_order_number or private_input or private_reply
                                or parcel_estimate or receipt_draft or session.get("orderId") or session.get("orderIds")
                                or payload.get("productCode")) else frozenset())
    policy_question = not existing_order_number and (
        bool(cash_collection) or is_payment_methods_question(message)
        or match_store_policy_question(message.casefold()) == "paymentMethods"
    )
    pickup_kind = (pickup_request_kind(
                       message,
                       # The colloquial counter form is public feasibility only.
                       allow_counter_collection=not (private_input or private_reply or existing_order_number
                                                     or session.get("orderId") or session.get("orderIds")),
                   )
                   if current_state in {"browsing", "quoting-district", "clarifying-scope", "completed"}
                   and not (session.get("aiPaused") or whatsapp_button or whatsapp_product_id
                            or payload.get("overviewProductId") or is_cancel_order_request(message))
                   else None)
    if (current_state in {"browsing", "clarifying-scope", "quoting-district"}
            and session.get("status") != "completed" and pickup_kind not in {"action", "ready", "carrier"}
            and not (session.get("aiPaused") or transfer_question or policy_question or private_input or private_reply
                     or existing_order_number or receipt_draft or parcel_estimate or session.get("orderId")
                     or session.get("orderIds") or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or payload.get("productCode")
                     or is_cancel_order_request(message))
            and (branch_axes := branch_pickup_question(message))):
        # Ask about the named public branch only. Do not show the shop's
        # general map/address or load anything from a customer's order.
        terms = (session_catalog(database, session)["business"].get("storefrontPolicyAnswers") or {}).get("openingHours")
        locale = turn_reply_locale() or branch_pickup_locale(
            message, session.get("replyLocale") or session.get("language", "en"),
        )
        reply = branch_pickup_reply(message, branch_axes, terms, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and pickup_kind not in {"action", "ready", "carrier"}
            and not (session.get("aiPaused") or private_input or private_reply or existing_order_number
                     or session.get("orderId") or session.get("orderIds") or receipt_draft or parcel_estimate
                     or transfer_question or policy_question or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or payload.get("productCode")
                     or is_cancel_order_request(message))
            and (pickup_policy := pickup_revalidation_question(message))):
        detected, topic, implicit = pickup_policy
        terms = (session_catalog(database, session)["business"].get("storefrontPolicyAnswers") or {}).get("openingHours")
        locale = turn_reply_locale() or detected
        reply = public_pickup_revalidation_reply(terms, topic, implicit=implicit, locale=locale)
        if reply is not None:
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message,
                              session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    if pickup_kind and (pickup_kind != "information" or not (transfer_question or policy_question)):
        # The counter is sometimes just the setting for a payment-policy
        # question. Keep that on its established, separate read-only route.
        # Short-circuit before classifier, translation, cart processing and
        # courier routing. Read only the store's own public facts, not the
        # customer's order, address, location history or pickup readiness.
        location = None
        note = ""
        if pickup_kind == "information":
            shop = session_catalog(database, session)["business"]
            location = shop.get("storeLocation")
            note = published_pickup_note(shop.get("storefrontPolicyAnswers") or {}, shop.get("storefrontFaq"))
        stored_locale = session.get("replyLocale")
        if stored_locale not in {"en", "si", "si-Latn", "ta"}:
            stored_locale = session.get("language", "en")
        locale = turn_reply_locale() or pickup_reply_locale(message, stored_locale)
        reply = pickup_feasibility_text(pickup_kind, locale, location, note)
        action = "show-store-location" if pickup_kind == "information" else "conversation"
        metadata = {"action": action, "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") == "active"
            and not (session.get("aiPaused") or session.get("orderId") or session.get("orderIds")
                     or receipt_draft or private_input or private_reply or existing_order_number
                     or transfer_question or policy_question or parcel_estimate or whatsapp_button
                     or whatsapp_product_id or payload.get("overviewProductId") or payload.get("productCode"))
            and session.get("checkoutQuote") is None and "checkoutQuoteRevision" not in payload
            and (hours_locale := ordinary_shop_hours_locale(message))):
        stored = session.get("replyLocale")
        locale = turn_reply_locale() or (
            stored if hours_locale == "en" and stored in {"en", "si", "si-Latn", "ta"} else hours_locale
        )
        reply = public_shop_hours_reply(database, session["businessId"], locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") == "active"
            and not (session.get("aiPaused") or session.get("orderId") or session.get("orderIds")
                     or session.get("pendingOrderNumber") or session.get("pendingCancelOrderId")
                     or receipt_draft or private_input or private_reply or existing_order_number
                     or transfer_question or policy_question or parcel_estimate or whatsapp_button
                     or whatsapp_product_id or payload.get("overviewProductId") or payload.get("productCode"))
            and session.get("checkoutQuote") is None and "checkoutQuoteRevision" not in payload
            and (current_hours := current_shop_hours_request(message))):
        question_locale, scope = current_hours
        stored = session.get("replyLocale")
        locale = turn_reply_locale() or (
            stored if question_locale == "en" and stored in {"en", "si", "si-Latn", "ta"} else question_locale
        )
        if scope == "sunday":
            try:
                catalog = session_catalog(database, session)
                shop = {**catalog["business"], **catalog.get("_hoursAuthority", {})}
            except ApiError as error:
                if error.status_code not in {404, 409}:
                    raise
                shop = None
            except (GoogleAPICallError, RetryError):
                shop = None
            reply = recurring_sunday_hours_reply(shop, locale)
        else:
            reply = current_shop_hours_reply(scope, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    payment_purchase = (transfer_question or policy_question) and explicit_payment_purchase(message)
    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or session.get("orderId") or session.get("orderIds") or receipt_draft
                     or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or private_input or private_reply or existing_order_number or payment_purchase or parcel_estimate
                     or is_cancel_order_request(message) or is_warranty_courier_refund_question(message))):
        if topic := refund_policy_topic(message):
            # This is the seller's general rule, not an individual refund status
            # or payment/return action. Keep the original turn out of model history.
            business = session_catalog(database, session)["business"]
            terms = (business.get("storefrontPolicyAnswers") or {}).get("returns")
            locale = turn_reply_locale() or refund_policy_language(
                message, session.get("replyLocale") or session.get("language", "en"),
            )
            reply = refund_policy_reply(terms, topic, locale)
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message,
                              session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "product": None, "products": [], "readOnlyMenu": True}

    if (current_state in {"browsing", "clarifying-scope", "quoting-district", "completed"}
            and (transfer_question or policy_question) and not payment_purchase
            and not (session.get("aiPaused") or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or is_cancel_order_request(message))):
        # Browsing payment help only reads the public seller terms. Do not read a
        # private account record, adopt a cart/draft or add this turn to AI history.
        public_policy = safe_public_payment_policy(
            (session_catalog(database, session)["business"].get("storefrontPolicyAnswers") or {}).get("paymentMethods")
        )
        locale = payment_reply_locale(message, stored=session.get("replyLocale") or session.get("language", "en"),
                                      preferred=turn_reply_locale())
        confirmed_order = current_state == "completed" and bool(session.get("orderId"))
        if confirmed_order and transfer_question and not policy_question:
            reply = details_after_checkout(locale, private_link=is_meta_chat, confirmed_order=True)
        elif cash_collection:
            reply = cash_collection_reply(cash_collection, public_policy, locale, conversation_text("payment-policy", locale))
        elif public_policy and not existing_order_number:
            reply = f"{conversation_text('payment-policy', locale)}\n\n{public_policy}"
        elif policy_question:
            reply = conversation_text("payment-policy-unknown", locale)
        else:
            reply = details_after_checkout(locale, private_link=is_meta_chat)
        action = "show-bank-details" if transfer_question and not policy_question else "conversation"
        metadata = {"action": action, "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message,
                          session=session, remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False,
                          session_updates=None if cash_collection else {"replyLocale": locale})
        output = {"message": reply, **metadata}
        # Published payment information (or local uncertainty about it) does not
        # replace an existing channel shopping menu. Leave bank guidance and
        # occupied, linked or actionable turns on their established paths.
        public_browsing_policy = (
            is_meta_chat and policy_question and action == "conversation"
            and current_state == "browsing" and session.get("status") == "active"
            and session.get("checkoutQuote") is None and checkout_revision is None
            and not (session.get("orderId") or session.get("orderIds")
                     or session.get("cart") or payload.get("cart") or session.get("customerDraft")
                     or session.get("pendingOrderNumber") or session.get("orderVerificationAttempts")
                     or session.get("pendingCancelOrderId") or session.get("pendingVariantId")
                     or receipt_draft or private_input or private_reply or existing_order_number
                     or parcel_estimate or pickup_kind or payload.get("productCode"))
        )
        if cash_collection or is_cod_collection_question(message) or public_browsing_policy:
            output["readOnlyMenu"] = True
        return output

    if (current_state in {"browsing", "clarifying-scope", "quoting-district"}
            and session.get("status") != "completed"
            and not (session.get("aiPaused") or session.get("orderId") or existing_order_number
                     or private_reply or private_input or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or explicit_payment_purchase(message)
                     or is_cancel_order_request(message))
            and (delivery_policy := delivery_policy_request(message))):
        # A published policy is not a quote or an authorization to change the
        # delivery draft. Use only this seller's typed public timing field.
        published = (session_catalog(database, session)["business"].get("storefrontPolicyAnswers") or {}).get(
            "deliveryTime"
        )
        locale = delivery_policy_locale(message, preferred=turn_reply_locale(),
                                       stored=session.get("replyLocale") or session.get("language", "en"))
        if (reply := delivery_policy_reply(delivery_policy, published, locale)) is not None:
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message,
                              session=session, remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "completed" and session.get("orderId")
            and not (session.get("aiPaused") or receipt_draft or private_input or private_reply
                     or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or existing_order_number or payment_purchase or is_cancel_order_request(message)
                     or is_explicit_new_order_request(message))):
        if public_question := linked_public_policy_question(message):
            delivery = delivery_policy_request(public_question)
            refund = refund_policy_topic(public_question)
            if bool(delivery) != bool(refund) and (not delivery or "fee" not in delivery.topics):
                # Read only the current merchant's published policy, not the
                # record of the order that happens to be linked to this chat.
                published = (session_catalog(database, session)["business"].get("storefrontPolicyAnswers") or {})
                preferred = turn_reply_locale()
                stored = session.get("replyLocale") or session.get("language", "en")
                if refund:
                    locale = preferred or refund_policy_language(public_question, stored)
                    reply = refund_policy_reply(published.get("returns"), refund, locale)
                else:
                    locale = delivery_policy_locale(public_question, preferred=preferred, stored=stored)
                    reply = delivery_policy_reply(delivery, published.get("deliveryTime"), locale)
                if reply is not None:
                    metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
                    save_chat_message(session_snapshot.reference, "customer", original_message,
                                      session=session, remember_for_ai=False)
                    save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                                      session=session, remember_for_ai=False)
                    return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed" and not (
            session.get("aiPaused") or session.get("orderId") or session.get("orderIds") or session.get("productId")
            or private_input or private_reply or receipt_draft or parcel_estimate or existing_order_number
            or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
            or payload.get("productCode") or is_cancel_order_request(message))):
        if price_direction := shown_price_direction(message):
            # Do not let rank take over the explicit foreign/currency basis
            # or other specially scoped money question in the next route.
            price_scope = item_money_question(message)
            if price_scope is None or price_scope.kind == "unit":
                price_catalogue = session_catalog(database, session)
                items = price_catalogue["products"]
                categories = named_price_categories(message, items)
                # This scope is only the current seller's already-shown list,
                # never a comparison involving one explicitly named product.
                if not exact_product_mentions(message, items) and has_current_rank_only(message, categories):
                    locale = turn_reply_locale() or shown_price_locale(
                        message, session.get("replyLocale") or session.get("language", "en"),
                    )
                    reply, ranked = shown_price_reply(
                        price_direction, session.get("lastShownProductIds"), items, price_catalogue["business"],
                        locale, categories, expected_count=rank_member_count(message, categories),
                    )
                    metadata = {"action": "product-answer" if ranked else "conversation",
                                "state": current_state, "language": coarse_language(locale)}
                    save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                      remember_for_ai=False)
                    save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                                      remember_for_ai=False)
                    return {**metadata, "message": reply, "readOnlyMenu": True}

    # A confirmed unit of length is not a whole-product sales quantity. Keep
    # even an unlisted named fabric out of the ordinary item-money route.

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))
            and (material_question := public_linear_material_question(message))):
        material_catalogue = session_catalog(database, session)
        listing = material_question.listing(material_catalogue["products"])
        quote = published_linear_material_quote(listing, material_catalogue["business"], material_question)
        locale = turn_reply_locale() or material_question.locale
        reply = public_linear_material_reply(material_question, quote, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                          remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                          remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    money_catalog = None
    if (current_state == "browsing" and not (
            session.get("aiPaused") or session.get("orderId") or receipt_draft or parcel_estimate
            or private_input or private_reply or existing_order_number or payment_purchase
            or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
            or payload.get("productCode") or is_cancel_order_request(message))):
        money_request = (item_money_question(message) if session.get("status") != "completed"
                         and not session.get("orderIds") else None)
        item_scope = money_request and money_request.kind in {"unit", "foreign-unit", "currency"}
        currency_scope = money_request and money_request.kind in {"foreign-unit", "currency", "exchange"}
        if option_request := variant_request(money_request.wording if item_scope else message):
            option_scope = money_catalog = session_catalog(database, session)
            option_catalogue = option_scope["products"]
            named = exact_product_mentions(message, option_catalogue)
            if (option_request.shared_price_stock and not named and len(option_request.all_skus) == 2
                    and not set(option_request.all_skus).intersection(option_request.excluded_skus)):
                named = matching_variant_sku_pair(option_catalogue, option_request.all_skus)
            elif option_request.sku and not named and not option_request.pair_expected:
                named = matching_variant_sku(option_catalogue, option_request.sku)
            locale = turn_reply_locale() or variant_choice_locale(
                message, session.get("replyLocale") or session.get("language", "en"),
            )
            choice = None
            if len(named) == 1:
                currency = catalogue_price_currency(option_scope["business"], named[0])
                choice = variant_choice_reply(named[0], option_request, locale,
                                              currency=None if currency_scope else currency,
                                              include_unknown_price=not currency_scope)
            if choice is None and option_request.excluded_skus:
                choice = variant_identity_prompt(locale), True
            elif choice is None and option_request.shared_price_stock and len(named) != 1:
                choice = variant_listing_prompt(locale), True
            if choice:
                reply, clarification = choice
                if currency_scope and not clarification:
                    reply += "\n" + item_money_reply(money_request, option_scope["business"], named[0], locale)
                action = "conversation" if clarification else "product-answer"
                metadata = {"action": action, "state": current_state, "language": coarse_language(locale)}
                save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                  remember_for_ai=False)
                save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                                  remember_for_ai=False)
                return {**metadata, "message": reply, "readOnlyMenu": True}
        if money_request:
            money_catalog = money_catalog or session_catalog(database, session)
            named = exact_product_mentions(message, money_catalog["products"])
            # An unnamed product is not a missing subject when the shopper
            # asked the established category/shortlist budget filter.
            budget_scope = not named and money_request.kind == "unit" and local_budget_question(
                message, catalogue_categories(money_catalog["products"]),
            )
            # An explicit shipping-excluded LKR question about a current/raw
            # shortlist slot or a split printed model has an existing grounded
            # owner. Let it resolve or clarify before asking for a product.
            # Foreign price requests never enter that LKR quote path.
            legacy_item = item_quote_question(message) if not named and money_request.kind == "unit" else None
            bound_item_scope = legacy_item and (
                shortlist_question(message) or split_name_reference(legacy_item.wording, money_catalog["products"])
            )
            if len(named) <= 1 and not (budget_scope or bound_item_scope):
                locale = (turn_reply_locale() or money_request.locale or session.get("replyLocale")
                          or session.get("language", "en"))
                reply = item_money_reply(money_request, money_catalog["business"], named[0] if named else None, locale)
                if reply is not None:
                    metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
                    save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                      remember_for_ai=False)
                    save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                                      remember_for_ai=False)
                    return {**metadata, "message": reply, "readOnlyMenu": True}
    whatsapp_webhook = is_meta_chat and has_request_context() and getattr(g, "whatsapp_pilot", False)
    shopping_ai_enabled = whatsapp_webhook and (
        session.get("channel") == "messenger" or current_app.config.get("WHATSAPP_SHOPPING_AI_ENABLED", True)
    )
    whatsapp_shopping = False
    if has_request_context():
        g.shopping_context = None
        g.shopping_vectors = None
    if whatsapp_webhook:
        # Restrict provider calls to public shopping and screen common contact/order identifiers.
        whatsapp_shopping = (
            shopping_ai_enabled
            and current_state in {"browsing", "clarifying-scope"}
            and not (is_order_enquiry(message) and (session.get("orderId") or re.search(r"\b(?:my order|track|tracking|waybill)\b", message, re.I)))
            and not is_cancel_order_request(message)
            and not private_input
        )
        g.whatsapp_shopping = whatsapp_shopping
        g.whatsapp_ai_deadline = monotonic() + 18 if shopping_ai_enabled else None
    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))):
        if box_request := single_box_request(message):
            box_catalogue = session_catalog(database, session)["products"]
            target_id = box_listing_reference(
                message, exact_product_mentions(message, box_catalogue),
                session.get("selectedProductId") or session.get("productId"),
                session.get("detailProductId"), session.get("lastShownProductIds"),
            )
            item = next((row for row in box_catalogue if row["id"] == target_id), None)
            locale = turn_reply_locale() or variant_choice_locale(
                message, session.get("replyLocale") or session.get("language", "en"),
            )
            if item is None:
                reply = box_listing_unknown(locale)
            else:
                reply = single_box_reply(item, box_request, locale, lambda text: any(
                    row["id"] != item["id"] for row in exact_product_mentions(text, box_catalogue)
                ))
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {**metadata, "message": reply, "readOnlyMenu": True}

        if pair_box := paired_box_request(message):
            # session_catalog uses the complete active public catalogue, not
            # a paginated view of only some of the seller's listing cards.
            pair_catalogue = session_catalog(database, session)["products"]
            pair_items = paired_box_targets(
                pair_box, pair_catalogue, session.get("lastShownProductIds"), full_public_catalogue=True,
            )
            pair_box_locale = turn_reply_locale() or pair_box.locale
            if pair_box_reply := paired_box_reply(pair_items, pair_box, pair_box_locale, lambda line, item_id: any(
                item["id"] != item_id for item in exact_product_mentions(line, pair_catalogue)
            )):
                metadata = {"action": "conversation", "state": current_state, "language": coarse_language(pair_box_locale)}
                save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                  remember_for_ai=False)
                save_chat_message(session_snapshot.reference, "assistant", pair_box_reply, metadata, session=session,
                                  remember_for_ai=False)
                return {**metadata, "message": pair_box_reply, "readOnlyMenu": True}

        if socket_request := physical_port_request(message):
            socket_catalogue = session_catalog(database, session)["products"]
            socket_locale = turn_reply_locale() or socket_request.locale
            if socket_reply := physical_port_reply(socket_request, socket_catalogue, socket_locale, lambda line, item_id: any(
                item["id"] != item_id for item in exact_product_mentions(line, socket_catalogue)
            )):
                metadata = {"action": "conversation", "state": current_state, "language": coarse_language(socket_locale)}
                save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                  remember_for_ai=False)
                save_chat_message(session_snapshot.reference, "assistant", socket_reply, metadata, session=session,
                                  remember_for_ai=False)
                return {**metadata, "message": socket_reply, "readOnlyMenu": True}

    if (current_state in {"browsing", "clarifying-scope", "quoting-district"}
            and session.get("status") != "completed"
            and not (private_input or private_reply or session.get("aiPaused") or session.get("orderId")
                     or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or existing_order_number or parcel_estimate or explicit_payment_purchase(message)
                     or is_cancel_order_request(message))
            and voucher_minimum_question(message)):
        shop = session_catalog(database, session)["business"]
        terms = published_minimum(shop.get("storefrontFaq"), shop.get("currency", "LKR"))
        if terms:
            locale = voucher_reply_locale(message, session.get("replyLocale") or session.get("language", "en"),
                                         turn_reply_locale())
            if reply := voucher_minimum_reply(terms, message, locale):
                # Save the ordinary transcript and inbox preview, not shopping
                # memory, cart, draft, or a quote computed from buyer figures.
                metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
                save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                  remember_for_ai=False)
                save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                                  remember_for_ai=False)
                return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))):
        if device_request := device_question(message):
            device_catalogue = session_catalog(database, session)["products"]
            named = exact_product_mentions(message, device_catalogue)
            binding = [(product, device_model_reference(message, product)) for product in named]
            named_devices = [product for product, (positive, _) in binding if positive]
            excluded_devices = {product["id"] for product, (_, denied) in binding if denied}
            locale = turn_reply_locale() or device_locale(
                message, session.get("replyLocale") or session.get("language", "en"),
            )
            target = None
            slot_unknown = device_request.ambiguous_slot
            if device_request.slot is not None and not slot_unknown:
                raw_ids = session.get("lastShownProductIds") or []
                # Removed items retain their original raw slot. A previous
                # selection or a compacted list cannot stand in for it.
                index = device_request.slot
                matches = products_by_ids(device_catalogue, raw_ids[index:index + 1]) if isinstance(raw_ids, list) else []
                if (matches and matches[0]["id"] not in excluded_devices
                        and (not named_devices or len(named_devices) == 1 and named_devices[0]["id"] == matches[0]["id"])):
                    target = matches[0]
                else:
                    slot_unknown = True
            elif not slot_unknown and len(named_devices) == 1:
                target = named_devices[0]
            ambiguous_model = not target and bool(excluded_devices or len(named_devices) > 1)
            if target or slot_unknown or ambiguous_model:
                if target:
                    reply = device_reply(target, device_request, locale, lambda line: any(
                        product["id"] != target["id"] for product in exact_product_mentions(line, device_catalogue)
                    ))
                else:
                    reply = device_slot_unknown(locale) if slot_unknown else device_model_unknown(locale)
                metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
                save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                  remember_for_ai=False)
                save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                                  remember_for_ai=False)
                return {**metadata, "message": reply, "readOnlyMenu": True}

        if cold_pair := cold_holding_question(message):
            pair_catalogue = (money_catalog or session_catalog(database, session))["products"]
            pair_item = holding_capacity_target(
                cold_pair.capacity, exact_product_mentions(cold_pair.capacity.wording, pair_catalogue),
                session.get("selectedProductId") or session.get("productId"),
                session.get("detailProductId"), session.get("lastShownProductIds"), pair_catalogue,
            )
            pair_locale = turn_reply_locale() or holding_capacity_locale(
                cold_pair.capacity.wording, variant_choice_locale(
                    message, session.get("replyLocale") or session.get("language", "en"),
                ),
            )
            if pair_item and (pair_reply := cold_holding_reply(
                pair_item, cold_pair, exact_product_mentions(cold_pair.cold, pair_catalogue),
                pair_locale, lambda line: any(
                    item["id"] != pair_item["id"] for item in exact_product_mentions(line, pair_catalogue)
                ),
            )):
                metadata = {"action": "conversation", "state": current_state, "language": coarse_language(pair_locale)}
                save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                  remember_for_ai=False)
                save_chat_message(session_snapshot.reference, "assistant", pair_reply, metadata, session=session,
                                  remember_for_ai=False)
                return {**metadata, "message": pair_reply, "readOnlyMenu": True}

        comparison_names = exterior_three_model_names(message)
        span_question = exterior_span_question(message)
        span_value_labels = exterior_short_value_labels(message)
        if comparison_names or span_question or span_value_labels:
            span_catalogue = (money_catalog or session_catalog(database, session))["products"]
            latest_span_ids = session.get("lastShownProductIds")
            span_locale = turn_reply_locale() or ("si-Latn" if span_value_labels else exterior_span_locale(
                message, variant_choice_locale(
                    message, session.get("replyLocale") or session.get("language", "en"),
                ),
            ))
            span_reply = None
            if comparison_names and exterior_unresolved_third(comparison_names, span_catalogue, latest_span_ids):
                span_reply = conversation_text("comparison-unresolved-listing", span_locale)
            elif span_question or span_value_labels:
                named_span = exact_product_mentions(message, span_catalogue)
                span_items = exterior_span_targets(message, named_span, latest_span_ids) if span_question else None
                short_fields = None
                if not named_span:
                    prior_span_ids = session.get("previousShownProductIds") or []
                    if isinstance(prior_span_ids, list) and (short_pair := exterior_short_targets(
                        message, span_catalogue, latest_span_ids,
                        (*prior_span_ids, session.get("selectedProductId"), session.get("detailProductId")),
                        span_value_labels,
                    )):
                        span_items, short_fields = short_pair
                span_reply = exterior_span_reply(message, span_items, span_locale, lambda line, item_id: any(
                    item["id"] != item_id for item in exact_product_mentions(line, span_catalogue)
                ), short_fields)
            if span_reply:
                metadata = {"action": "conversation", "state": current_state, "language": coarse_language(span_locale)}
                save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                                  remember_for_ai=False)
                save_chat_message(session_snapshot.reference, "assistant", span_reply, metadata, session=session,
                                  remember_for_ai=False)
                return {**metadata, "message": span_reply, "readOnlyMenu": True}

        if capacity_request := holding_capacity_question(message):
            capacity_catalogue = (money_catalog or session_catalog(database, session))["products"]
            capacity_item = holding_capacity_target(
                capacity_request, exact_product_mentions(capacity_request.wording, capacity_catalogue),
                session.get("selectedProductId") or session.get("productId"),
                session.get("detailProductId"), session.get("lastShownProductIds"), capacity_catalogue,
            )
            locale = turn_reply_locale() or holding_capacity_locale(
                capacity_request.wording, variant_choice_locale(
                    message, session.get("replyLocale") or session.get("language", "en"),
                ),
            )
            reply = holding_capacity_reply(capacity_item, capacity_request, locale, lambda line: any(
                item["id"] != capacity_item["id"] for item in exact_product_mentions(line, capacity_catalogue)
            ))
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") == "active"
            and checkout_free_estimate_draft(session.get("customerDraft"))
            and session.get("checkoutQuote") is None and "checkoutQuoteRevision" not in payload
            and payload.get("cart") in (None, []) and not (
                session.get("cart") or session.get("orderId") or session.get("orderIds")
                or session.get("aiPaused") or private_input or private_reply or receipt_draft or parcel_estimate
                or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                or payload.get("productCode") or existing_order_number or payment_purchase
                or explicit_payment_purchase(message) or is_cancel_order_request(message)
            )):
        if delivered_request := delivered_estimate_request(message):
            # A district or product written in another script does not
            # decide reply language. Use the matched sentence or preference.
            locale = delivery_policy_locale(
                "", preferred=turn_reply_locale() or delivered_request.locale,
                stored=session.get("replyLocale") or session.get("language", "en"),
            )
            business_id = session["businessId"]

            def load_priced_variant(variant_id):
                snapshot = (database.collection("businesses").document(business_id)
                            .collection("productVariants").document(variant_id).get(field_paths=(
                                "productId", "status", "sku", "size", "stockAvailable",
                                "currency", "sellingPriceMinor", "weightGrams",
                            )))
                return snapshot.to_dict() if snapshot.exists else None

            reply = delivered_estimate_reply(
                delivered_request, money_catalog or session_catalog(database, session), load_priced_variant,
                lambda district, weight: cheapest_courier_quote(database, business_id, district, weight),
                quantity_limit=CHAT_LINE_QUANTITY_LIMIT, locale=locale,
            )
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            # Keep the transcript, not a shipping draft, order/menu or model memory.
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))
            and (marked := marked_singlish_budget_question(message))):
        budget_catalogue = money_catalog or session_catalog(database, session)
        items = budget_catalogue["products"]
        if (budget := marked.bind(catalogue_categories(items))) and not exact_product_mentions(message, items):
            # A known variant listing with no remaining current buyable
            # option cannot fall back to a stale, cheaper headline price.
            candidates = [item for item in category_products(items, budget.category)
                          if not item.get("hasSizes") or item.get("variants")]
            offers = (local_budget_offers(candidates, budget, 10 if is_meta_chat else MAX_RESPONSE_PRODUCTS)
                      if marked_budget_prices_are_lkr(budget_catalogue["business"], candidates) else None)
            locale = turn_reply_locale() or "si-Latn"
            reply = marked_budget_text(budget, locale, offers, money_label=money_text, text_only=is_meta_chat)
            metadata = {"action": "show-category" if offers else "conversation",
                        "state": current_state, "language": coarse_language(locale), "products": offers or []}
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") == "active"
            and session.get("checkoutQuote") is None and checkout_revision is None
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or session.get("pendingOrderNumber")
                     or session.get("pendingCancelOrderId") or session.get("pendingVariantId")
                     or receipt_draft or parcel_estimate or existing_order_number or payment_purchase
                     or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))
            and (condition_request := listing_condition_question(message))):
        catalogue = money_catalog or session_catalog(database, session)
        products = catalogue["products"]
        shop = catalogue["business"]
        status = catalogue.get("_hoursAuthority", {}).get("status", shop.get("status", "active"))
        listings = condition_request.matches(products) if status == "active" else []
        value = listed_condition(listings[0]) if len(listings) == 1 else None
        locale = turn_reply_locale() or condition_request.locale
        reply = listing_condition_reply(value, len(listings) > 1, condition_request, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                          remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                          remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))
            and (duration_request := public_warranty_duration_question(message))):
        duration_catalogue = money_catalog or session_catalog(database, session)
        items = duration_catalogue["products"]
        listings = duration_request.listings(items)
        if listings or not (
                duration_request.potentially_compound_label
                or duration_request.is_category(catalogue_categories(items))
                or exact_product_mentions(duration_request.model, items)):
            # An explicit unlisted name is never permission to borrow the
            # selected product's duration. Leave compound/qualified names be.
            terms = (duration_catalogue["business"].get("storefrontPolicyAnswers") or {}).get("warrantyClaim")
            months = listed_model_warranty_months(
                listings[0], duration_request, terms,
                lambda line: {item["id"] for item in exact_product_mentions(line, items)},
            ) if len(listings) == 1 else None
            locale = turn_reply_locale() or duration_request.locale
            reply = public_warranty_duration_reply(duration_request, locale, listings, months)
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))
            and (reporting_locale := defective_reporting_locale(message))):
        policy_catalogue = money_catalog or session_catalog(database, session)
        if not exact_product_mentions(message, policy_catalogue["products"]):
            source = (policy_catalogue["business"].get("storefrontPolicyAnswers") or {}).get("returns")
            locale = turn_reply_locale() or reporting_locale
            reply = defective_reporting_reply(defective_reporting_fact(source), locale)
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))
            and (custom_question := custom_colour_return_question(message))):
        custom_catalogue = money_catalog or session_catalog(database, session)
        items = custom_catalogue["products"]
        listings = custom_question.listings(items)
        if listings or not custom_question.is_category(catalogue_categories(items)):
            terms = (custom_catalogue["business"].get("storefrontPolicyAnswers") or {}).get("returns")
            locale = turn_reply_locale() or custom_question.locale
            reply = custom_colour_return_reply(listings, terms, locale)
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))
            and (wrong_delivery := wrong_delivery_question(message))):
        review_catalogue = money_catalog or session_catalog(database, session)
        seller_terms = (review_catalogue["business"].get("storefrontPolicyAnswers") or {}).get("returns")
        rule = (wrong_delivery_review_rule(seller_terms, wrong_delivery)
                if wrong_delivery.matches_catalogue(review_catalogue["products"]) else None)
        locale = turn_reply_locale() or wrong_delivery.locale
        reply = wrong_delivery_review_reply(wrong_delivery, rule, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                          remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                          remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") != "completed"
            and not (session.get("aiPaused") or private_input or private_reply or session.get("orderId")
                     or session.get("orderIds") or receipt_draft or parcel_estimate or existing_order_number
                     or payment_purchase or whatsapp_button or whatsapp_product_id or payload.get("overviewProductId")
                     or payload.get("productCode") or is_cancel_order_request(message))
            and (swatch_question := public_swatch_price_question(message))):
        swatch_catalogue = money_catalog or session_catalog(database, session)
        listing = swatch_question.listing(swatch_catalogue["products"], session)
        amount = published_swatch_price_minor(listing, swatch_catalogue["business"], swatch_question)
        locale = turn_reply_locale() or swatch_question.locale
        reply = swatch_price_reply(swatch_question, amount, locale)
        metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
        save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                          remember_for_ai=False)
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                          remember_for_ai=False)
        return {**metadata, "message": reply, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") == "active"
            and not (session.get("aiPaused") or session.get("orderId") or session.get("orderIds")
                     or session.get("checkoutQuote") or receipt_draft or parcel_estimate or existing_order_number
                     or private_input or private_reply or payment_purchase or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or payload.get("productCode")
                     or is_delivery_time_question(message))
            and (prerequisite := fee_prerequisite_question(message))):
        catalogue = money_catalog or session_catalog(database, session)
        if prerequisite.matches_catalogue(catalogue["products"]):
            # Explain what an estimate needs; don't start a pending quote that
            # could use a previously selected item as its weight/price basis.
            locale = turn_reply_locale() or prerequisite.locale
            reply = fee_prerequisite_reply(locale)
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                              session=session, remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    if (current_state == "browsing" and session.get("status") == "active"
            and not (session.get("aiPaused") or session.get("orderId") or session.get("orderIds")
                     or session.get("checkoutQuote") or receipt_draft or parcel_estimate or existing_order_number
                     or private_input or private_reply or payment_purchase or whatsapp_button or whatsapp_product_id
                     or payload.get("overviewProductId") or payload.get("productCode"))
            and (stand_question := frame_stand_question(message))):
        catalogue = money_catalog or session_catalog(database, session)
        target = stand_question.target(catalogue["products"], session)
        if target or stand_question.is_frame_reference():
            # A question about an included or separately sold stand is not a
            # request to buy the frame or choose a previously selected option.
            locale = turn_reply_locale() or stand_question.locale
            reply = frame_stand_reply(
                target, locale, refers_to_current_frame=stand_question.refers_to_current_frame,
            )
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "customer", original_message, session=session,
                              remember_for_ai=False)
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}

    conversation_history = model_conversation_history(session)
    save_chat_message(
        session_snapshot.reference,
        "customer",
        original_message,
        session=session,
        remember_for_ai=not (private_reply or private_input or parcel_estimate),
    )

    if session.get("aiPaused", False):
        if message.casefold().strip() == "stop alerts":
            clear_stock_watch(session_snapshot.reference)
        notify_seller_attention(
            database,
            session_snapshot.reference,
            session["businessId"],
            original_message,
            reason="ai-paused",
        )
        return {
            "message": "",
            "action": "waiting-for-seller",
            "state": session.get("state", "browsing"),
            "aiPaused": True,
        }
    if parcel_estimate:
        # The supplied weight and any named district belong only to this
        # advisory message, not the current basket, saved address, checkout
        # or the provider's conversation memory.
        locale = parcel_estimate.locale
        action = "show-delivery-quote"
        if parcel_estimate.weight_grams is None:
            reply = conversation_text("parcel-estimate-weight", locale, limit=MAX_ESTIMATE_KG)
        elif parcel_estimate.district is None:
            reply = conversation_text("parcel-estimate-district", locale,
                                      weight=parcel_weight_label(parcel_estimate.weight_grams))
        else:
            district = district_display_name(parcel_estimate.district)
            quote = delivery_quote(database, session["businessId"], district, parcel_estimate.weight_grams)
            amount = quote.get("deliveryFeeMinor") if quote else None
            if type(amount) is not int or amount < 0:
                reply = conversation_text("parcel-estimate-unavailable", locale, district=district)
            else:
                reply = conversation_text("parcel-estimate-amount", locale, district=district,
                                          weight=parcel_weight_label(parcel_estimate.weight_grams),
                                          amount=parcel_fee_label(amount))
        language = "si" if locale == "si-Latn" else locale
        metadata = {"action": action, "state": current_state, "language": language}
        save_chat_message(session_snapshot.reference, "assistant", reply, metadata,
                          session=session, remember_for_ai=False)
        return {"message": reply, **metadata}

    started = monotonic()
    usage = {"calls": 0, "failed": 0, "tokens": 0, "microUSD": 0, "unpriced": 0}
    if has_request_context():
        g.shopping_usage = usage

    def turn_metrics(action):
        elapsed = round((monotonic() - started) * 1000)

        def accumulate(previous):
            return {
                **{key: previous.get(key, 0) + value for key, value in usage.items()},
                "turns": previous.get("turns", 0) + 1,
                "orders": previous.get("orders", 0) + int(action == "order-confirmed"),
                "checkout": previous.get("checkout", False) or action in {"collect-name", "order-confirmed"},
                "latencyMs": [*previous.get("latencyMs", [])[-29:], elapsed],
            }

        today = chat_day()
        daily = dict(session.get("shoppingDaily") or {})
        daily[today] = accumulate(daily.get(today, {}))
        gaps = session.get("datedListingGaps") or []
        if listing_gap:
            gaps = [*gaps[-19:], {"day": today, "topic": listing_gap}]
        return {
            "shoppingMetrics": accumulate(session.get("shoppingMetrics") or {}),
            "shoppingDaily": {key: daily[key] for key in sorted(daily)[-30:]},
            "datedListingGaps": gaps,
        }

    catalog = money_catalog or session_catalog(database, session)
    products = catalog["products"]
    product_code = payload.get("productCode") if session.get("sharedConversation") else None
    linked_product_id = next((
        product["id"] for product in products if product.get("shortCode") == product_code
    ), None) if product_code else None
    new_product_link = linked_product_id != session.get("lastProductLinkId")
    business = catalog["business"]
    if has_request_context():
        g.chat_style = business.get("chatStyle", "friendly")
        g.chat_length = business.get("chatLength", "balanced")
    policy_answers = dict(business.get("storefrontPolicyAnswers") or {})
    if "paymentMethods" in policy_answers:
        policy_answers["paymentMethods"] = safe_public_payment_policy(policy_answers["paymentMethods"])
    policy_notes = business.get("storefrontFaq", "")
    store_policies = "\n\n".join(
        f"Q: {question}\nA: {policy_answers[topic]}"
        for topic, question in STORE_POLICY_QUESTIONS.items() if policy_answers.get(topic)
    )
    if policy_notes:
        store_policies = f"{store_policies}\n\nAdditional policy notes:\n{policy_notes}" if store_policies else policy_notes
    # An explicit one-turn price filter does not alter saved shopping
    # preferences, checkout, or ask the provider to interpret spare prose.
    if (current_state == "browsing" and not (
            payload.get("overviewProductId") or whatsapp_button or whatsapp_product_id or linked_product_id
            or private_input or private_reply or existing_order_number or payment_purchase or session.get("orderId"))):
        exact_budget = local_budget_question(message, catalogue_categories(products))
        if exact_budget and not exact_product_mentions(message, products):
            candidates = products_by_ids(products, session.get("lastShownProductIds")) if exact_budget.shown_only else products
            if exact_budget.category:
                candidates = category_products(candidates, exact_budget.category)
            offers = local_budget_offers(candidates, exact_budget, 10 if is_meta_chat else MAX_RESPONSE_PRODUCTS)
            locale = turn_reply_locale() or local_budget_locale(
                message, session.get("replyLocale") or session.get("language", "en"),
            )
            reply = local_budget_text(exact_budget, money_text(exact_budget.amount_minor), locale, bool(offers))
            metadata = {
                "action": "show-category" if offers else "conversation",
                "state": current_state, "language": coarse_language(locale), "products": offers,
            }
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {**metadata, "message": reply, **({"readOnlyMenu": True} if not offers else {})}
    overview_id = payload.get("overviewProductId") if not is_meta_chat and current_state == "browsing" else None
    if whatsapp_product_id:
        # Resolve a WhatsApp product tap against this store's current catalogue.
        if not is_meta_chat or current_state != "browsing":
            raise ApiError("chat_action_expired", "This product choice has expired.", 409)
        whatsapp_product = next((item for item in products if item["id"] == whatsapp_product_id), None)
        if not whatsapp_product:
            raise ApiError("chat_product_unavailable", "This product is no longer available.", 409)
    # The published warranty conditions are advisory: leave order/product and
    # checkout state alone, and do not call the provider or offer seller contact.
    warranty_source = policy_answers.get("warrantyClaim")
    if (isinstance(warranty_source, str) and warranty_source.strip()
            and current_state in {"browsing", "quoting-district", "completed"}
            and not (overview_id or whatsapp_button or whatsapp_product_id or linked_product_id
                     or private_input or private_reply or existing_order_number or payment_purchase
                     or is_cancel_order_request(message) or is_warranty_courier_refund_question(message)
                     or is_delivery_fee_question(message))):
        if warranty_request := warranty_question(message):
            named = exact_product_mentions(message, products)
            if named and warranty_request.kind == "component":
                # "Warranty for Sunset Frame?" is an ordinary listing request,
                # not a question about a component also called frame.
                without_name = re.sub(re.escape(named[0]["name"]), " ", message, flags=re.I)
                warranty_request = warranty_question(without_name)
            if warranty_request and len(named) <= 1:
                selected = named[0]["id"] if named else (session.get("selectedProductId") or session.get("productId"))
                locale = turn_reply_locale() or warranty_policy_locale(
                    message, session.get("replyLocale") or session.get("language", "en"),
                )
                reply = warranty_policy_text(
                    warranty_source, warranty_request, locale, selected,
                    lambda text: {product["id"] for product in exact_product_mentions(text, products)},
                )
                metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
                save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                                  remember_for_ai=False)
                return {**metadata, "message": reply, "readOnlyMenu": True}
    supplied_cart = (
        normalize_chat_cart(payload.get("cart"))
        if "cart" in payload
        else None
    )
    cart = supplied_cart if supplied_cart is not None else session.get("cart", [])
    cart, sold_out_variant_ids, reduced_lines = reconcile_cart_stock(cart, products)
    cart_summary = summarize_chat_cart(cart, products)
    customer_draft = dict(session.get("customerDraft") or {})
    lowered_message = message.strip().casefold()
    catalogue_query, corrected_category = (
        corrected_category_request(message, products) if current_state == "browsing" else (message, None)
    )
    noise_features = {
        name: pattern for name, pattern in NOISE_FEATURES.items() if pattern.search(catalogue_query)
    }
    shopping_budget = SHOPPING_BUDGET.search(catalogue_query) or PRICE_SUFFIX.search(catalogue_query)
    # Build context from this store's current public products and bounded shopping fields.
    stored = session.get("whatsappPreferences") or {}
    saved_budget = stored.get("budget")
    preferences = {
        "ceilingMinor": stored.get("ceilingMinor") if type(stored.get("ceilingMinor")) is int else None,
        "budget": saved_budget if (type(saved_budget) is int or (
            isinstance(saved_budget, str) and re.fullmatch(r"\d{1,10}\.\d{2}", saved_budget)
        )) else None,
        "features": [item for item in stored.get("features", [])
                     if isinstance(item, str) and (item in WHATSAPP_PREFERENCES or CAPACITY_TERM.fullmatch(item))],
        "budgetCategory": stored.get("budgetCategory"),
        "needsBudget": bool(stored.get("needsBudget")),
    }
    if current_state == "browsing" and not whatsapp_button:
        if lowered_message in WHATSAPP_PREFERENCES or re.search(
            r"\b(?:with|prefer|looking for|want|need|must|ona|venum)\b", lowered_message,
        ):
            features = [item for item in sorted(WHATSAPP_PREFERENCES)
                        if re.search(rf"\b{item}\b", lowered_message)]
            if features:
                preferences["features"] = features
    shown_ids = session.get("lastShownProductIds") or []
    previous_ids = session.get("previousShownProductIds") or []
    earlier_colour = re.fullmatch(
        r"(?:kalin (?:pennapu|penwapu)|the) (black|white|blue|red|pink|green) (?:eka|one (?:from )?(?:earlier|before))[?.! ]*",
        lowered_message,
    )
    single_reference = bool((len(shown_ids) == 1 or session.get("detailProductId"))
                            and re.match(r"(?:இதில்|මේකෙන්|meken)(?:\s|$)", lowered_message))
    if len(shown_ids) == 1 and previous_ids and not single_reference and (
        refers_to_shown_products(message) or earlier_colour or "mekai ara ekai" in lowered_message
    ):
        shown_ids = previous_ids
    shown_products = products_by_ids(products, shown_ids)
    followup = current_state == "browsing" and not (overview_id or whatsapp_button) and bool(shown_products or session.get("selectedProductId"))
    charging_comparison = (followup and len(shown_ids) >= 2 and refers_to_shown_products(message)
                           and "powerbank" in normalized_phrase(shared_category_name(shown_products))
                           and re.search(r"\b(?:fastma|fastest|faster|quickest|ikmanin)\b", lowered_message)
                           and re.search(r"\bcharg(?:e|es|ing)\b", lowered_message)
                           and not exact_product_mentions(message, products))
    cheaper_request = followup and re.fullmatch(
        r"(?:(?:mita|meeta|mekata) [vw]ada (?:tikak )?(?:(?:ganan?|mila) )?adu(?: ekak)?|"
        r"(?:something|anything|one) cheaper(?: than (?:this|that)(?: one)?)?|a cheaper one)[?.! ]*", lowered_message,
    )
    pending = session.get("pendingCapacityComparison") if current_state == "browsing" else None
    if pending and pending["expiresAt"] <= datetime.now(timezone.utc):
        pending = None
    comparison_index = None
    if pending and not (overview_id or whatsapp_button or whatsapp_product_id):
        choice = lowered_message.rstrip(" ?.!")
        number = re.fullmatch(r"(?:#|option )?([0-9]{1,2})(?:st|nd|rd|th)?", choice)
        position = SHOWN_ORDINAL.fullmatch(choice)
        if number:
            comparison_index = int(number[1]) - 1
        elif position:
            comparison_index = SHOWN_ORDINALS[position[1]]
    local_followup = charging_comparison or cheaper_request
    if has_request_context() and (whatsapp_shopping or (
        not is_meta_chat and current_state in {"browsing", "clarifying-scope"}
    )):
        by_id = {item["id"]: item["name"] for item in products}
        budget_category = preferences["budgetCategory"] or session.get("lastCategoryShown")
        g.shopping_context = {
            "selected": by_id.get(session.get("selectedProductId") or session.get("productId")),
            **({"previousOptions": [by_id[key] for key in previous_ids[:4] if key in by_id and key not in shown_ids]}
               if previous_ids and shown_ids != previous_ids and len(shown_ids) == 1 else {}),
            "shown": [by_id[key] for key in shown_ids[:10] if key in by_id],
            "category": budget_category if budget_category in catalogue_categories(products) else None,
            "budgetLKR": preferences["budget"],
            "preferences": preferences["features"],
        }
    # A listing price without shipping is not a request to change a basket
    # or answer a courier question, even with a draft already present.
    item_quote = None
    if (current_state in {"browsing", "quoting-district"} and session.get("status") != "completed"
            and not (overview_id or whatsapp_button or whatsapp_product_id or private_input or
                     private_reply or session.get("orderId") or is_cancel_order_request(message))):
        item_quote = item_quote_question(message)
    exact_policy_reply = (
        current_state in {"browsing", "quoting-district", "completed"}
        and not (overview_id or whatsapp_button or whatsapp_product_id or private_input
                 or order_number_in_message(message) or is_cancel_order_request(message))
    )
    warranty_freight_request = exact_policy_reply and is_warranty_courier_refund_question(message)
    sinhala_return_request = exact_policy_reply and is_sinhala_return_question(message)
    stored_return_policy = policy_answers.get("returns")
    stored_return_request = (
        exact_policy_reply and isinstance(stored_return_policy, str) and bool(stored_return_policy.strip())
        and (sinhala_return_request or is_return_window_question(message)
             or match_store_policy_question(lowered_message) == "returns")
    )
    # An explicit checkout reply should take precedence over an AI guess.
    checkout_reply = current_state == "browsing" and bool(cart_summary) and is_finished_selecting_items(message)
    # Repair only a price/stock follow-up about the shortlist already shown.
    # This never captures quantities from a cart or interferes with checkout.
    listing_shortlist = shown_products[:MAX_LISTING_CHOICES]
    detail_topic, detail_locale = listing_topic(message)
    listing_pending = session.get("pendingListingQuestion")
    listing_pick, listing_id = False, None
    listing_options = []
    listing_eligible = current_state == "browsing" and not cart and not pending
    if listing_eligible and listing_pending and listing_pending["expiresAt"] > datetime.now(timezone.utc):
        current_options = {p["id"]: p for p in products_by_ids(products, listing_pending["choices"])}
        # Keep number slots stable even when a previously shown product disappears.
        listing_slots = [current_options.get(key) for key in listing_pending["choices"]]
        listing_options = [item for item in listing_slots if item is not None]
        listing_tap = overview_id or (whatsapp_product_id if message == "show selected product" else None)
        if not whatsapp_button or listing_tap:
            listing_pick, listing_id = listing_choice(message, listing_slots, listing_tap)
    direct_listing = None
    variant_ask = None
    specific_ask = None
    listing_repair = None
    ordinal_listing = False
    split_listing = False
    qualified_base_price = False
    repair_topic, repair_ids = None, []
    if listing_eligible and not (overview_id or whatsapp_button or private_input or listing_pick):
        named_price_eligible = not (
            item_quote or private_reply or new_product_link or whatsapp_product_id
            or checkout_reply or existing_order_number or is_cancel_order_request(message)
        )
        if named_price_eligible and not payment_purchase and unmatched_listing_price(message, products):
            listing_repair = "unmatched-name"
        current_listing_id = ((linked_product_id if new_product_link else None)
                              or session.get("selectedProductId") or session.get("productId"))
        selected_listing = next((p for p in products if p["id"] == current_listing_id), None)
        ref = shortlist_question(message)
        stale_selection = current_listing_id or session.get("detailProductId")
        if (listing_repair is None and not new_product_link and not (whatsapp_product_id or shopping_budget)
                and (ref or detail_topic and stale_selection)
                and not (exact_product_mentions(message, products) or wants_a_comparison(message)
                         or wants_a_recommendation(message, allow_identity_words=not (
                             ref and (ref.unspecified or ref.position)
                         )))):
            repair_ids = previous_ids if ref and ref.earlier and previous_ids else shown_ids
            repair_topic = (ref.topic if ref else None) or detail_topic
            removed_selection = stale_selection and not products_by_ids(products, [stale_selection])
            if ref and ref.position and repair_ids:
                index = ref.position - 1
                if ref.earlier and not previous_ids and removed_selection and stale_selection not in repair_ids:
                    # This only identifies a stale selection, not where it sat
                    # in an earlier list. Today's cards cannot prove that order.
                    listing_repair = "clarify"
                    repair_ids = []
                elif index >= len(repair_ids):
                    listing_repair = "clarify"
                else:
                    # Resolve the raw original slot, never an index into the
                    # compacted list of currently available cards.
                    original = products_by_ids(products, repair_ids[index:index + 1])
                    if not original:
                        listing_repair = "unavailable"
                    elif repair_topic:
                        direct_listing, detail_topic = original[0], repair_topic
                        ordinal_listing = True
            elif removed_selection and repair_topic:
                listing_repair = "unavailable"
            elif ref and (ref.unspecified or len(repair_ids) > 1 and not (
                selected_listing or session.get("detailProductId")
            )):
                category = find_category_request(catalogue_query, products, require_cue=False)
                if ref.unspecified or not category or any(
                    p.get("categoryName") == category for p in products_by_ids(products, repair_ids)
                ):
                    listing_repair = "clarify"
        if listing_repair is None and direct_listing is None:
            if detail_topic:
                direct_listing = selected_listing
            else:
                exact_listings = exact_product_mentions(message, products)
                # Only a full printed name in the shopper's read-only question
                # can ground this weaker identity, never AI text or cart state.
                if not (exact_listings or new_product_link or whatsapp_product_id):
                    quote_text = item_quote.wording if item_quote else message
                    split = split_name_reference(quote_text, products)
                    if split:
                        split_topic, split_locale = listing_topic(quote_text, split.phrase)
                        if split_topic and (not item_quote or split_topic == "price"):
                            if len(split.products) == 1:
                                direct_listing = split.products[0]
                                detail_topic, detail_locale = split_topic, split_locale
                                split_listing = True
                            else:
                                listing_repair = "split-name"
                                detail_locale = split_locale
                if not (listing_repair or split_listing):
                    product_scope = exact_listings[0] if len(exact_listings) == 1 else None
                    if product_scope:
                        detail_topic, detail_locale = listing_topic(message, product_scope["name"])
                        if not detail_topic and named_price_eligible:
                            detail_topic, detail_locale = scoped_listing_price(message, product_scope)
                            if not detail_topic and not payment_purchase:
                                detail_topic, detail_locale = buyer_qualified_base_price(message, product_scope)
                                qualified_base_price = detail_topic == "price"
                    elif not exact_listings:
                        product_scope = selected_listing
                    if product_scope:
                        variant_ask = variant_question(message, product_scope) if not detail_topic else None
                        if not (detail_topic or variant_ask):
                            specific_ask = requested_specific_fact(message)
                        if detail_topic or variant_ask or specific_ask:
                            direct_listing = product_scope
    listing_question = bool(listing_eligible and detail_topic and len(listing_shortlist) > 1
                            and not (listing_repair or direct_listing or session.get("selectedProductId") or session.get("productId")
                                     or linked_product_id or overview_id or whatsapp_button or private_input))
    explicit_payment_policy = (
        current_state in {"browsing", "completed"} and not checkout_reply
        and not (whatsapp_button or payment_purchase or existing_order_number)
        and is_payment_methods_question(message)
    )
    # One AI call reads the whole sentence for both intent and language, so a
    # code-mixed message like "මට black bag එකක් order කරන්න ඕන" is understood
    # even though no phrase list contains that combination. The keyword ladder
    # below stays as the fallback for when the provider is unavailable.
    budget_reply = preferences.get("needsBudget") and WHATSAPP_AMOUNT.fullmatch(message)
    skip_intent = (comparison_index is not None or local_followup or overview_id or private_reply
                   or checkout_reply or whatsapp_button or budget_reply or explicit_payment_policy
                   or private_input or listing_question or listing_pick or listing_repair or direct_listing
                   or stored_return_request or sinhala_return_request or warranty_freight_request)
    ai_intent = {} if skip_intent or item_quote else storefront_intent(
        message,
        products,
        current_state,
        conversation_history,
        shown_products,
    )
    goal = ai_intent.get("shoppingGoal") if followup and not exact_product_mentions(message, products) else ""
    if goal == "fastest_charge" and len(shown_ids) >= 2 and "powerbank" in normalized_phrase(shared_category_name(shown_products)):
        charging_comparison = True
    if goal == "cheaper":
        cheaper_request = True
    ai_recommendation = (ai_intent.get("intent") == "recommend_product" or goal == "most_features") and not cheaper_request
    search_terms = ai_intent.get("searchTerms") or ""
    if has_request_context():
        # Retrieval hints are read-only and scoped to the current message.
        g.shopping_search = (message, search_terms)
        if (current_state == "browsing" and (not is_meta_chat or whatsapp_shopping) and search_terms
                and session["businessId"] == current_app.config.get("SHOPPING_VECTOR_SHOP")):
            g.shopping_vectors = database.collection("businesses").document(session["businessId"]).collection("shoppingVectors")
    # The seller finds out here. This is the only place that knows both that a
    # provider call was just attempted and which business it was for.
    sync_ai_failure_notification(database, session["businessId"], ai_status())
    detected_language = ai_intent.get("language")
    if (listing_repair or direct_listing) and shortlist_romanized(message):
        detected_language = "si"
    if explicit_payment_policy and re.search(r"\b(?:ekama|kohenda|karanna|ona|nadda|tiyenwda|thiyenwda|aniwaryada|witharada|issella)\b", lowered_message):
        detected_language = "si"
    if local_followup:
        detected_language = "si" if re.search(r"\b(?:mita|meeta|mekata|fastma|deken|mokenda)\b", lowered_message) else "en"
    shopping_words = set()
    if current_state == "browsing" and not whatsapp_button and not private_reply:
        # Recognize common Romanized wording when the optional provider is unavailable.
        shopping_words = set(word_characters(message).casefold().split())
        if {"ekak", "ona"} <= shopping_words or shopping_words & {
            "thiyenawada", "tiyenawada", "thiyenavada", "tiyenavada", "tiyenwda", "thiyenwda", "puluwanda", "oyalage", "oyalaga", "oyalalaga", "oyalalanga",
            "walata", "valata", "meka", "meke", "mavagen", "mewagen", "mevagen", "hodama", "hondama", "ewanna", "eke", "koheda",
            "mokakda", "kiyak", "oneda", "enawada", "hambenawada", "karanawada", "kochchara",
            "deweni", "dewani", "wenakan", "venakan", "eliye", "sadde", "dahadiyata", "nathuwa", "thiyena",
        } or len(shopping_words & {
            "oyala", "laga", "danna", "puluwan", "meka", "meke", "mata", "eka", "kohomada", "kiyada", "aduma", "thiyena", "monada",
            "ewanavada", "evanavada", "neme", "visthara",
        }) >= 2:
            detected_language = "si"
        elif len(shopping_words & {
            "idhu", "ithu", "idoda", "enakku", "eppadi", "irukka", "evvalavu", "venum", "ungalidam",
        }) >= 2:
            detected_language = "ta"
        elif not detected_language and (
            re.match(r"(?:can|do|does|what|how|show|is|which)\b", lowered_message) and len(shopping_words) >= 3
            or re.fullmatch(r"(?:price|stock|warranty|size) please[?!. ]*", lowered_message)
        ):
            detected_language = "en"
    # Two-word feature questions such as "ENC thiyenawada" have a clear language signal.
    short_romanized = len(shopping_words) >= 2 and bool(shopping_words & {"thiyenawada", "tiyenawada", "tiyenwda", "thiyenwda", "puluwanda"})
    preferred_locale = turn_reply_locale()
    if whatsapp_button:
        language = session.get("language", "en")
    elif preferred_locale:
        language = coarse_language(preferred_locale)
    else:
        language = conversation_language(
            message,
            "si" if short_romanized else session.get("language", "en"),
            detected_language,
            allow_ai=comparison_index is None and not item_quote and not (
                private_reply or checkout_reply or explicit_payment_policy or private_input or warranty_freight_request
                or sinhala_return_request or stored_return_request or listing_question or listing_pick
                or listing_repair or direct_listing
            ),
        )

    def intent_is(*names):
        return ai_intent.get("intent") in names

    selection_ids = None
    next_alternative_search = None
    next_comparison = None
    next_listing_question = None
    listing_gap = None

    def respond(
        response_message,
        action,
        *,
        next_state=None,
        product=None,
        response_products=None,
        response_reviews=None,
        response_categories=None,
        review_summary=None,
        seller_rating=None,
        selected_product_id="unchanged",
        pending_variant_id="unchanged",
        is_translated=False,
        accumulate_seen=False,
        private_values=None,
        offer_seller=False,
        is_comparison=False,
        comparison_markdown=None,
        preserve_checkout=False,
        remember_reply_for_ai=True,
        publish_checkout_quote=False,
        pending_cancel_order_id=None,
    ):
        state = next_state or current_state
        quote = new_checkout_quote(cart) if publish_checkout_quote and cart and not is_meta_chat else None
        previous_quote = stored_checkout_quote(session)
        invalidates_quote = not quote and session.get("checkoutQuote") is not None and (
            not previous_quote or state != "awaiting-confirmation" or action == "checkout-delivery-unavailable"
            or not preserve_checkout and previous_quote["cart"] != checkout_cart_key(cart)
        )
        quote_metadata = {}
        if quote:
            quote_metadata["checkoutQuoteRevision"] = quote["revision"]
        elif invalidates_quote:
            quote_metadata["checkoutQuoteInvalidated"] = True
            if previous_quote:
                quote_metadata["invalidatedCheckoutQuoteRevision"] = previous_quote["revision"]
        # Every deterministic reply is written in English in this file, so this
        # is the one place that turns it into the customer's language. Answers
        # the model already wrote in that language skip it.
        # Only public catalogue replies are suitable for translation through WhatsApp shopping AI.
        shopping_translation = whatsapp_shopping and action in {
            "show-product", "product-answer", "show-catalog", "show-category",
            "show-reviews", "show-store-location", "prompt-product",
        }
        localized_message = response_message
        translation_locale = preferred_locale or language
        if not is_translated and not private_payment_input:
            # Only send known checkout prompts, with real fields still replaced by placeholders.
            safe_checkout_prompt = shopping_ai_enabled and (
                private_values and action in {"collect-phone", "collect-nearest-city", "confirm-order"}
                or action in {"collect-secondary-phone", "collect-address", "collect-district",
                              "collect-nearest-city", "collect-delivery-note"}
                and state != current_state
            )
            if safe_checkout_prompt:
                g.whatsapp_shopping = True
                try:
                    localized_message = translate_chat_message(response_message, translation_locale, shopping=True)
                finally:
                    g.whatsapp_shopping = whatsapp_shopping
            elif shopping_translation:
                localized_message = translate_chat_message(response_message, translation_locale, shopping=True)
            else:
                localized_message = translate_chat_message(response_message, translation_locale)
        if private_values:
            # Restore checkout details locally after translating the surrounding text.
            markers = re.compile("|".join(re.escape(marker) for marker in private_values))
            if any(localized_message.count(marker) != response_message.count(marker) for marker in private_values):
                localized_message = response_message
            localized_message = markers.sub(lambda match: private_values[match.group()], localized_message)
            if "VENDLY_PRIVATE_NEWLINE" in private_values:
                localized_message = "\n".join(line.strip() for line in localized_message.split("\n"))
        stock_notice = None
        queued_offer = None
        watch = session.get("availabilityWatch")
        if (not preserve_checkout and watch and state == current_state == "browsing" and watch["expiresAt"] > datetime.now(timezone.utc)
                and lowered_message not in {"stop alerts", "notify me"}):
            match = availability_match(watch, products)
            bind_offer = is_meta_chat and channel_stock_queue
            if match and bind_offer:
                queued_offer = bind_queued_stock_offer(watch, match, business)
            claim_options = {"queued_offer": queued_offer} if queued_offer else {}
            if (match and (not bind_offer or queued_offer)
                    and claim_availability_alert(database, session_snapshot.reference, watch, **claim_options)):
                stock_notice = conversation_text("stock-found", watch["language"], product=match["name"],
                                                 price=money_text(match["sellingPriceMinor"]))
                localized_message += f"\n\n{stock_notice}"
        suggestions_list = chat_suggestions(
            action,
            state,
            bool(cart_summary),
            bool(session.get("orderId")),
            len(response_products or []),
        )
        msg_metadata = {
            "action": action,
            "productId": product.get("id") if product else None,
            "state": state,
            "language": language,
            **quote_metadata,
        }
        if quote:
            # Restore the shown items, not live prices or a second copy of contact details.
            msg_metadata["cartSummary"] = cart_summary
        if product:
            msg_metadata["product"] = product
        if response_products:
            msg_metadata["products"] = response_products
        if response_categories:
            msg_metadata["categories"] = response_categories
        if response_reviews:
            msg_metadata["reviews"] = response_reviews
        if review_summary:
            msg_metadata["reviewSummary"] = review_summary
        if seller_rating:
            msg_metadata["sellerRating"] = seller_rating
        if suggestions_list:
            msg_metadata["suggestions"] = suggestions_list

        def save_response():
            save_chat_message(
                session_snapshot.reference,
                "assistant",
                localized_message,
                msg_metadata,
                session=session,
                remember_for_ai=remember_reply_for_ai and not (private_reply or private_values or private_input),
            )

        if checkout_revision is None:
            save_response()
        changes = {
            "updatedAt": firestore.SERVER_TIMESTAMP,
            "state": state,
            "cart": cart,
            "customerDraft": customer_draft,
            "language": language,
        }

        changes.update(turn_metrics(action))
        if pending_cancel_order_id is not None:
            changes["pendingCancelOrderId"] = pending_cancel_order_id
        elif state != "confirming-cancel" and session.get("pendingCancelOrderId") is not None:
            changes["pendingCancelOrderId"] = None
        if quote or invalidates_quote:
            changes["checkoutQuote"] = quote
        if preserve_checkout:
            # An advisory quote neither adopts a supplied basket nor
            # reconciles stock on the shopper's behalf.
            changes.pop("cart")
            changes.pop("customerDraft")
        if listing_gap:
            changes["listingGap"] = listing_gap
            changes["listingGaps"] = [*session.get("listingGaps", [])[-19:], listing_gap]
        if not preserve_checkout and (next_listing_question or listing_pending):
            changes["pendingListingQuestion"] = next_listing_question
        if not preserve_checkout and (next_comparison or session.get("pendingCapacityComparison")):
            changes["pendingCapacityComparison"] = next_comparison
        if not preserve_checkout and (next_alternative_search or session.get("alternativeSearch")):
            changes["alternativeSearch"] = next_alternative_search
        if selected_product_id != "unchanged":
            changes["selectedProductId"] = selected_product_id
        if session.get("sharedConversation") and new_product_link:
            changes["lastProductLinkId"] = linked_product_id

        # "What is the best one?" names nothing. Without this the catalogue
        # answer saw every product and replied about a router while the
        # customer was looking at smart watches.
        shown_category = next(
            (
                item.get("categoryName")
                for item in (response_products or [])
                if item.get("categoryName")
            ),
            None,
        )
        if shown_category:
            changes["lastCategoryShown"] = shown_category

        # "Which of these two is better?" refers to what is on screen. Only
        # the category was remembered, so the question reached the generic
        # fallback and the customer was asked what they were looking for.
        # Related cards under the details panel are not a new search result.
        discussed_id = None
        if product and action in {"show-product", "product-answer"}:
            discussed_id = changes["detailProductId"] = product["id"]
        elif response_products or selected_product_id is None:
            changes["detailProductId"] = None
            if action == "show-category" and len(response_products or []) == 1:
                discussed_id = response_products[0]["id"]
        if discussed_id:
            recent = session.get("recentProductIds") or []
            changes["recentProductIds"] = list(dict.fromkeys([discussed_id, *recent]))[:8]
        if response_products and action != "show-product":
            # WhatsApp's product list exposes at most ten choices.
            shown_products = response_products[:10] if is_meta_chat else response_products
            if (len(shown_products) == 1 and len(shown_ids) > 1
                    and selected_product_id == shown_products[0]["id"] and selected_product_id in shown_ids):
                changes["previousShownProductIds"] = shown_ids
            elif len(shown_products) != 1 or shown_products[0]["id"] not in previous_ids:
                changes["previousShownProductIds"] = []
            changes["lastShownProductIds"] = [
                item["id"] for item in shown_products if item.get("id")
            ][:MAX_REMEMBERED_PRODUCTS]

            # "Show me more" must return what was left out. A fresh listing
            # restarts the page; only the more-branch adds to it.
            page_ids = [item["id"] for item in shown_products if item.get("id")]
            changes["selectionIds"] = session.get("selectionIds") if accumulate_seen else selection_ids
            changes["seenProductIds"] = (
                (session.get("seenProductIds") or []) + page_ids
                if accumulate_seen
                else page_ids
            )[:MAX_SEEN_PRODUCTS]
        elif product and product.get("categoryName"):
            changes["lastCategoryShown"] = product["categoryName"]

        if pending_variant_id != "unchanged":
            changes["pendingVariantId"] = pending_variant_id or ""
        if not preserve_checkout and preferences != stored and (stored or any(preferences.values())):
            changes["whatsappPreferences"] = preferences
        seller_offer_id = None
        if is_meta_chat and not preserve_checkout:
            if offer_seller:
                seller_offer_id = secrets.token_urlsafe(18)
                changes["whatsappPendingHandoff"] = {
                    "offerId": seller_offer_id,
                    "question": original_message,
                    "replyLocale": shopping_reply_language(language, message),
                    "allowPlainConfirmation": bool(
                        action == "conversation" and not (product or response_products or response_categories)
                    ),
                    "promptDigest": hashlib.sha256(localized_message.encode()).hexdigest(),
                    "expiresAt": datetime.now(timezone.utc) + timedelta(minutes=20),
                }
            elif session.get("whatsappPendingHandoff"):
                changes["whatsappPendingHandoff"] = None

        if checkout_revision is not None:
            # A newer quote can win between initial validation and a re-quote
            # or change. Don't publish this reply/card until its CAS succeeds.
            update_checkout_at_revision(database, session_snapshot.reference, checkout_revision, changes)
            save_response()
        else:
            session_snapshot.reference.update(changes)
        return {
            "message": localized_message,
            "language": language,
            "action": action,
            "state": state,
            **quote_metadata,
            "suggestions": suggestions_list,
            "product": product,
            "products": response_products or [],
            "reviews": response_reviews or [],
            "categories": response_categories or [],
            "reviewSummary": review_summary,
            "sellerRating": seller_rating,
            **({
                "cart": cart, "cartSummary": cart_summary, "customerDraft": customer_draft,
                "cartSubtotalMinor": sum(item["lineTotalMinor"] for item in cart_summary),
            } if not preserve_checkout else {}),
            **({"offerSeller": True, "handoffOfferId": seller_offer_id} if seller_offer_id else {}),
            **({"stockNotice": {"claimId": queued_offer["claimId"], "text": stock_notice}}
               if queued_offer and stock_notice else {}),
            **({"comparison": True, "comparisonMarkdown": comparison_markdown or ""}
               if is_comparison else {}),
        }

    def queue_blocked_order_request(order, kind, *, selecting_field=False):
        if (order.get("id") != session.get("orderId")
                or not explicit_order_escalation(message, kind, selecting_field=selecting_field)):
            return False
        verb = "cancel" if kind == "cancel" else "change confirmed"
        try:
            return notify_seller_attention(
                database, session_snapshot.reference, session["businessId"],
                f"Customer asked to {verb} order {order.get('orderNumber', '')}",
            ) is True
        except (GoogleAPICallError, RetryError):
            # Pending, deduplicated, and ambiguous writes don't establish
            # that this request reached the seller's inbox.
            return False

    def respond_order_change(kind, order, *, count=None, queued=False):
        locale = payment_reply_locale(
            message, stored=session.get("replyLocale") or language,
            preferred=preferred_locale or parse_reply_request(message).locale,
        )
        offer = kind == "offer"
        published_phone = ""
        if kind in {"blocked", "blocked-cancel"}:
            phone = str(catalog["business"].get("phone") or "").strip()
            try:
                normalize_sri_lankan_phone(phone)
            except ValueError:
                pass
            else:
                published_phone = phone
        if kind == "merge-below-paid":
            # Record the reply without invoking the usual checkout transition:
            # it can invalidate a quote or replace the channel's current menu.
            reply = order_change_text(kind, {}, locale)
            metadata = {"action": "conversation", "state": current_state, "language": coarse_language(locale)}
            save_chat_message(session_snapshot.reference, "assistant", reply, metadata, session=session,
                              remember_for_ai=False)
            return {"message": reply, **metadata, "readOnlyMenu": True}
        if kind == "no-action":
            return {
                **respond(order_change_text(kind, order, locale), "conversation",
                          is_translated=True, preserve_checkout=True, remember_reply_for_ai=False),
                "readOnlyMenu": True,
            }
        return respond(
            order_change_text(kind, order, locale, count=count, published_phone=published_phone, queued=queued),
            "choose-order-merge" if offer else "show-order-info",
            next_state="choosing-order-merge" if offer else "completed",
            is_translated=True, remember_reply_for_ai=False,
        )

    def respond_order_status(order, *, locale=None):
        nonlocal language
        locale = locale or order_status_locale(message, stored=session.get("replyLocale") or language,
                                              preferred=preferred_locale)
        language = coarse_language(locale)
        reply = recorded_order_status_text(
            order, locale, seller_currency=lambda: order_display_seller_currency(database, session["businessId"]),
        )
        return respond(reply, "show-order-info", next_state="completed", is_translated=True, remember_reply_for_ai=False)

    def verification_locale():
        stored = session.get("replyLocale") or language
        if current_state == "verifying-order":
            stored = session.get("orderVerificationLocale") or stored
        return order_status_locale(message, stored=stored,
                                   preferred=preferred_locale or parse_reply_request(original_message).locale)

    def respond_order_verification(kind, locale, order_number=""):
        nonlocal language
        language = coarse_language(locale)
        reference = order_number if isinstance(order_number, str) and ORDER_NUMBER_PATTERN.fullmatch(order_number) else ""
        exhausted = kind == "exhausted"
        return respond(order_verification_text(kind, locale, reference),
                       "show-order-info" if exhausted else "collect-order-phone",
                       next_state="browsing" if exhausted else "verifying-order",
                       is_translated=True, remember_reply_for_ai=False)

    def cancellation_reply(kind, order=None, *, ask=False):
        nonlocal language
        locale = cancellation_locale(
            message, session.get("replyLocale") or language, preferred_locale,
        )
        language = coarse_language(locale)
        return respond(
            cancellation_text(kind, locale, (order or {}).get("orderNumber", "")),
            "confirm-cancel-order" if ask else "show-order-info",
            next_state="confirming-cancel" if ask else "completed",
            pending_cancel_order_id=order["id"] if ask else None,
            is_translated=True, preserve_checkout=True, remember_reply_for_ai=False,
        )

    if session.get("photoSearchUntil"):
        session_snapshot.reference.update({"photoSearchUntil": None})
    if current_state == "browsing" and lowered_message == "photo search" and has_request_context():
        if current_app.config.get("SHOPPING_VISION_MODEL") and current_app.config.get("AI_API_KEY"):
            session_snapshot.reference.update({"photoSearchUntil": datetime.now(timezone.utc) + timedelta(minutes=2)})
            return respond("Send only a product photo within two minutes for AI matching. "
                           "Keep receipts and personal details out of the photo. Type anything to cancel.", "conversation")
        return respond("Please type the brand or model to search this shop.", "conversation")

    if lowered_message == "stop alerts":
        clear_stock_watch(session_snapshot.reference)
        return respond(conversation_text("stock-stop", language), "conversation", is_translated=True)
    offer = session.get("availabilityOffer")
    if lowered_message == "notify me" and current_state == "browsing" and offer:
        if offer["expiresAt"] > datetime.now(timezone.utc):
            watch = {**offer, "expiresAt": datetime.now(timezone.utc) + timedelta(days=WATCH_LIFETIME_DAYS)}
            session_snapshot.reference.update({"availabilityOffer": None, "availabilityWatch": watch, STOCK_WATCH_CLAIM: None})
            return respond(conversation_text("stock-saved", offer["language"]), "conversation", is_translated=True)
    if offer:
        session_snapshot.reference.update({"availabilityOffer": None})

    def catalogue_reply(question, scope, *args, card_scope=None, **kwargs):
        nonlocal selection_ids
        result = generate_catalogue_answer(question, scope, *args, **kwargs)
        candidates = scope if card_scope is None else card_scope
        limit = 10 if is_meta_chat else MAX_RESPONSE_PRODUCTS
        if not isinstance(result, CatalogueSelection):
            return result, cards_for_answer(result, candidates)[:limit] if result else []
        # Use the public records, never prompt excerpts or AI-authored names and prices.
        items = products_by_ids(candidates, result.ids)
        if len(items) != len(result.ids):
            return None, []
        selection_ids = list(result.ids)
        items = items[:limit]
        lines = [f"{index}. {item['name']} – {money_text(item['sellingPriceMinor'])}"
                 for index, item in enumerate(items, 1)]
        if result.reason:
            lines.append(result.reason)
        else:
            lines.append(ANSWERED_MARKER)
        return "\n".join(lines), items

    def product_overview(product):
        # Typed product overviews and signed product choices use the same catalogue and approved reviews.
        reviews = list_public_product_reviews(database, session["businessId"], product["id"])
        sizes = [variant["size"] for variant in product.get("variants", []) if variant.get("size")]
        size_text = f" Available sizes: {', '.join(sizes)}." if sizes else ""
        return respond(
            f"Here are the details for {product['name']}."
            f"{size_text} Ask about a feature, compare similar products, or "
            "choose Order this product when you are ready.",
            "show-product", next_state="browsing", product=product,
            response_reviews=reviews[:4],
            review_summary={
                "averageRating": round(sum(review["rating"] for review in reviews) / len(reviews), 1) if reviews else 0,
                "reviewCount": len(reviews),
            },
            response_products=related_products(products, product),
            selected_product_id=product["id"],
        )

    def comparison_response(items, markdown):
        table = comparison_table(items, whatsapp=is_meta_chat, markdown=markdown)
        for marker in (MISSING_FACT_MARKER, ANSWERED_MARKER):
            table = table.replace(marker, "")
        return respond(
            table.strip(), "show-category", next_state="browsing", response_products=items,
            is_translated=True, is_comparison=is_meta_chat,
            comparison_markdown=markdown if is_meta_chat else None,
        )

    def ask_bank(capacities, resolved, missing, options):
        nonlocal next_comparison
        options = options[:10 if is_meta_chat else MAX_RESPONSE_PRODUCTS]
        if options:
            next_comparison = {"capacities": capacities, "missing": missing, "resolved": resolved,
                               "choices": [p["id"] for p in options],
                               "expiresAt": datetime.now(timezone.utc) + timedelta(minutes=10)}
        prompt = conversation_text("compare-bank" if options else "missing-bank",
                                   shopping_reply_language(language, message), capacity=f"{int(missing):,} mAh",
                                   count=len(options))
        return respond(prompt, "choose-comparison" if options else "conversation", response_products=options,
                       selected_product_id=None, is_translated=True)

    def compare_banks(capacities, chosen):
        # Resolve both slots against current store records, retaining the requested order.
        recent_ids = session.get("recentProductIds") or []
        model = re.sub(r"\b\d+(?:mah)?\b", " ", normalized_specs(lowered_message))
        resolved = {}
        ambiguous = {}
        for cap in capacities:
            choices = bank_choices(products, cap)
            if cap in chosen:
                choices = products_by_ids(choices, [chosen[cap]])
            else:
                # A follow-up identifies only the slot we asked about.
                specified = [] if chosen else (
                    exact_product_mentions(message, choices) or products_the_customer_named(model, choices)
                )
                visible = [p for p in choices if p in shown_products]
                discussed = products_by_ids(choices, recent_ids)
                prior = products_by_ids(choices, previous_ids)
                choices = specified or (visible if len(visible) == 1 else discussed or visible or prior or choices)
            if len(choices) == 1:
                resolved[cap] = choices[0]["id"]
            else:
                ambiguous[cap] = choices
        if ambiguous:
            missing = min(ambiguous, key=lambda cap: len(ambiguous[cap]))
            return ask_bank(capacities, resolved, missing, ambiguous[missing])
        pair = products_by_ids(products, [resolved[c] for c in capacities])
        return comparison_response(pair, "")

    if comparison_index is not None:
        offered = pending["choices"]
        if not 0 <= comparison_index < len(offered):
            return ask_bank(pending["capacities"], pending["resolved"], pending["missing"],
                            products_by_ids(bank_choices(products, pending["missing"]), offered))
        selected = offered[comparison_index]
        return compare_banks(pending["capacities"], {**pending["resolved"], pending["missing"]: selected})

    if item_quote and not listing_repair:
        candidates = exact_product_mentions(item_quote.wording, products)
        bound_reference = None
        if not candidates and (ordinal_listing or split_listing):
            candidates = [direct_listing]
            bound_reference = "ordinal" if ordinal_listing else "split"
        if not candidates and re.match(r"(?:meka|meke|this(?: one| item)?)\b", item_quote.wording.lstrip(), re.I):
            selected = session.get("selectedProductId") or session.get("productId")
            candidates = [item for item in products if item["id"] == selected]
        item = candidates[0] if len(candidates) == 1 else None
        reply_key, reply_values = item_quote_text(
            item, item_quote, CHAT_LINE_QUANTITY_LIMIT, currency=catalogue_price_currency(business, item),
            bound_reference=bound_reference,
        )
        reply_locale = preferred_locale or item_quote.locale
        language = coarse_language(reply_locale)
        return respond(
            conversation_text(reply_key, reply_locale, **reply_values),
            "product-answer" if item else "conversation", product=item,
            is_translated=True, preserve_checkout=True,
        )

    if direct_listing is not None:
        reply_locale = preferred_locale or detail_locale or shopping_reply_language(language, message)
        language = "si" if reply_locale == "si-Latn" else reply_locale
        if qualified_base_price:
            if amount := single_default_price(direct_listing):
                text = conversation_text("listing-named-price-not-base", reply_locale,
                                         product=direct_listing["name"], amount=money_text(amount))
                return respond(text, "product-answer", product=direct_listing, selected_product_id=direct_listing["id"],
                               is_translated=True, preserve_checkout=True)
            return respond(conversation_text("listing-base-price-unconfirmed", reply_locale),
                           "conversation", is_translated=True, preserve_checkout=True)
        if variant_ask:
            answer = variant_detail_text(direct_listing, variant_ask, reply_locale)
        elif specific_ask:
            answer = answer_specific_fact(direct_listing, specific_ask, reply_locale)
        else:
            answer = listing_detail_text(direct_listing, detail_topic, reply_locale)
        return respond(
            answer, "product-answer", product=direct_listing,
            selected_product_id=direct_listing["id"], is_translated=True,
        )

    if listing_repair:
        if listing_repair == "unmatched-name":
            reply_locale = preferred_locale or "en"
            language = coarse_language(reply_locale)
            return respond(conversation_text("listing-unmatched-price-link", reply_locale),
                           "conversation", is_translated=True, preserve_checkout=True)
        if listing_repair == "split-name":
            reply_locale = preferred_locale or detail_locale or shopping_reply_language(language, message)
            language = coarse_language(reply_locale)
            return respond(conversation_text("listing-ambiguous-name", reply_locale),
                           "conversation", is_translated=True)
        reply_locale = shopping_reply_language(language, message)
        if listing_repair == "unavailable":
            return respond(conversation_text("shown-item-unavailable", reply_locale),
                           "conversation", is_translated=True)
        # Keep the original slot IDs available for a reply by card number,
        # without re-showing, re-numbering, or selecting any seller product.
        if repair_topic and len(products_by_ids(products, repair_ids)) > 1:
            next_listing_question = {
                "topic": repair_topic, "locale": reply_locale, "choices": repair_ids[:MAX_LISTING_CHOICES],
                "expiresAt": datetime.now(timezone.utc) + timedelta(minutes=10),
            }
        key = "listing-which-card" if next_listing_question else "listing-which-model"
        return respond(conversation_text(key, reply_locale), "conversation", is_translated=True)

    if listing_question or listing_pick:
        topic = detail_topic if listing_question else listing_pending["topic"]
        reply_locale = (
            preferred_locale or (detail_locale or shopping_reply_language(language, message)
                                 if listing_question else listing_pending["locale"])
        )
        locale_code = "si" if reply_locale == "si-Latn" else reply_locale
        language = locale_code
        options = listing_shortlist if listing_question else listing_options
        item = next((product for product in options if product["id"] == listing_id), None)
        if item is not None:
            return respond(
                listing_detail_text(item, topic, reply_locale), "product-answer",
                product=item, selected_product_id=item["id"], is_translated=True,
            )
        if not options:
            return respond(conversation_text("shown-item-unavailable", reply_locale), "conversation", is_translated=True)
        next_listing_question = {
            "topic": topic, "locale": reply_locale, "choices": [p["id"] for p in options],
            "expiresAt": datetime.now(timezone.utc) + timedelta(minutes=10),
        }
        prompt = conversation_text(f"listing-{topic}-choice", reply_locale)
        numbered = "\n".join(f"{n}. {p['name']}" for n, p in enumerate(options, 1))
        return respond(f"{prompt}\n{numbered}", "show-category", response_products=options, is_translated=True)

    tapped_id = overview_id or (whatsapp_product_id if message == "show selected product" else None)
    if tapped_id:
        item = next((item for item in products if item["id"] == tapped_id), None)
        if not item:
            return respond(conversation_text("shown-item-unavailable", language), "conversation", is_translated=True)
        if pending and tapped_id in pending["choices"]:
            return compare_banks(pending["capacities"], {**pending["resolved"], pending["missing"]: tapped_id})
        return product_overview(item)

    if earlier_colour and followup:
        colour = earlier_colour[1]
        matches = [p for p in shown_products if any(
            normalized_phrase(value or "") == colour for value in
            [p.get("colourName"), *(v.get("size") for v in p.get("variants", []))])]
        if len(matches) == 1:
            return product_overview(matches[0])
        return respond("Which model did you mean?", "show-category" if matches else "conversation",
                       response_products=matches)
    if charging_comparison:
        watts = [charging_output(p) for p in shown_products]
        reply_language = shopping_reply_language(language, message)
        if len(watts) != len(shown_ids) or not all(watts):
            return respond(conversation_text("power-unknown", reply_language), "conversation", is_translated=True)
        leaders = [p for p, w in zip(shown_products, watts) if w == max(watts)]
        ratings = "\n".join(f"{p['name']} · {w:g}W" for p, w in zip(shown_products, watts))
        text = conversation_text("power-compare", reply_language, product=", ".join(p["name"] for p in leaders),
                                 watts=f"{max(watts):g}W")
        return respond(f"{text}\n{ratings}", "show-category", response_products=leaders,
                       selected_product_id=leaders[0]["id"] if len(leaders) == 1 else None, is_translated=True)
    # Only the next reply can accept an offer to look beyond the shown list.
    pending_search = session.get("alternativeSearch")
    if (current_state == "browsing" and pending_search and not whatsapp_button
            and pending_search["expiresAt"] > datetime.now(timezone.utc)):
        answer = lowered_message.rstrip(" .!?")
        if answer in {"no", "no thanks", "epa", "එපා", "வேண்டாம்"}:
            return respond(conversation_text("declined", language), "conversation", is_translated=True)
        if answer in {"ok", "okay", "yes", "yes please", "sure", "hari", "ow", "හරි", "ඔව්", "ஆம்", "சரி"}:
            ceiling = pending_search["ceilingMinor"]
            candidates = category_products(products, pending_search["category"])
            matches = priced_stock([p for p in products_with_features(candidates, pending_search["terms"])
                                    if p["id"] not in shown_ids], ceiling)
            key = "other-options" if matches else "no-other-options"
            return respond(conversation_text(key, pending_search["language"]),
                           "suggest-alternatives" if matches else "conversation",
                           response_products=matches[:MAX_RESPONSE_PRODUCTS], is_translated=True)
    focus_id = linked_product_id if new_product_link else session.get("detailProductId")
    if not focus_id and len(shown_ids) == 1:
        focus_id = shown_ids[0]
    focused_item = next((item for item in products if item["id"] == focus_id), None)
    if current_state == "browsing" and not whatsapp_button:
        # Only a whole overview request bypasses the classifier. Keep questions
        # like "tell me about Echo Pro battery life" on the feature path.
        about = re.fullmatch(r"(?:tell me (?:more )?about|(?:show|send)(?: me)? (?:the )?(?:full )?(?:description|details) (?:of|for)) (.+)", lowered_message.rstrip(" .!?"))
        if about:
            matches = find_matching_products(about[1], products)
            if len(matches) == 1 and message_is_only_a_product_name(about[1], matches[0]):
                return product_overview(matches[0])
        if focused_item and re.fullmatch(
            r"(?:(?:show me|send me|view|the|meke|meka|මේකේ|இதன்) )*(?:full |product |more )?"
            r"(?:description|details?|specs|specifications|info|[vw]isthara|විස්තර|விவரங்கள்)"
            r"(?: eka)?(?: ewanna| kiyanna| please| එවන්න| அனுப்பவும்)?[!?. ]*", lowered_message,
        ):
            return product_overview(focused_item)
    named_scope = corrected_category or find_category_request(catalogue_query, products, require_cue=False)
    points_to_list = not single_reference and refers_to_shown_products(message)
    ordinal = SHOWN_ORDINAL.match(lowered_message)
    named_items = []
    if shown_ids and (points_to_list or ordinal) and not whatsapp_button:
        model_query = catalogue_query
        for pattern in (*noise_features.values(), WATER_RESISTANCE):
            model_query = pattern.sub(" ", model_query)
        named_items = exact_product_mentions(model_query, products) if ordinal else products_the_customer_named(model_query, products)
    new_target = corrected_category or (
        named_scope and not any(item.get("categoryName") == named_scope for item in shown_products)
    ) or any(item["id"] not in shown_ids for item in named_items)
    short_charging_query = re.fullmatch(r"fast[- ]charging[?!. ]*", lowered_message)
    use_shown_scope = (
        current_state == "browsing" and not whatsapp_button and not new_target
        and (points_to_list or goal in ("compare", "most_features") or ai_intent.get("productScope") == "shown" or short_charging_query)
    )
    shown_query = " ".join(SHOWN_REFERENCE.sub(" ", catalogue_query).split()).strip(" ,.?!")
    referenced_product = None

    # A model code can identify an item outside the last list. Exclude specs such as 20k and 22W.
    if current_state == "browsing" and noise_features and not whatsapp_button and not ordinal:
        codes = {word for word in word_characters(message).split()
                 if re.fullmatch(r"[a-z]+\d+[a-z0-9]*", word)}
        models = [item for item in products if codes & set(word_characters(item["name"]).split())]
        if len(models) == 1 and not wants_a_comparison(message):
            referenced_product = models[0]
            use_shown_scope = False
            if len(noise_features) == 1 and re.fullmatch(
                r"[a-z]+\d+[a-z0-9]* (?:eke |eka )?(?:anc|enc)(?: nadda| thiyenawada| thiyenavada| da)?[?.! ]*",
                lowered_message,
            ):
                feature, pattern = next(iter(noise_features.items()))
                facts = product_description_lines(referenced_product, pattern)
                support = product_spec_support(facts, pattern)
                if len(support) == 1:
                    reply_language = shopping_reply_language(language, message)
                    label = "confirmed-feature" if True in support else "unsupported-feature"
                    text = conversation_text(label, reply_language, product=referenced_product["name"],
                                             feature=feature, fact=facts[0])
                    return respond(text, "product-answer", product=referenced_product,
                                   selected_product_id=referenced_product["id"], is_translated=True)

    # A single card can be the subject even when the model says "shown".
    if (focused_item and not referenced_product and current_state == "browsing" and not whatsapp_button
            and not (named_scope or ordinal or points_to_list or shopping_budget)
            and not exact_product_mentions(message, products)
            and (single_reference or re.search(r"\b(?:it|this|meka|meke|eken|idhu|ithu)\b|මේක|இது", lowered_message)
                 or re.fullmatch(r"(?:fast[- ]charg(?:ing|e)|water[- ]resistan(?:t|ce)|waterproof|anc|enc|battery life|playback|warranty|price|stock)[?!. ]*", lowered_message))):
        referenced_product = focused_item
        use_shown_scope = False

    # Keep positions stable if a formerly shown product is no longer available.
    if current_state == "browsing" and not whatsapp_button and not new_target:
        if ordinal and shown_ids:
            index = SHOWN_ORDINALS[ordinal[1].casefold()]
            match = products_by_ids(shown_products, shown_ids[index:index + 1])
            if not match:
                reply_locale = shopping_reply_language(language, message)
                return respond(conversation_text("shown-item-unavailable", reply_locale),
                               "conversation", is_translated=True)
            referenced_product = match[0]
            if not lowered_message[ordinal.end():].strip(" ?.!,") and not pending:
                return product_overview(referenced_product)

        if shown_products and CHEAPEST_SHOWN.fullmatch(shown_query):
            priced = [item for item in shown_products if item.get("sellingPriceMinor", 0) > 0]
            if priced:
                cheapest = min(priced, key=lambda item: item["sellingPriceMinor"])
                return respond(
                    conversation_text("shown-cheapest", language, product=cheapest["name"],
                                      amount=money_text(cheapest["sellingPriceMinor"])),
                    "show-category", response_products=[cheapest], selected_product_id=cheapest["id"],
                    is_translated=True,
                )

    # "20000mah ekak ona" specifies a capacity, not an order for the last item.
    # Keep named-model questions and explicit references on the product path.
    capacity = None
    if (current_state == "browsing" and "mah" in lowered_message and not whatsapp_button
            and not (referenced_product or points_to_list or exact_product_mentions(message, products))
            and not re.search(r"\b(?:it|this|meka|meke|is|does)\b|මේක|இது", lowered_message)):
        query = catalogue_query.replace(shopping_budget[0], "") if shopping_budget else catalogue_query
        terms = feature_terms(query, named_scope)
        if len(terms) == 1 and CAPACITY_TERM.fullmatch(terms[0]):
            capacity = terms[0]

    if current_state == "browsing" and not whatsapp_button:
        if lowered_message.rstrip(".! ") in {"thanks", "thank you", "thx", "sthuthi", "ස්තුතියි", "நன்றி", "nandri"}:
            return respond(conversation_text("thanks", language), "conversation", is_translated=True)

        # Keep a one-question budget exchange working even when both AI providers are down.
        budget_category = corrected_category or find_category_request(catalogue_query, products, require_cue=False)
        budget_match = shopping_budget or (
            WHATSAPP_AMOUNT.fullmatch(message) if preferences["needsBudget"] else None
        )
        if budget_match and not capacity and not use_shown_scope and (budget_reply or (
            not budget_category and not session.get("lastCategoryShown")
        )):
            budget = budget_amount(budget_match)
            category = budget_category or preferences["budgetCategory"] or session.get("lastCategoryShown")
            scope = category_products(products, category) if category in catalogue_categories(products) else products
            matches = sorted(
                within_budget(scope, budget_match),
                key=lambda item: item["sellingPriceMinor"],
            )
            features = preferences["features"]
            previous_category = preferences["budgetCategory"] or session.get("lastCategoryShown")
            if budget_category and budget_category != previous_category:
                features = [item for item in features if re.search(rf"\b{item}\b", lowered_message)]
            if features:
                matches = products_with_features(matches, features)
            preferences.update(budget=budget, ceilingMinor=budget_ceiling(budget_match), budgetCategory=category, features=features, needsBudget=not matches)
            return respond(
                conversation_text("budget-matches" if matches else "budget-missing", language,
                                  amount=money_text(budget_minor_amount(budget_match))),
                "show-category", response_products=matches[:MAX_RESPONSE_PRODUCTS], is_translated=True,
            )
        if budget_category and not shopping_budget and re.search(
            r"\b(?:cheap|affordable|low[- ]cost|budget|aduwata|malivu)\b", lowered_message,
        ):
            preferences.update(budgetCategory=budget_category, needsBudget=True)
            return respond(conversation_text("budget", language), "collect-budget", is_translated=True)

    if cart_summary and current_state in {
        "browsing", "awaiting-confirmation", *WHATSAPP_CART_EDIT_STATES,
    }:
        # Handle a clear cart correction without interpreting it as a name or address.
        cart_command = lowered_message.rstrip(".!? ")
        change = WHATSAPP_CART_CHANGE.fullmatch(cart_command)
        remove = WHATSAPP_CART_REMOVE.fullmatch(cart_command)
        if change or remove:
            name = change[1] if change else remove[1] or remove[2]
            if name in {"it", "this item", "that item", "the item", "the quantity"}:
                targets = cart_summary if len(cart_summary) == 1 else []
            else:
                targets = [line for line in cart_summary if line["productName"].casefold() == name]
            if len(targets) != 1:
                return respond(
                    conversation_text("cart-choose", language), "edit-cart", is_translated=True,
                )
            target = targets[0]
            quantity = (WHATSAPP_COUNTS.get(change[2]) or quantity_from_message(change[2])) if change else 0
            _, variant = find_variant(products, target["variantId"])
            cart, actual = set_variant_quantity(cart, target["variantId"], quantity, variant.get("availableStock", 0))
            if actual is None:
                return respond("That quantity is unavailable. Please try a smaller quantity.", "edit-cart")
            cart_summary = summarize_chat_cart(cart, products)
            update = conversation_text("cart-changed" if actual else "cart-removed", language,
                                       product=target["productName"], quantity=actual)
            next_state = current_state
            if not cart_summary:
                next_state = "browsing"
                customer_draft = {}
                update += f" {conversation_text('cart-empty', language)}"
            elif current_state == "awaiting-confirmation":
                # Require a fresh total and confirmation after the basket changes.
                next_state = "choosing-payment"
            if next_state in WHATSAPP_CART_EDIT_STATES:
                update += f" {conversation_text(next_state, language)}"
            return respond(update, "edit-cart", next_state=next_state, is_translated=True)

    noise_definition = re.fullmatch(r"what (?:is (?:anc|enc)|does (?:anc|enc) mean)[?!. ]*", lowered_message)
    if current_state == "browsing" and intent_is("general_question") and (
        not noise_features or noise_definition
    ) and not (
        is_delivery_fee_question(message) or is_delivery_time_question(message) or is_location_question(message)
        or exact_product_mentions(message, products) or referenced_product or points_to_list
        or named_scope or wants_a_recommendation(message) or wants_a_comparison(message)
    ):
        answer = generate_general_answer(message, language)
        if answer:
            return respond(answer, "conversation", is_translated=True)

    # Change only the requested field while a new order is being collected.
    # The return state keeps the customer in the same checkout flow instead of
    # starting name/phone/address collection from the beginning.
    if current_state.startswith("editing-draft-"):
        field = current_state.replace("editing-draft-", "", 1)
        return_state = session.get("editingReturnState") or "awaiting-confirmation"
        address = dict(customer_draft.get("address") or {})
        try:
            if field == "name":
                customer_draft["name"] = parse_customer_name(message)
            elif field == "phone":
                normalize_sri_lankan_phone(message)
                customer_draft["phoneNumber"] = message.strip()
            elif field == "address":
                customer_draft.setdefault("address", address)
                customer_draft["address"]["line1"] = required_text(
                    message.strip(), "Street address", 200,
                )
            elif field == "district":
                if not is_known_district(message):
                    raise ValueError("Please send one of Sri Lanka's 25 districts.")
                customer_draft.setdefault("address", address)
                customer_draft["address"]["district"] = district_display_name(message)
            elif field == "city":
                customer_draft.setdefault("address", address)
                customer_draft["address"]["city"] = parse_required_location(
                    message, "nearest city",
                )
            else:
                return respond(
                    "Which contact or delivery detail would you like to change?",
                    "edit-order",
                    next_state=return_state,
                )
        except ValueError as error:
            return respond(str(error), "edit-order", next_state=current_state)

        if return_state == "awaiting-confirmation":
            return respond(
                "Updated that detail. Reply 'confirm order' to submit this order, "
                "or tell me another detail to change.",
                "confirm-order",
                next_state="awaiting-confirmation",
            )

        next_state_after_edit = {
            "name": "collecting-phone",
            "phone": "collecting-secondary-phone",
            "address": "collecting-district" if not address.get("district") else "collecting-nearest-city",
            "district": "collecting-nearest-city",
            "city": "collecting-delivery-note",
        }.get(field, return_state)
        return respond(
            "Updated. " + {
                "name": "What is your Sri Lankan mobile number?",
                "phone": "Do you have a second phone number? Send it, or type 'skip'.",
                "address": "Which district should we deliver to?" if not customer_draft.get("address", {}).get("district") else "What is the nearest city?",
                "district": "What is the nearest city?",
                "city": "Do you have any extra delivery note? Type it, or type 'skip'.",
            }.get(field, "Please continue."),
            "edit-order",
            next_state=next_state_after_edit,
        )

    # Stock moved while the customer was deciding. Say so immediately, before
    # answering anything else: a changed order is more urgent than the question
    # they just asked, and silently shipping a different order is not an option.
    # The corrected cart is persisted by respond(), so this fires only once.
    if sold_out_variant_ids or reduced_lines:
        notes = [
            f"{describe_missing_variant(database, session['businessId'], variant_id, products)}"
            " has just sold out, so I removed it from your order."
            for variant_id in sold_out_variant_ids
        ]
        notes += [
            f"The requested quantity of {product['name']}"
            + (f" ({variant["size"]})" if variant.get("size") else "")
            + " is unavailable, so I removed that line."
            for product, variant in reduced_lines
        ]

        if cart_summary:
            notes.append(
                "The rest of your order is unchanged. Shall we continue?",
            )
            # Mid-checkout the collected details are still good, so stay put.
            next_stock_state = current_state
        else:
            notes.append("Your order is empty now. Would you like to choose something else?")
            next_stock_state = "browsing"
            customer_draft = {}

        return respond(
            " ".join(notes),
            "start-order",
            next_state=next_stock_state,
            response_products=(
                products[:MAX_RESPONSE_PRODUCTS] if not cart_summary else []
            ),
        )

    # A checkout interruption can contain contact details. Resolve locally and keep the draft.
    if cart_summary and current_state in WHATSAPP_CART_EDIT_STATES | {"awaiting-confirmation"} and not whatsapp_button:
        if re.fullmatch(
            r"(?:(?:ok|hari)[, ]+)?(?:(?:order eka|checkout eka) )?(?:continue|resume)"
            r"(?: karamu| karanna| checkout| my order| with my order)?[!. ]*|ඇණවුම දිගටම කරමු|ஆர்டரைத் தொடரவும்",
            lowered_message,
        ):
            text = conversation_text(current_state, shopping_reply_language(language, message))
            return respond(text, "conversation", is_translated=True)
        topic = match_store_policy_question(lowered_message)
        if not topic and is_delivery_time_question(message):
            topic = "deliveryTime"
        warranty = re.search(r"\bwarranty\b|වගකීම|உத்தரவாத", lowered_message)
        spec_patterns = [pattern for pattern in FEATURE_PATTERNS.values() if pattern.search(message)]
        if re.search(r"\b(?:playback|battery life|runtime|playtime)\b", lowered_message):
            spec_patterns.append(BATTERY_RUNTIME)
        if re.search(r"\b(?:battery capacity|capacity|mah)\b", lowered_message):
            spec_patterns.append(re.compile(r"\d[\d,]*\s*mAh\b", re.I))
        spec_patterns.extend(re.compile(rf"\b{word}\b", re.I)
                             for word in re.findall(r"\b(?:charging|bluetooth|codec|gps|display)\b", lowered_message))
        spec_question = spec_patterns and re.search(
            r"[?？]|\b(?:does|what|how|is it|thiyenawada|kochchara|kiyada|puluwanda|irukka)\b|තියෙන|කීය|இருக்கா", lowered_message)
        if topic or warranty or spec_question:
            checkout_language = shopping_reply_language(language, message)
            if re.search(r"\b(?:kochchara|kiyada|karanne|ekata|thiyenawada)\b", lowered_message):
                checkout_language = "si-Latn"
                language = "si"
            detail = policy_answers.get(topic)
            if warranty and not topic:
                lines = []
                for line in cart_summary:
                    item = products_by_ids(products, [line["productId"]])[0]
                    months = item.get("warrantyPeriodMonths")
                    if months:
                        lines.append(conversation_text("warranty-months", checkout_language,
                                                       product=item["name"], months=months))
                    else:
                        evidence = product_description_lines(item, re.compile(r"\bwarranty\b", re.I))
                        lines.append(f"{item['name']} · {evidence[0] if evidence else conversation_text('unknown', checkout_language)}")
                detail = "\n".join(lines)
            if spec_question and not (warranty or topic):
                targets = products_by_ids(products, list(dict.fromkeys(line["productId"] for line in cart_summary)))
                named = exact_product_mentions(message, products)
                lines = []
                for product in targets:
                    if named and product not in named:
                        continue
                    facts = [product_description_lines(product, pattern) for pattern in spec_patterns]
                    snippets = dict.fromkeys(group[0] if group else conversation_text("unknown", checkout_language)
                                             for group in facts)
                    lines.append(f"{product['name']} · {' '.join(snippets)}")
                detail = "\n".join(lines)
            if current_state == "awaiting-confirmation":
                customer_draft["explicitConfirmationRequired"] = True
            detail = detail or conversation_text("unknown", checkout_language)
            resume = conversation_text(current_state, checkout_language)
            return respond(f"{detail}\n\n{resume}", "conversation", is_translated=True)

    if current_state == "clarifying-scope":
        pending = session.get("pendingBudgetQuestion", "")
        wants_everything = any(
            phrase in lowered_message
            for phrase in ("any", "all", "everything", "whole", "සියලු", "எல்லா")
        )
        chosen = None if wants_everything else (
            find_category_request(message, products, require_cue=False)
            or session.get("lastCategoryShown")
        )
        scope = category_products(products, chosen) if chosen else products
        answer, named = catalogue_reply(
            f"{pending} {message}".strip(),
            scope or products,
            language,
            store_policies,
            conversation_history,
        )
        session_snapshot.reference.set({"pendingBudgetQuestion": ""}, merge=True)

        if answer:
            for marker in (MISSING_FACT_MARKER, ANSWERED_MARKER):
                answer = answer.replace(marker, "")
            return respond(
                answer.strip(),
                "show-category",
                next_state="browsing",
                response_products=named[:MAX_RESPONSE_PRODUCTS],
                is_translated=True,
            )

        current_state = "browsing"


    if warranty_freight_request:
        reply_locale = preferred_locale or shopping_reply_language(language, message)
        language = coarse_language(reply_locale)
        named = exact_product_mentions(message, products)
        if not named:
            selected_id = session.get("selectedProductId") or session.get("productId")
            named = products_by_ids(products, [selected_id]) if selected_id else []
        evidence = (warranty_courier_refund_evidence(named[0].get("description")) if len(named) == 1 else "")
        evidence = (evidence or warranty_courier_refund_evidence(policy_answers.get("warrantyClaim"),
                                                               warranty_scope=True)
                    or warranty_courier_refund_evidence(policy_answers.get("returns")))
        return respond(
            evidence or conversation_text("unknown", reply_locale),
            "conversation", is_translated=True, preserve_checkout=True,
        )

    if stored_return_request or sinhala_return_request:
        reply_locale = preferred_locale or return_policy_locale(message, shopping_reply_language(language, message))
        language = coarse_language(reply_locale)
        answer = (return_policy_text(stored_return_policy, reply_locale) if stored_return_request
                  else conversation_text("unknown", reply_locale))
        return respond(answer, "conversation", is_translated=True, preserve_checkout=True)

    if explicit_payment_policy:
        reply_language = shopping_reply_language(language, message)
        policy = policy_answers.get("paymentMethods")
        # Leave exact seller terms intact, particularly district, timing and
        # accepted-method restrictions. Unpublished is not the same as no COD.
        label = conversation_text("payment-policy" if policy else "payment-policy-unknown", reply_language)
        return respond(f"{label}\n\n{policy}" if policy else label, "conversation", is_translated=True)

    # A policy question can come up after a customer has viewed a product or placed an order.
    if current_state in {"browsing", "completed"} and not whatsapp_button and not order_number_in_message(message):
        policy_topic = match_store_policy_question(lowered_message)
        if not policy_topic and (intent_is("policy_question") or intent_is("delivery_quote")):
            policy_topic = ai_intent.get("policyTopic", "")
        if not policy_topic and is_delivery_time_question(message):
            policy_topic = "deliveryTime"
        use_delivery_quote = policy_topic in {"deliveryTime", "deliveryAreas"} and (
            current_state == "completed" or re.search(r"\b(?:fee|charge|cost|price|kiyada|gasthuwa|gaasthuwa)\b|ගාස්තු|கட்டணம்", lowered_message)
        )
        saved_answer = policy_answers.get(policy_topic)
        if not saved_answer and policy_topic == "openingHours":
            saved_answer = (business.get("storeLocation") or {}).get("openingHours")
        if (not use_delivery_quote and not (payment_purchase and policy_topic == "paymentMethods")
                and (saved_answer or ((policy_topic or intent_is("policy_question")) and store_policies))):
            policy_text = (
                f"Q: {STORE_POLICY_QUESTIONS[policy_topic]}\nA: {saved_answer}" if saved_answer else store_policies
            )
            answer = generate_catalogue_answer(message, [], language, policy_text, conversation_history)
            if answer:
                answer = answer.replace(ANSWERED_MARKER, "").replace(MISSING_FACT_MARKER, "").strip()
            if answer or saved_answer:
                return respond(answer or saved_answer, "conversation", is_translated=bool(answer))

    # A delivery-price question is answered before the order-status check below,
    # because "delivery" is also a tracking word. Checkout and completed states
    # are excluded so a mid-checkout question cannot derail the collected draft.
    pending_district = exact_district_label(message) if current_state == "quoting-district" else None
    # A classifier can recognize the intent, but only the shopper's words or
    # their saved address can establish the district used to quote a fee.
    named_district = pending_district or find_district_in_text(message)

    if current_state == "quoting-district" and not named_district:
        # That reply was not a district after all. Handle it as a normal message.
        current_state = "browsing"

    if current_state in {"browsing", "quoting-district"} and session.get(
        "status",
    ) != "completed" and (
        current_state == "quoting-district"
        or is_delivery_fee_question(message)
        or is_delivery_time_question(message)
        or intent_is("delivery_quote")
    ) and not (re.search(r"\bpower delivery\b", lowered_message)
               and not re.search(r"\b(?:shipping|courier|delivery fee)\b", lowered_message)):
        draft_address = customer_draft.get("address") or {}
        district = named_district or draft_address.get("district", "")

        # Which of the two they actually asked, remembered across the district
        # question. Answering "how long does delivery take" with a price, twice
        # in a row, reads as not listening - the question was never registered.
        if is_delivery_time_question(message) and not is_delivery_fee_question(
            message,
        ):
            customer_draft["deliveryQuestion"] = "time"
        elif is_delivery_fee_question(message) or intent_is("delivery_quote"):
            customer_draft.setdefault("deliveryQuestion", "fee")

        asked_about_time = customer_draft.get("deliveryQuestion") == "time"
        style_source = message
        if current_state == "quoting-district" and is_known_district(message.rstrip(" .!?？")):
            # A district name in Latin letters is not a request to switch from
            # Sinhala script to Singlish. Keep the style of the actual question.
            style_source = next((turn["text"] for turn in reversed(conversation_history)
                                 if turn.get("role") == "customer"), message)
        reply_language = shopping_reply_language(language, style_source)

        if not district:
            if is_meta_chat:
                return respond(conversation_text("district", reply_language), "collect-quote-district",
                               next_state="quoting-district", is_translated=True)
            # A short fee question such as "delivery fee eka kochcharada"
            # can still be unambiguously Singlish without an AI language guess.
            # Apply that cue only in this existing clarification, never over
            # an explicit reply-language choice.
            if not preferred_locale and reply_language == "en" and re.search(
                r"\b(?:eka|ekata)\s+(?:kochcharada|koccharada|kocharada|kiyada|keeyada)\b",
                style_source, re.I,
            ):
                reply_language, language = "si-Latn", "si"
            prompt_key = "delivery-district-time" if asked_about_time else "delivery-district-fee"
            return respond(
                conversation_text(prompt_key, reply_language),
                "collect-quote-district",
                next_state="quoting-district",
                is_translated=True,
            )

        # Quote one unit before checkout only when the available variants agree.
        item = referenced_product or focused_item
        if not item and not shown_ids:
            selected_id = session.get("selectedProductId") or session.get("productId")
            item = next((p for p in products if p["id"] == selected_id), None)
        named = exact_product_mentions(message, products)
        if named:
            item = named[0] if len(named) == 1 else None
        unit_weight = 0
        if item and not cart_summary:
            weights = {v.get("weightGrams") or item.get("weightGrams") or 0
                       for v in item.get("variants", []) if v.get("availableStock", 0) > 0}
            if not item.get("variants") and item.get("availableStock", 0) > 0:
                weights = {item.get("weightGrams") or 0}
            if len(weights) == 1:
                unit_weight = weights.pop()
        quote = delivery_quote(
            database,
            session["businessId"],
            district,
            unit_weight or cart_weight_grams(cart_summary),
        )

        if not quote:
            if reply_language != "en":
                return respond(conversation_text("delivery-no-rate", reply_language,
                                                 district=district_display_name(district)),
                               "show-delivery-quote", next_state="browsing", is_translated=True)
            return respond(
                "The seller has not set up a courier yet, so I cannot quote a "
                "delivery fee for that district.",
                "show-delivery-quote",
                next_state="browsing",
            )

        # Remember the district so checkout does not ask for it a second time.
        customer_draft["address"] = {
            "line1": "",
            "line2": "",
            "city": "",
            "postalCode": "",
            **draft_address,
            "district": quote["district"],
        }
        if unit_weight > 0 and not quote["isEstimate"]:
            rates = delivery_rates_message(quote, reply_language)
            days = quote.get("averageDeliveryDays")
            if days or asked_about_time:
                timing = conversation_text("delivery-time" if days else "delivery-time-unknown", reply_language,
                                           days=days, district=quote["district"])
                rates = f"{timing} {rates}" if asked_about_time else f"{rates} {timing}"
            total = conversation_text("delivery-one", reply_language, product=item["name"],
                                      district=quote["district"], amount=money_text(quote["deliveryFeeMinor"]))
            return respond(f"{rates}\n\n{total}", "show-delivery-quote", next_state="browsing", is_translated=True)
        if is_meta_chat:
            # Use the courier calculation without passing the district to the AI provider.
            estimate = quote["isEstimate"]
            fee = conversation_text("delivery-estimate" if estimate else "delivery-total", reply_language,
                                    district=quote["district"], amount=money_text(quote["deliveryFeeMinor"]))
            days = quote.get("averageDeliveryDays")
            timing = conversation_text("delivery-time" if days else "delivery-time-unknown", reply_language,
                                       days=days, district=quote["district"])
            text = f"{timing} {fee}" if asked_about_time else f"{fee} {timing}" if days else fee
            return respond(text, "show-delivery-quote", next_state="browsing", is_translated=True)
        return respond(
            delivery_quote_message(quote, asked_about_time, language=reply_language),
            "show-delivery-quote",
            next_state="browsing",
            is_translated=reply_language != "en",
        )

    # Once an order is submitted, normal conversation stays attached to that
    # order. Do not treat "ok", "thanks" or a status question as a brand-new
    # shopping session. A new catalogue is shown only when the customer clearly
    # asks to place another order.
    # A guest who ordered and came back later has no session link to that order.
    # Naming its number starts a phone check, which is the only thing standing
    # between a guessed order number and someone else's delivery address.
    named_order_number = order_number_in_message(message)

    if current_state == "verifying-order":
        pending_order_number = session.get("pendingOrderNumber", "")
        attempts = int(session.get("orderVerificationAttempts", 0)) + 1
        locale = verification_locale()

        if named_order_number and named_order_number != pending_order_number:
            # They corrected the number rather than answering with a phone.
            pending_order_number = named_order_number
            attempts = 0

        verified_order = find_order_by_number(
            database,
            session["businessId"],
            pending_order_number,
            message,
        )

        if verified_order:
            session_snapshot.reference.set(
                {
                    "orderId": verified_order["id"],
                    # Without this the order leaves the notification list as
                    # soon as a newer one replaces `orderId`, and its status
                    # updates stop reaching the chat.
                    "orderIds": firestore.ArrayUnion([verified_order["id"]]),
                    "pendingOrderNumber": "",
                    "orderVerificationAttempts": 0,
                    "orderVerificationLocale": "",
                    "updatedAt": firestore.SERVER_TIMESTAMP,
                },
                merge=True,
            )
            return respond_order_status(verified_order, locale=locale)

        if attempts >= MAX_ORDER_VERIFICATION_ATTEMPTS:
            session_snapshot.reference.set(
                {"pendingOrderNumber": "", "orderVerificationAttempts": 0, "orderVerificationLocale": ""},
                merge=True,
            )
            return respond_order_verification("exhausted", locale)

        session_snapshot.reference.set(
            {
                "pendingOrderNumber": pending_order_number,
                "orderVerificationAttempts": attempts,
                "orderVerificationLocale": locale,
            },
            merge=True,
        )
        # One message for "no such order" and for "wrong phone", so the reply
        # cannot be used to discover which order numbers exist.
        return respond_order_verification("retry", locale, pending_order_number)

    if named_order_number:
        # An order this session placed needs no re-verification. Without this
        # the customer could only ever ask about their newest order.
        owned_order = session_order_by_number(database, session, named_order_number)

        # Sessions written before `orderIds` existed carry only the single
        # linked order, and it is not in the list to be found.
        if not owned_order and session.get("orderId"):
            linked_order = latest_order_for_session(database, session)

            if linked_order and str(
                linked_order.get("orderNumber", ""),
            ).casefold() == named_order_number.casefold():
                owned_order = linked_order

        if owned_order:
            return respond_order_status(owned_order)

        # Anything else is someone else's number until the phone matches.
        locale = verification_locale()
        session_snapshot.reference.set(
            {
                "pendingOrderNumber": named_order_number,
                "orderVerificationAttempts": 0,
                "orderVerificationLocale": locale,
            },
            merge=True,
        )
        return respond_order_verification("initial", locale, named_order_number)

    # Cancelling is irreversible and releases stock, so it needs the customer's
    # own order, an explicit confirmation, and a status the seller's own rules
    # still allow. Only a session that already proved ownership - by placing the
    # order or by passing the phone check - can reach this.
    if current_state == "confirming-cancel":
        if whatsapp_button or not confirms_cancellation(message):
            return cancellation_reply("declined")
        pending_id = session.get("pendingCancelOrderId")
        if not isinstance(pending_id, str) or not pending_id or pending_id != session.get("orderId"):
            return cancellation_reply("mismatch")
        cancel_order = latest_order_for_session(database, session)
        if not cancel_order or cancel_order["id"] != pending_id:
            return cancellation_reply("mismatch")

        try:
            update_order_status(
                database,
                session["businessId"],
                pending_id,
                f"public-chat:{session_id}",
                {
                    "status": "cancelled",
                    "note": "Cancelled by the customer in the storefront chat.",
                },
            )
        except ApiError as error:
            if error.code == "chat_cancellation_mismatch":
                return cancellation_reply("mismatch")
            if error.code in {"chat_cancellation_advanced", "invalid_status_transition"}:
                # The affirmative request still belongs to this confirmed
                # session, but the merchant must handle the changed order.
                notify_seller_attention(
                    database, session_snapshot.reference, session["businessId"],
                    f"Customer asked to cancel {cancel_order.get('orderNumber', '')}",
                )
                return cancellation_reply("advanced", cancel_order)
            return cancellation_reply("failed", cancel_order)

        notify_seller_attention(
            database, session_snapshot.reference, session["businessId"],
            f"Customer cancelled {cancel_order.get('orderNumber', '')} in chat",
        )
        return cancellation_reply("cancelled", cancel_order)

    # Skip the pending selection before interpreting whole-order cancellation.
    if current_state == "awaiting-item-quantity" and " ".join(word_characters(message).split()) in {
        "skip", "cancel", "cancel item", "cancel this item", "අවලංගු", "අවලංගු කරන්න", "ரத்து", "ரத்து செய்",
    }:
        return respond(
            "I skipped that item. Would you like to choose something else?",
            "start-order",
            next_state="browsing",
            pending_variant_id=None,
        )

    # A customer who wants out must not be trapped by the question. Cancelling
    # falls through to the handler below rather than being re-asked how they
    # would like to pay for an order they are trying to abandon.
    passive_order_request = passive_order_action(message)
    explicit_order_edit = explicit_order_escalation(message, "edit")
    wants_to_cancel = not (passive_order_request or explicit_order_edit) and (
        is_cancel_order_request(message) or intent_is("cancel_order")
    )

    # "Cancel my order" while a draft is open means "do not place this one".
    # `orderId` stays set forever after a customer's first order, so keying off
    # it alone offered to cancel a delivered order while they were still
    # choosing items - the opposite of what was asked.
    has_open_draft = bool(cart_summary) or current_state in DRAFT_IN_PROGRESS_STATES

    if wants_to_cancel and has_open_draft:
        cart = []
        cart_summary = []
        customer_draft = {}
        placed_order_hint = (
            " Your earlier order is not affected - tell me its number if you "
            "want to change that one."
            if session.get("orderId")
            else ""
        )
        return respond(
            "I have cleared the items you were choosing, so nothing has been "
            f"ordered.{placed_order_hint} Would you like to start again?",
            "start-order",
            next_state="browsing",
            response_products=products[:MAX_RESPONSE_PRODUCTS],
        )

    # Above the collecting-* states as well as product resolution. Those states
    # read the message literally - it is meant to BE the name or the phone
    # number - so "show my cart" was being saved as the customer's name. It is
    # matched by phrase because no intent is classified there.
    if any(phrase in lowered_message for phrase in CART_PHRASES) or intent_is(
        "show_cart",
    ):
        # Reading the cart back is not a step in the conversation, so the state
        # is left exactly where it was.
        return respond(
            cart_contents_message(cart_summary),
            "show-cart",
            next_state=current_state,
        )

    if current_state == "choosing-payment" and not is_cancel_order_request(message):
        chosen = payment_choice_from_message(message, ai_intent)

        if not chosen:
            return respond(
                "Sorry, I did not catch that. Reply 'cash on delivery', 'full "
                "bank transfer', or 'half bank transfer'.",
                "choose-payment",
                next_state="choosing-payment",
            )

        if is_meta_chat and chosen != "cod":
            business = database.collection("businesses").document(session["businessId"]).get().to_dict() or {}
            if not bank_details_for_display(business.get("bankDetails")).get("accountNumber"):
                return respond("This store currently accepts cash on delivery. Reply 'cash on delivery' to continue.",
                               "choose-payment", next_state="choosing-payment")

        address = customer_draft["address"]
        quote = delivery_quote(
            database, session["businessId"], address["district"], cart_weight_grams(cart_summary),
        )
        if not quote:
            return respond(
                "Delivery isn’t available right now, so no order was placed. Please try again later.",
                "checkout-delivery-unavailable", preserve_checkout=True,
            )

        customer_draft["paymentChoice"] = chosen
        if chosen == "bank-half":
            customer_draft["depositChoice"] = "part"
        elif chosen == "bank-full":
            customer_draft["depositChoice"] = "full"
        else:
            customer_draft.pop("depositChoice", None)

        subtotal_minor = sum(item["lineTotalMinor"] for item in cart_summary)
        # The customer approves both the price and the named courier.
        customer_draft["confirmedAmounts"] = {
            "subtotalMinor": subtotal_minor,
            "deliveryFeeMinor": quote["deliveryFeeMinor"],
            "courierId": quote["courierId"],
        }
        quote_locale = payment_reply_locale(
            message, stored=session.get("replyLocale") or language, preferred=preferred_locale,
        )
        language = coarse_language(quote_locale)
        return respond(
            checkout_preview_text(cart_summary, customer_draft, quote, subtotal_minor, quote_locale),
            "confirm-order",
            next_state="awaiting-confirmation",
            is_translated=True,
            remember_reply_for_ai=False,
            publish_checkout_quote=True,
        )


    # ---- Review collection, after delivery -------------------------------
    # The seller marking an order delivered invites the customer to review it
    # (see `chat_event_service`). Ownership was proved by placing the order, so
    # no phone check is repeated here - `write_order_review` still enforces the
    # delivered gate and the one-review-per-order rule.
    if current_state in REVIEW_STATES:
        review_draft = dict(session.get("reviewDraft") or {})
        order_reference = (
            database.collection("businesses")
            .document(session["businessId"])
            .collection("orders")
            .document(review_draft.get("orderId") or "__missing__")
        )
        order_snapshot = order_reference.get()

        def end_review(text):
            session_snapshot.reference.set(
                {"reviewDraft": {}},
                merge=True,
            )
            return respond(text, "prompt", next_state="completed")

        def save_draft(changes, text, action, next_state):
            review_draft.update(changes)
            session_snapshot.reference.set(
                {"reviewDraft": review_draft},
                merge=True,
            )
            return respond(text, action, next_state=next_state)

        def submit(product_id, rating, review_text):
            """Write one review, and turn a rejection into a plain sentence."""
            try:
                write_order_review(
                    database,
                    session["businessId"],
                    order_snapshot,
                    {
                        "orderNumber": order_snapshot.to_dict().get("orderNumber", ""),
                        "normalizedPhone": order_snapshot.to_dict()
                        .get("customerSnapshot", {})
                        .get("normalizedPhone", ""),
                        "productId": product_id,
                        "reviewText": review_text,
                        "rating": rating,
                        "media": [
                            {"type": "image", "url": url}
                            for url in (review_draft.get("media") or [])
                        ],
                    },
                    # Chat photos are already uploaded, so no Cloudinary
                    # credentials are needed on this path.
                    {},
                )
                return ""
            except ApiError as error:
                return error.message

        if not order_snapshot.exists:
            return end_review(
                "I could not find that order any more, so I cannot record a "
                "review for it. Is there anything else I can help with?",
            )

        order_items = order_snapshot.to_dict().get("items", [])

        # "Skip" has to work at every step. A review nobody wants to write must
        # not trap the customer in a loop of questions.
        if wants_to_skip(message) and current_state != "collecting-review-photo":
            return end_review(
                "No problem, thank you for shopping with us. Tell me if you "
                "need anything else.",
            )

        if current_state == "collecting-review-product":
            chosen = next(
                (
                    item
                    for item in order_items
                    if str(item.get("productName", "")).casefold()
                    in message.casefold()
                ),
                None,
            )
            index = re.search(r"\b([1-9])\b", message)

            if not chosen and index and int(index.group(1)) <= len(order_items):
                chosen = order_items[int(index.group(1)) - 1]

            if not chosen:
                return respond(
                    "Which item shall I record the review for? "
                    + ", ".join(
                        f"{position}. {item.get('productName', 'item')}"
                        for position, item in enumerate(order_items, start=1)
                    ),
                    "collect-review-product",
                    next_state="collecting-review-product",
                )

            return save_draft(
                {"productId": chosen.get("productId", "")},
                f"How would you rate the {chosen.get('productName', 'item')} "
                "out of 5?",
                "collect-review-rating",
                "collecting-review-rating",
            )

        if current_state == "collecting-review-rating":
            rating = parse_star_rating(message)

            if not rating:
                return respond(
                    "Please send a number from 1 to 5, where 5 is excellent.",
                    "collect-review-rating",
                    next_state="collecting-review-rating",
                )

            return save_draft(
                {"rating": rating},
                f"Thank you, {rating} out of 5. What did you think of it? "
                "A sentence is plenty, or say skip.",
                "collect-review-text",
                "collecting-review-text",
            )

        if current_state == "collecting-review-text":
            return save_draft(
                {"reviewText": message.strip()[:2000]},
                "Would you like to add a photo of it? Send the picture, or "
                "say done.",
                "collect-review-photo",
                "collecting-review-photo",
            )

        if current_state == "collecting-review-photo":
            # Photos arrive through the image endpoint, not as text. Any text
            # here means the customer is finished adding them.
            failure = submit(
                review_draft.get("productId", ""),
                review_draft.get("rating", 5),
                review_draft.get("reviewText") or "No comment.",
            )

            if failure:
                return end_review(failure)

            return save_draft(
                {"media": [], "reviewText": "", "productId": ""},
                "Thank you, your review has been sent to the seller. One last "
                "thing - how would you rate the service overall, out of 5?",
                "collect-seller-rating",
                "collecting-review-seller-rating",
            )

        if current_state == "collecting-review-seller-rating":
            rating = parse_star_rating(message)

            if not rating:
                return respond(
                    "Please send a number from 1 to 5 for the service.",
                    "collect-seller-rating",
                    next_state="collecting-review-seller-rating",
                )

            failure = submit("", rating, f"Rated {rating} out of 5 for service.")
            return end_review(
                failure
                or "Thank you. Both reviews are with the seller and will "
                "appear on the store once approved.",
            )

    # A customer may correct any contact field while checkout is in progress.
    # Restarting the deterministic collection prevents a sentence such as
    # "change my phone" from being stored as a name or address.
    detail_change_words = {"change", "edit", "correct", "wrong", "update", "modify"}
    detail_change_tokens = set(word_characters(lowered_message).split())
    if (
        current_state in DRAFT_IN_PROGRESS_STATES
        and bool(detail_change_words & detail_change_tokens)
    ):
        requested_detail = requested_customer_detail(message)
        if requested_detail:
            session_snapshot.reference.set(
                {"editingReturnState": current_state},
                merge=True,
            )
            prompts = {
                "name": "What is the new full name?",
                "phone": "What is the new Sri Lankan mobile number?",
                "address": "What is the new street address?",
                "district": "What is the new delivery district?",
                "city": "What is the new nearest city?",
            }
            return respond(
                prompts[requested_detail],
                "edit-order",
                next_state=f"editing-draft-{requested_detail}",
            )

        customer_draft = {}
        return respond(
            "No problem. Let us collect the delivery details again so I can use "
            "your corrected information. What is your full name?",
            "collect-name",
            next_state="collecting-name",
        )

    if current_state == "collecting-name":
        try:
            customer_draft["name"] = parse_customer_name(message)
        except ValueError as error:
            return respond(str(error), "collect-name", next_state="collecting-name")

        return respond(
            "Thanks, VENDLY_PRIVATE_NAME. What is your Sri Lankan mobile "
            "number? Example: 077 123 4567.",
            "collect-phone",
            next_state="collecting-phone",
            private_values={"VENDLY_PRIVATE_NAME": customer_draft["name"]},
        )

    if current_state == "collecting-phone":
        try:
            normalize_sri_lankan_phone(message)
        except ValueError as error:
            return respond(str(error), "collect-phone", next_state="collecting-phone")

        customer_draft["phoneNumber"] = message.strip()
        return respond(
            "Do you have a second phone number? Send it, or type 'skip' if you "
            "only have one number.",
            "collect-secondary-phone",
            next_state="collecting-secondary-phone",
        )

    if current_state == "collecting-secondary-phone":
        if is_optional_phone_skip(message):
            customer_draft["secondaryPhoneNumber"] = ""
        else:
            try:
                normalize_sri_lankan_phone(message)
            except ValueError as error:
                return respond(
                    f"{error} Send a valid second number, or type 'skip' to "
                    "continue with one number.",
                    "collect-secondary-phone",
                    next_state="collecting-secondary-phone",
                )
            customer_draft["secondaryPhoneNumber"] = message.strip()

        return respond(
            "Please send your street address (for example: No. 45 Park Road).",
            "collect-address",
            next_state="collecting-address",
        )

    if current_state == "collecting-address":
        try:
            address_line = required_text(message.strip(), "Street address", 200)
        except ValueError as error:
            return respond(
                str(error),
                "collect-address",
                next_state="collecting-address",
            )

        # A district captured during a delivery quote is not asked for again.
        quoted_district = (customer_draft.get("address") or {}).get("district", "")
        customer_draft["address"] = {
            "line1": address_line,
            "line2": "",
            "city": "",
            "district": quoted_district,
            "postalCode": "",
        }

        if quoted_district:
            return respond(
                "Thanks. I already have VENDLY_PRIVATE_DISTRICT as your delivery "
                "district. What is the nearest city?",
                "collect-nearest-city",
                next_state="collecting-nearest-city",
                private_values={"VENDLY_PRIVATE_DISTRICT": quoted_district},
            )

        return respond(
            "Which district should we deliver to?",
            "collect-district",
            next_state="collecting-district",
        )

    if current_state == "collecting-district":
        # Only a recognised district can be accepted. An unknown spelling would
        # silently fall back to the courier's common price and misquote the fee.
        if not is_known_district(message):
            return respond(
                "I could not recognise that district. Please send one of Sri "
                "Lanka's 25 districts, for example Colombo, Gampaha or Jaffna.",
                "collect-district",
                next_state="collecting-district",
            )

        customer_draft["address"]["district"] = district_display_name(message)
        return respond(
            "What is the nearest city?",
            "collect-nearest-city",
            next_state="collecting-nearest-city",
        )

    if current_state == "collecting-nearest-city":
        try:
            customer_draft["address"]["city"] = parse_required_location(
                message, "nearest city"
            )
        except ValueError as error:
            return respond(
                str(error),
                "collect-nearest-city",
                next_state="collecting-nearest-city",
            )

        return respond(
            "Do you have any extra delivery note? Type it, or type 'skip' if "
            "there is no note.",
            "collect-delivery-note",
            next_state="collecting-delivery-note",
        )

    if current_state == "collecting-delivery-note":
        customer_draft["deliveryNote"] = "" if is_optional_phone_skip(message) else message.strip()

        # Payment is settled before the summary, so the order the customer
        # approves states how they intend to pay. Asked after it, they would be
        # confirming terms that were not yet decided.
        return respond(
            "Last thing - how would you like to pay? Reply 'cash on delivery', "
            "'full bank transfer' to send the whole amount now, or 'half bank "
            "transfer' to send part now and pay the rest to the courier.",
            "choose-payment",
            next_state="choosing-payment",
        )

    if (
        current_state not in {"browsing", "clarifying-scope", "quoting-district"}
        and customer_draft.get("paymentMethod") == "deposit"
        and not customer_draft.get("depositChoice")
        and deposit_choice(message)
        and not is_deposit_request(message)
    ):
        customer_draft["depositChoice"] = deposit_choice(message)
        amount_text = (
            "the full amount"
            if customer_draft["depositChoice"] == "full"
            else "part of the total, with the balance on delivery"
        )
        return respond(
            f"Noted - you are sending {amount_text}. I have put that on your "
            "order so the seller can check for your transfer. Send a photo of "
            "the bank slip here once you have paid.",
            "show-bank-details",
            next_state=current_state,
        )

    # "Receiver eka koheda?" can ask where a part sits inside a named model.
    if (is_location_question(message) or intent_is("location_question")) and not (
        (referenced_product or exact_product_mentions(message, products))
        and not re.search(r"\b(?:shop|store|showroom|pickup|pick up|address)\b|කඩේ|සාප්පුව|கடை", lowered_message)
    ):
        return respond(
            store_location_message(
                business.get("storeLocation"),
                business.get("name", "This store"),
                language=shopping_reply_language(language, message),
                pickup=_has_phrase(message, PICKUP_QUESTION_PHRASES),
                pickup_note=published_pickup_note(policy_answers, policy_notes),
            ),
            "show-store-location",
            next_state=current_state,
            is_translated=True,
        )

    if not payment_purchase and (transfer_question or intent_is("payment_question")):
        # A provider-inferred payment topic is not permission to retrieve bank
        # credentials or to change the shopper's payment method.
        reply_locale = payment_reply_locale(message, stored=language, preferred=preferred_locale)
        language = coarse_language(reply_locale)
        policy = safe_public_payment_policy(policy_answers.get("paymentMethods"))
        answer = (f"{conversation_text('payment-policy', reply_locale)}\n\n{policy}" if policy
                  else details_after_checkout(reply_locale, private_link=is_meta_chat,
                                              confirmed_order=current_state == "completed" and bool(session.get("orderId"))))
        return respond(answer, "conversation", is_translated=True,
                       preserve_checkout=True, remember_reply_for_ai=False)

    if wants_to_cancel and session.get("orderId"):
        order_to_cancel = latest_order_for_session(database, session)
        current_order_status = (order_to_cancel or {}).get(
            "fulfilmentStatus",
            "",
        )

        if not order_to_cancel or order_to_cancel.get("id") != session["orderId"]:
            return cancellation_reply("mismatch")

        if current_order_status not in CUSTOMER_CANCELLABLE_STATUSES:
            queued = queue_blocked_order_request(order_to_cancel, "cancel")
            return respond_order_change("blocked-cancel", order_to_cancel, queued=queued)

        return cancellation_reply("prompt", order_to_cancel, ask=True)

    # Customer edits are allowed only while the order is still waiting for the
    # seller. The status is checked again by update_order so a seller
    # confirmation racing this request wins safely.
    if current_state in {
        "editing-order",
        "editing-name",
        "editing-phone",
        "editing-address",
        "editing-district",
        "editing-city",
    }:
        if passive_order_request:
            return respond_order_change("no-action", {})
        editable_order = latest_order_for_session(database, session)
        if not editable_order:
            return respond(
                "I could not find that order. Please contact the seller directly.",
                "show-order-info",
                next_state="completed",
            )

        if editable_order.get("fulfilmentStatus") != "needs-confirmation":
            queued = queue_blocked_order_request(editable_order, "edit", selecting_field=current_state == "editing-order")
            return respond_order_change("blocked", editable_order, queued=queued)

        if current_state == "editing-order":
            if lowered_message in {"done", "finish", "finished", "save", "continue"}:
                return respond_order_change("edited", editable_order)

            field_state = None
            if any(word in detail_change_tokens for word in {"name"}):
                field_state = "editing-name"
            elif any(word in detail_change_tokens for word in {"phone", "mobile", "number"}):
                field_state = "editing-phone"
            elif "address" in detail_change_tokens or "street" in detail_change_tokens:
                field_state = "editing-address"
            elif "district" in detail_change_tokens:
                field_state = "editing-district"
            elif any(word in detail_change_tokens for word in {"city", "town"}):
                field_state = "editing-city"

            if not field_state:
                return respond(
                    "You can change the name, phone number, street address, "
                    "district, or nearest city. Tell me which one to change, "
                    "or reply 'done'.",
                    "edit-order",
                    next_state="editing-order",
                )

            prompts = {
                "editing-name": "What is the new full name?",
                "editing-phone": "What is the new Sri Lankan mobile number?",
                "editing-address": "What is the new street address?",
                "editing-district": "What is the new delivery district?",
                "editing-city": "What is the new nearest city?",
            }
            return respond(prompts[field_state], "edit-order", next_state=field_state)

        field = current_state.replace("editing-", "")
        order_address = dict(editable_order.get("deliveryAddress") or {})
        changes = {}
        try:
            if field == "name":
                value = parse_customer_name(message)
                changes["customerName"] = value
                customer_draft["name"] = value
            elif field == "phone":
                normalize_sri_lankan_phone(message)
                value = message.strip()
                changes["phoneNumber"] = value
                customer_draft["phoneNumber"] = value
            elif field == "address":
                value = required_text(message.strip(), "Street address", 200)
                order_address["line1"] = value
                changes["deliveryAddress"] = order_address
                customer_draft["address"] = order_address
            elif field == "district":
                if not is_known_district(message):
                    raise ValueError("Please send one of Sri Lanka's 25 districts.")
                value = district_display_name(message)
                order_address["district"] = value
                changes["deliveryAddress"] = order_address
                customer_draft["address"] = order_address
            else:
                value = parse_required_location(message, "nearest city")
                order_address["city"] = value
                changes["deliveryAddress"] = order_address
                customer_draft["address"] = order_address
        except ValueError as error:
            return respond(str(error), "edit-order", next_state=current_state)

        try:
            update_order(
                database,
                session["businessId"],
                editable_order["id"],
                f"public-chat:{session_id}",
                changes,
                editable_statuses=CUSTOMER_CANCELLABLE_STATUSES,
            )
        except ApiError as error:
            if error.code == "order_not_editable":
                return respond_order_change("blocked", editable_order)
            raise

        return respond(
            "Updated. You can change another detail, or reply 'done' to keep "
            "the order as updated.",
            "order-updated",
            next_state="editing-order",
        )

    # The keyword list matches broad words like "deliver" and "shipping", so on
    # its own it hijacks browsing questions ("how long is delivery?") into an
    # order-status reply whenever the customer has any past order. It is trusted
    # only once an order exists in this conversation, or when the customer names
    # an order number. The classifier's verdict is trusted anywhere.
    # Naming an order number is a status enquiry on its own - "VD-000001
    # kohomada?" carries no keyword from the list. Anything vaguer is trusted
    # only once this conversation actually has an order attached to it.
    keyword_status_enquiry = bool(named_order_number) or (
        is_order_enquiry(lowered_message)
        and (
            current_state == "completed"
            or session.get("status") == "completed"
            or session.get("orderId")
        )
    )

    latest_order = None
    if not explicit_order_edit and (keyword_status_enquiry or intent_is("order_status")):
        latest_order = latest_order_for_session(database, session)
        if latest_order:
            session_snapshot.reference.set(
                {
                    "orderId": latest_order["id"],
                    "orderIds": firestore.ArrayUnion([latest_order["id"]]),
                    "status": "completed",
                    "state": "completed",
                    "updatedAt": firestore.SERVER_TIMESTAMP,
                },
                merge=True,
            )
            return respond_order_status(latest_order)

    if current_state == "completed" or session.get("status") == "completed":
        change_request = not passive_order_request and (
            explicit_order_edit
            or intent_is("change_order")
            or "change order" in lowered_message
            or "edit order" in lowered_message
            or "modify order" in lowered_message
            or "change details" in lowered_message
        )
        if change_request:
            editable_order = latest_order_for_session(database, session)
            if not editable_order:
                return respond(
                    "I could not find that order. Please contact the seller directly.",
                    "show-order-info",
                    next_state="completed",
                )
            if editable_order.get("fulfilmentStatus") != "needs-confirmation":
                queued = queue_blocked_order_request(editable_order, "edit")
                return respond_order_change("blocked", editable_order, queued=queued)
            return respond(
                "Your order is still waiting for seller confirmation. You can "
                "change the name, phone number, street address, district, or "
                "nearest city. Which detail should I change? Reply 'done' when "
                "finished.",
                "edit-order",
                next_state="editing-order",
            )

        starts_new_order = is_explicit_new_order_request(lowered_message) or intent_is(
            "new_order",
        )

        if starts_new_order:
            cart = []
            cart_summary = []
            customer_draft = {}
            session_snapshot.reference.update(
                {
                    "status": "active",
                    "updatedAt": firestore.SERVER_TIMESTAMP,
                },
            )
            # Same rule as any other catalogue request: on a large catalogue,
            # ask what they need instead of dumping every product and making
            # the customer scroll it on a phone.
            new_order_categories = catalogue_categories(products)

            if len(products) > BROWSABLE_CATALOGUE_SIZE and new_order_categories:
                return respond(
                    "Of course. What kind of product are you looking for this "
                    "time? Choose one of these, or tell me what you need: "
                    f"{', '.join(new_order_categories)}.",
                    "show-categories",
                    next_state="browsing",
                    response_categories=new_order_categories,
                    selected_product_id=(
                        None if not session.get("productId") else "unchanged"
                    ),
                )

            return respond(
                "Of course. Here is the catalogue for your new order. Choose a "
                "product to see its details and available sizes.",
                "start-another-order",
                next_state="browsing",
                response_products=products,
                selected_product_id=(
                    None if not session.get("productId") else "unchanged"
                ),
            )

        return respond_order_status(latest_order_for_session(database, session))

    # The customer was asked which variant of a named product they want.
    if current_state == "awaiting-variant":
        pending_product = next(
            (
                item
                for item in products
                if item.get("id") == session.get("selectedProductId")
            ),
            None,
        )
        chosen_variant = (
            match_variant_in_message(pending_product, message)
            or choose_variant(pending_product, ai_intent.get("sizeQuery", ""))
            if pending_product
            else None
        )

        if chosen_variant:
            wanted_quantity = quantity_from_message(
                message,
                ai_intent.get("quantity"),
            )
            label = (
                f" ({chosen_variant['size']})" if chosen_variant.get("size") else ""
            )

            # Never assume one. The quantity question is the same one every
            # other route through the order asks.
            if wanted_quantity <= 0:
                return respond(
                    f"How many {pending_product['name']}{label} would you "
                    "like? Send a number, for example 2.",
                    "collect-item-quantity",
                    next_state="awaiting-item-quantity",
                    product=pending_product,
                    pending_variant_id=chosen_variant["id"],
                )

            cart, line_quantity = set_variant_quantity(
                cart,
                chosen_variant["id"],
                wanted_quantity,
                chosen_variant.get("availableStock", 0),
            )
            if line_quantity is None:
                return respond("That quantity is unavailable. Please try a smaller quantity.", "edit-cart")
            cart_summary = summarize_chat_cart(cart, products)
            return respond(
                f"Added {line_quantity} x {pending_product['name']}{label} to "
                "your order. Anything else, or shall we continue?",
                "cart-updated",
                next_state="browsing",
                product=pending_product,
                pending_variant_id=None,
            )

        # Not a variant name. Only ask again when they have not moved on -
        # otherwise a customer who changed their mind is stuck in a loop.
        if pending_product and (
            not ai_intent.get("intent")
            or intent_is("start_order", "set_quantity", "unknown")
        ):
            return respond(
                f"Which option of {pending_product['name']} would you like? "
                f"Available: {', '.join(variant_labels(pending_product))}.",
                "select-variant",
                next_state="awaiting-variant",
                product=pending_product,
            )

        current_state = "browsing"

    # The customer was asked how many of a named product they want.
    if current_state == "awaiting-item-quantity":
        pending_product, pending_variant = find_variant(
            products,
            session.get("pendingVariantId", ""),
        )
        wanted_quantity = quantity_from_message(message, ai_intent.get("quantity"))
        if not wanted_quantity:
            count = lowered_message.rstrip(".!? ").removeprefix("make it ").removesuffix(" please")
            wanted_quantity = WHATSAPP_COUNTS.get(count, 0)

        # "actually the T800, two of those" names a different product. Applying
        # the quantity to the item we happened to be holding would put the wrong
        # thing in a real order, so the named product wins.
        renamed_matches = (
            find_matching_products(ai_intent["productQuery"], products)
            if ai_intent.get("productQuery")
            else []
        )

        if len(renamed_matches) == 1 and (
            not pending_product or renamed_matches[0]["id"] != pending_product["id"]
        ):
            renamed_product = renamed_matches[0]
            renamed_variant = choose_variant(
                renamed_product,
                ai_intent.get("sizeQuery", ""),
            )

            if renamed_variant:
                pending_product, pending_variant = renamed_product, renamed_variant
            else:
                sizes = variant_labels(renamed_product)
                return respond(
                    f"Which option of {renamed_product['name']} would you "
                    f"like? Available: {', '.join(sizes)}.",
                    "select-variant",
                    next_state="awaiting-variant",
                    product=renamed_product,
                    selected_product_id=renamed_product["id"],
                    pending_variant_id=None,
                )

        if not pending_variant:
            return respond(
                "Sorry, that item is no longer available. Which product would "
                "you like to order?",
                "show-catalog",
                next_state="browsing",
                response_products=products,
                pending_variant_id=None,
            )

        if wanted_quantity <= 0:
            # Not a number. If they clearly moved on to something else, let the
            # normal handling take over rather than asking again forever.
            if ai_intent.get("intent") and not intent_is(
                "start_order",
                "set_quantity",
                "unknown",
            ):
                current_state = "browsing"
            else:
                return respond(
                    f"How many {pending_product['name']} would you like? Send "
                    "a number, for example 2.",
                    "collect-item-quantity",
                    next_state="awaiting-item-quantity",
                    product=pending_product,
                )

        if wanted_quantity > 0:
            cart, line_quantity = set_variant_quantity(
                cart,
                pending_variant["id"],
                wanted_quantity,
                pending_variant.get("availableStock", 0),
            )
            if line_quantity is None:
                return respond("That quantity is unavailable. Please try a smaller quantity.", "edit-cart")
            cart_summary = summarize_chat_cart(cart, products)
            size_label = (
                f" ({pending_variant["size"]})"
                if pending_variant.get("size")
                else ""
            )
            line_total = next(
                (
                    item["lineTotalMinor"]
                    for item in cart_summary
                    if item["variantId"] == pending_variant["id"]
                ),
                0,
            )
            return respond(
                f"Added {line_quantity} x {pending_product['name']}{size_label} "
                f"- LKR {line_total / 100:,.2f}. Would you like "
                "anything else, or shall we take your delivery details?",
                "start-order",
                next_state="browsing",
                product=pending_product,
                pending_variant_id=None,
            )

    # The customer was offered the choice between adding to an unconfirmed
    # order and placing a separate one. Handled here, above the collecting-*
    # states, because "add to my order" must not be read as a name.
    if current_state == "choosing-order-merge":
        open_order = latest_order_for_session(database, session)

        if wants_to_merge_orders(message) or intent_is("confirm_order"):
            if not order_accepts_more_items(open_order):
                # The seller confirmed it while the customer was deciding.
                return respond(
                    "The seller has just started preparing that order, so I "
                    "cannot add to it now. Let us place this as a separate "
                    "order. What is your full name?",
                    "collect-name",
                    next_state="collecting-name",
                )

            try:
                updated = add_items_to_order(
                    database,
                    session["businessId"],
                    open_order["id"],
                    f"public-chat:{session_id}",
                    [
                        {"variantId": line["variantId"], "quantity": line["quantity"]}
                        for line in cart_summary
                    ],
                )
            except ApiError as error:
                if error.code == ORDER_MERGE_TOTAL_BELOW_PAID:
                    return respond_order_change("merge-below-paid", None)
                # Stock can sell out between the offer and the choice. Say so
                # and fall back to a separate order rather than losing the cart.
                return respond(
                    f"{error.message} Shall I place this as a separate order "
                    "instead? Tell me your full name to continue.",
                    "collect-name",
                    next_state="collecting-name",
                )

            cart = []
            cart_summary = []
            session_snapshot.reference.update(
                {
                    "orderId": updated["id"],
                    "orderIds": firestore.ArrayUnion([updated["id"]]),
                    "status": "completed",
                    "updatedAt": firestore.SERVER_TIMESTAMP,
                },
            )
            return respond_order_change("merged", updated)

        if wants_separate_order(message) or intent_is("new_order", "start_order"):
            return respond(
                "No problem, I will place this as a separate order. What is "
                "your full name?",
                "collect-name",
                next_state="collecting-name",
            )

        return respond(
            "Sorry, I did not catch that. Reply 'add to my order' to put these "
            "items on your existing order, or 'separate order' to place a new "
            "one.",
            "choose-order-merge",
            next_state="choosing-order-merge",
        )

    # Contact collection is deterministic so invalid details never reach orders.
    if current_state == "awaiting-confirmation":
        confirms_order = confirms_chat_order(message, customer_draft)
        # Whole words only. As a substring, "no" matches "now", so "yes,
        # confirm now" used to be read as a rejection and wiped the draft.
        changes_order = bool(
            set(word_characters(lowered_message).split())
            & {"change", "edit", "no", "cancel", "wrong", "වෙනස්", "නෑ", "නැහැ", "தவறு"}
        ) or intent_is("change_order")

        if confirms_order:
            try:
                chat_customer_email = (
                    customer_draft.get("email")
                    or session.get("customerEmail")
                    or payload.get("customerEmail")
                    or (payload.get("customer") or {}).get("email")
                    or ""
                )
                if not chat_customer_email and session.get("customerUid"):
                    try:
                        u_rec = firebase_auth.get_user(session["customerUid"])
                        chat_customer_email = (u_rec.email or "").strip()
                    except Exception:
                        pass

                order = create_public_chat_order(
                    database,
                    session_id,
                    provided_token,
                    {
                        "customer": {
                            "name": customer_draft.get("name"),
                            "phoneNumber": customer_draft.get("phoneNumber"),
                            "secondaryPhoneNumber": customer_draft.get("secondaryPhoneNumber", ""),
                            "email": chat_customer_email,
                            "address": customer_draft.get("address"),
                        },
                        "customerEmail": chat_customer_email,
                        "items": cart,
                        "deliveryNote": customer_draft.get("deliveryNote", ""),
                        # The answer to "how would you like to pay?" outranks
                        # anything inferred earlier from a question about bank
                        # transfers - it is the one the customer was asked
                        # directly and saw in the summary they confirmed.
                        "paymentMethod": chat_payment_method(customer_draft),
                        "depositChoice": customer_draft.get("depositChoice", ""),
                    },
                    # Legacy drafts omitted the shown courier. Re-quote once
                    # rather than silently committing to an unknown carrier.
                    confirmed_amounts={"courierId": "", **(customer_draft.get("confirmedAmounts") or {})},
                    **({"checkout_quote_revision": checkout_revision} if checkout_revision is not None else {}),
                )
            except ApiError as error:
                if error.code == "checkout_quote_changed":
                    amounts = error.details
                    subtotal = amounts["subtotalMinor"]
                    delivery = amounts["deliveryFeeMinor"]
                    previous_quote = customer_draft.get("confirmedAmounts") or {}
                    amounts_changed = (previous_quote.get("subtotalMinor"), previous_quote.get("deliveryFeeMinor")) != (
                        subtotal, delivery,
                    )
                    customer_draft["confirmedAmounts"] = {
                        "subtotalMinor": subtotal,
                        "deliveryFeeMinor": delivery,
                        "courierId": amounts.get("courierId", ""),
                    }
                    customer_draft["explicitConfirmationRequired"] = True
                    # Use the transaction's prices in the storefront confirmation card.
                    for line in cart_summary:
                        price = amounts["unitPricesMinor"][line["variantId"]]
                        line["unitPriceMinor"] = price
                        line["lineTotalMinor"] = price * line["quantity"]
                    quote_locale = payment_reply_locale(
                        message, stored=session.get("replyLocale") or language, preferred=preferred_locale,
                    )
                    language = coarse_language(quote_locale)
                    return respond(
                        checkout_requote_text(subtotal, delivery, quote_locale,
                                              courier_name=amounts.get("courierName") or "",
                                              amounts_changed=amounts_changed),
                        "confirm-order", next_state="awaiting-confirmation", is_translated=True,
                        remember_reply_for_ai=False, publish_checkout_quote=True,
                    )
                if error.code in {"courier_required", "courier_not_found", "invalid_courier",
                                  "waybill_range_exhausted"}:
                    return respond(
                        "I couldn’t confirm a delivery option. No order was placed. "
                        "When delivery is available, reply 'confirm order' to try placing it again, "
                        "or 'change order' to edit.",
                        "checkout-delivery-unavailable", preserve_checkout=True,
                    )
                # Someone else can still take the last unit between the summary
                # and the transaction. The raw message names an SKU the customer
                # has never seen, so it must not be what they read at the very
                # moment they commit to buying.
                if error.code not in STOCK_CONFLICT_CODES:
                    raise

                cart, sold_out_variant_ids, reduced_lines = reconcile_cart_stock(
                    cart,
                    products,
                )
                cart_summary = summarize_chat_cart(cart, products)
                return respond(
                    "I couldn’t place the order because a requested quantity is unavailable. "
                    "Review your cart and try a smaller quantity.",
                    "confirm-order",
                    next_state="awaiting-confirmation" if cart_summary else "browsing",
                )
            ack_locale = payment_reply_locale(
                message, stored=session.get("replyLocale") or language, preferred=preferred_locale,
            )
            language = coarse_language(ack_locale)
            response_message = placed_order_text(order, ack_locale)
            save_chat_message(
                session_snapshot.reference,
                "assistant",
                response_message,
                {
                    "action": "order-confirmed",
                    "orderId": order["id"],
                    "language": language,
                    "state": "completed",
                },
                remember_for_ai=False,
            )
            session_snapshot.reference.update(
                {
                    "state": "completed",
                    "status": "completed",
                    "cart": [],
                    "language": language,
                    **turn_metrics("order-confirmed"),
                    "selectedProductId": firestore.DELETE_FIELD,
                    "updatedAt": firestore.SERVER_TIMESTAMP,
                },
            )
            return {
                "message": response_message,
                "language": language,
                "suggestions": ["order-status", "another-order", "cancel-order"],
                "action": "order-confirmed",
                "state": "completed",
                "product": None,
                "products": [],
                "cart": [],
                "cartSummary": [],
                "cartSubtotalMinor": 0,
                "customerDraft": customer_draft,
                "order": order,
                "shopName": catalog["business"].get("name", ""),
            }

        if changes_order:
            customer_draft = {}
            return respond(
                "No problem. Your selected products are still in the draft. "
                "Please enter the customer full name again.",
                "collect-name",
                next_state="collecting-name",
            )

        return respond(
            "Please reply 'confirm order' to submit this order, or 'change order' "
            "to correct the customer or delivery details.",
            "confirm-order",
            next_state="awaiting-confirmation",
        )

    # Product cards add items to the browser cart while the conversation stays
    # in browsing mode. When the customer answers "no" to "add any other
    # item?", continue checkout instead of treating that short reply as a new
    # catalogue request. The cart guard prevents an unrelated "no" from
    # starting contact collection.
    if (
        current_state == "browsing"
        and cart_summary
        and (is_finished_selecting_items(message) or intent_is("finished_selecting"))
    ):
        item_count = sum(item["quantity"] for item in cart_summary)
        # An order the seller has not started on can still take these items,
        # and one delivery costs the customer one delivery fee. Ask rather than
        # decide: they may want them sent separately.
        open_order = latest_order_for_session(database, session)

        if order_accepts_more_items(open_order):
            return respond_order_change("offer", open_order, count=item_count)

        return respond(
            f"Great. Your order draft has {item_count} item(s). What is your "
            "full name?",
            "collect-name",
            next_state="collecting-name",
            response_products=[],
        )

    wants_catalog = any(
        phrase in lowered_message for phrase in CATALOG_PHRASES
    ) or intent_is("show_catalog")
    # "Dana ganna ona" means "want to know". The bare "ona" also appears in purchase requests.
    wants_details = re.search(r"\b(?:dana|dena)\s*ganna\b|දැන\s*ගන්න", lowered_message)
    price_objection = bool(cheaper_request or TOO_EXPENSIVE.search(message))
    dissatisfied = bool(DISLIKES_ITEM.search(message))
    technical_enquiry = current_state == "browsing" and not whatsapp_button and is_pre_purchase_technical_question(message)
    wants_to_order = not (wants_details or technical_enquiry or (not new_target and (price_objection or dissatisfied))) and (
        any(phrase in lowered_message for phrase in ORDER_INTENT_PHRASES)
        or payment_purchase
        or intent_is("start_order")
    ) and not intent_is("product_question")
    ordinal_order = None
    if referenced_product and ordinal:
        ordinal_order = re.fullmatch(
            r"(?:(.{1,50}?)\s+)?(" + "|".join(WHATSAPP_COUNTS) +
            r"|[1-9]\d?)\s+(?:denna|ewanna|please|දෙන්න|එවන්න|கொடுங்கள்)[.! ]*",
            lowered_message[ordinal.end():].strip(),
        )
        if ordinal_order:
            wants_to_order = True
    wants_alternatives = any(
        phrase in lowered_message for phrase in ALTERNATIVE_PHRASES
    ) or intent_is("similar_products")
    # A comparison of what is on screen must be answered before the remembered
    # single product claims the message - "what is best among them" was being
    # answered about one item instead of comparing the two that were listed.
    # An explicit "compare these" is answered with the table itself. It sits
    # above the recommendation branch because "compare" and "which is best"
    # want different answers: one lays the differences out, the other picks a
    # winner. Sharing a branch meant a comparison request got a verdict.
    comparing = goal == "compare" or wants_a_comparison(message) or intent_is("compare_products")
    capacities = comparison_capacities(message) if current_state == "browsing" and not whatsapp_button else []
    chosen = {}
    if (current_state == "browsing" and pending
            and len(capacities) < 2 and not whatsapp_button and not ordinal_order
            and not re.search(r"\b(?:order|buy|add to cart)\b", lowered_message)):
        options = products_by_ids(products, pending["choices"])
        # A capacity identifies the slot, not which brand fills it.
        model = re.sub(r"\b\d+(?:mah)?\b", " ", normalized_specs(lowered_message))
        named = products_the_customer_named(model, options)
        if ordinal and referenced_product in options:
            named = [referenced_product]
        if len(named) == 1 and (not capacities or capacities == [pending["missing"]]):
            capacities = pending["capacities"]
            chosen = {**pending["resolved"], pending["missing"]: named[0]["id"]}
            comparing = True
    if comparing and len(capacities) == 2 and (
        chosen or "mah" in lowered_message
        or "powerbank" in normalized_phrase(named_scope or session.get("lastCategoryShown") or "")
        or any("powerbank" in normalized_phrase(f"{p.get('categoryName', '')} {p['name']}") for p in shown_products)
    ):
        return compare_banks(capacities, chosen)
    pair_question = re.search(r"\bmekai ara ekai\b", lowered_message)
    if pair_question and len(shown_products) != 2:
        return respond("Which two models should I compare?", "conversation")
    if pair_question:
        use_shown_scope = True
    if pair_question or comparing:
        # Most specific scope first. Naming the products outright has to beat
        # a category word, because the category word is usually inside one of
        # those names - "GM2 Pro Earbuds vs Runner Shoes" was being read as
        # "the Earbuds category" and compared one product with itself.
        # Comparison also recognizes partial model names identifying separate products.
        matched_by_name = products_the_customer_named(message, products)
        if whatsapp_product_id:
            to_compare = [whatsapp_product, *category_products(
                products, whatsapp_product.get("categoryName"), whatsapp_product_id,
            )]
        elif len(matched_by_name) > 1:
            to_compare = matched_by_name
        elif use_shown_scope:
            to_compare = shown_products
        elif named_scope:
            # "compare the power banks" carries its own scope, so it does not
            # depend on what happens to be on screen.
            to_compare = category_products(products, named_scope)
        elif shown_products:
            to_compare = shown_products
        elif session.get("lastCategoryShown"):
            to_compare = category_products(products, session["lastCategoryShown"])
        else:
            to_compare = []

        # A listing renders MAX_RESPONSE_PRODUCTS cards, so "compare these"
        # could never see more than four however many the shelf holds. Top the
        # on-screen set up from its own category before truncating.
        if to_compare and len(matched_by_name) < 2 and not use_shown_scope and len(to_compare) < MAX_COMPARE_PRODUCTS:
            picked = {item.get("id") for item in to_compare}
            to_compare = to_compare + [
                item
                for item in category_products(
                    products,
                    to_compare[0].get("categoryName", ""),
                )
                if item.get("id") not in picked
            ]

        # Keep a whole comparison readable on a phone, with a tappable list below it.
        to_compare = to_compare[:4 if is_meta_chat else MAX_COMPARE_PRODUCTS]

        if len(to_compare) > 1:
            return comparison_response(to_compare, generate_comparison_answer(to_compare, language))

        if len(to_compare) == 1:
            # Alternatives from the same category, not the first four items in
            # the catalogue. Asking which watch to compare against and showing
            # power banks answers a question nobody asked.
            alternatives = [
                item
                for item in category_products(
                    products,
                    to_compare[0].get("categoryName", ""),
                )
                if item.get("id") != to_compare[0].get("id")
            ]
            return respond(
                "I need at least two products to compare. Which shall I put "
                f"beside the {to_compare[0]['name']}?",
                "show-category",
                next_state="browsing",
                response_products=[] if use_shown_scope else (alternatives or products)[:MAX_RESPONSE_PRODUCTS],
            )

    def unavailable_feature(terms, category):
        nonlocal listing_gap
        reply_language = shopping_reply_language(language, message)
        key = "feature-unavailable"
        if set(terms) == {"sim"} and normalized_phrase(str(category)).startswith("smartwatch"):
            key = "sim-watch-unavailable"
        # Only repeat recognized specs, never raw search tokens.
        features = ", ".join(name for name in NOISE_FEATURES if name.lower() in terms)
        text = conversation_text(key, reply_language, feature=f"{features} " if features else "")
        filters = sorted(set(terms))
        if category in catalogue_categories(products) and filters and set(filters) <= set(FEATURE_PATTERNS):
            offer = {"category": category, "terms": filters, "language": reply_language,
                     "businessId": session["businessId"], "proactive": True,
                     "ceilingMinor": budget_ceiling(shopping_budget) if shopping_budget else None,
                     "expiresAt": datetime.now(timezone.utc) + timedelta(minutes=20)}
            session_snapshot.reference.update({"availabilityOffer": offer})
            listing_gap = f"{category} · {', '.join(filters)}"
            text += "\n" + conversation_text("stock-invite", reply_language)
        return respond(text, "conversation", is_translated=True)

    # A cheapest-feature search is a catalogue filter unless the customer explicitly limits it.
    if (current_state == "browsing" and noise_features and not referenced_product and not whatsapp_button
            and re.search(r"\b(?:aduma|cheapest|lowest price)\b|අඩුම|மலிவான", lowered_message)
            and not exact_product_mentions(message, products)):
        category = named_scope or session.get("lastCategoryShown") or shared_category_name(shown_products)
        candidates = shown_products if points_to_list else category_products(products, category) if category else products
        terms = list(dict.fromkeys([*(key.lower() for key in noise_features), *shopping_concepts(message),
                                   *(ai_intent.get("requiredFeatures") or [])]))
        ceiling = budget_ceiling(shopping_budget) if shopping_budget else (
            preferences["ceilingMinor"] if category == preferences["budgetCategory"] else None)
        budget = budget_amount(shopping_budget) if shopping_budget else (
            preferences["budget"] if category == preferences["budgetCategory"] else None)
        preferences.update(features=terms, budgetCategory=category, ceilingMinor=ceiling,
                           budget=budget, needsBudget=False)
        eligible = priced_stock(products_with_features(candidates, terms), ceiling)
        reply_language = shopping_reply_language(language, message)
        if not eligible:
            if points_to_list or ceiling is not None:
                return respond(conversation_text("filtered-missing", reply_language), "conversation", is_translated=True)
            return unavailable_feature(terms, category)
        cheapest = min(eligible, key=lambda p: p["sellingPriceMinor"])
        preferences["budgetCategory"] = cheapest.get("categoryName") or category
        text = conversation_text("cheapest-feature", reply_language, feature=", ".join(noise_features),
                                 product=cheapest["name"], amount=money_text(cheapest["sellingPriceMinor"]))
        return respond(text, "show-category", response_products=[cheapest],
                       selected_product_id=cheapest["id"], is_translated=True)

    concepts = shopping_concepts(catalogue_query)
    required_features = ai_intent.get("requiredFeatures") or []
    if not referenced_product and ai_intent.get("productScope") != "product":
        concepts = list(dict.fromkeys([*concepts, *required_features]))
    prior_category = stored.get("budgetCategory")
    if named_scope and named_scope != prior_category:
        preferences.update(budget=None, ceilingMinor=None, budgetCategory=named_scope, needsBudget=False)
        if not concepts:
            preferences["features"] = []
    # A short refinement reopens the category so an increased budget can find new items.
    refinement = (not named_scope and not use_shown_scope and prior_category
                  and prior_category == session.get("lastCategoryShown")
                  and (shopping_budget or concepts) and not exact_product_mentions(message, products))
    scope_name = named_scope or (prior_category if refinement else None)
    if required_features and not (scope_name or use_shown_scope or referenced_product):
        scope_name = find_category_request(ai_intent.get("categoryQuery") or "", products, False)
    if capacity:
        scope_name = named_scope or session.get("lastCategoryShown") or shared_category_name(shown_products)
        refinement = bool(scope_name and scope_name == prior_category)
        if not refinement:
            preferences.update(budget=None, ceilingMinor=None)
        preferences["features"] = [t for t in preferences["features"] if not CAPACITY_TERM.fullmatch(t)]
        concepts.append(capacity)
    implied = [term for term in concepts if term.upper() not in noise_features]
    if (current_state == "browsing" and (scope_name or capacity) and not referenced_product
            and (capacity or not wants_to_order)
            and not wants_a_comparison(message) and not exact_product_mentions(message, products)
            and (refinement or implied) and not (ai_recommendation or wants_a_recommendation(message) or price_objection)):
        terms = list(dict.fromkeys([*(preferences["features"] if refinement else []), *concepts]))
        if shopping_budget:
            preferences.update(budget=budget_amount(shopping_budget), ceilingMinor=budget_ceiling(shopping_budget))
        preferences.update(features=terms, budgetCategory=scope_name)
        matches = category_products(products, scope_name) if scope_name else products
        ceiling = preferences["ceilingMinor"]
        if ceiling is not None:
            matches = priced_stock(matches, ceiling)
        if terms:
            matches = products_with_features(matches, terms)
        matches = [item for item in matches if item.get("availableStock", 0) > 0 or any(
            v.get("availableStock", 0) > 0 for v in item.get("variants", []))]
        reply_language = shopping_reply_language(language, message)
        if capacity and (matches or ceiling is None):
            preferences["budgetCategory"] = scope_name or shared_category_name(matches)
            text = conversation_text("capacity-matches" if matches else "capacity-missing", reply_language,
                                     capacity=f"{int(capacity[:-3]):,} mAh")
        elif not matches and ceiling is None:
            return unavailable_feature(terms, scope_name)
        elif terms and matches:
            labels = ", ".join(t.upper() if t.upper() in NOISE_FEATURES else t for t in terms)
            text = conversation_text("feature-matches", reply_language, feature=labels)
        else:
            budget = preferences["budget"]
            display_minor = int(Decimal(budget) * 100) if budget is not None else ceiling
            text = conversation_text("budget-matches" if matches else "budget-missing", reply_language,
                                     amount=money_text(display_minor))
        selection = "unchanged"
        if capacity:
            selection = matches[0]["id"] if len(matches) == 1 else None
        return respond(text, "show-category" if matches else "conversation",
                       selected_product_id=selection, response_products=matches[:MAX_RESPONSE_PRODUCTS],
                       is_translated=True)

    upgrade = re.search(r"\b(?:better than|upgrade from|wada hon?da)\b|වඩා හොඳ|விட சிறந்த", lowered_message)
    commute = re.search(r"\bbus eke (?:yanakota|yanakote|yaddi)|\b(?:commuting|bus rides?)\b", lowered_message)
    ignore_budget = re.search(r"\b(?:ganan ganak na|price doesn.t matter|no budget limit|regardless of price)\b", lowered_message)
    if (wants_a_recommendation(message) or ai_recommendation or upgrade or commute) and not (referenced_product or price_objection):
        named = exact_product_mentions(message, products)
        reference = None
        if upgrade:
            previous = session.get("selectedProductId") or session.get("productId")
            reference = named[0] if len(named) == 1 else next((p for p in products if p["id"] == previous), None)
            if not reference or (named_scope and reference.get("categoryName") != named_scope):
                return respond("Which model should I look for an upgrade from?", "conversation")
        category = named_scope or find_category_request(ai_intent.get("categoryQuery") or "", products, False)
        if reference:
            scope = category_products(products, reference.get("categoryName"), reference["id"])
        elif len(named) > 1:
            scope = named
        elif use_shown_scope:
            scope = shown_products
        elif category:
            scope = category_products(products, category)
        else:
            scope = shown_products or category_products(products, session.get("lastCategoryShown"))
        if scope or reference:
            if ignore_budget and not (shopping_budget or use_shown_scope or reference or named):
                scope = category_products(products, category or session.get("lastCategoryShown")) or scope
                preferences.update(budget=None, ceilingMinor=None, needsBudget=False)
            scope = [p for p in scope if p.get("availableStock", 0) > 0 or any(
                v.get("availableStock", 0) > 0 for v in p.get("variants", []))]
            keep_filters = not category and not reference and preferences["budgetCategory"] == shared_category_name(scope)
            if keep_filters and not shopping_budget and preferences["ceilingMinor"] is not None:
                scope = priced_stock(scope, preferences["ceilingMinor"])
            if shopping_budget:
                scope = within_budget(scope, shopping_budget)
            required = list(concepts)
            if keep_filters:
                required.extend(preferences["features"])
            required.extend(key for key, pattern in WATCH_FEATURES.items() if pattern.search(message))
            if required:
                scope = products_with_features(scope, required)
            if not scope and required and category and not reference and not use_shown_scope:
                return unavailable_feature(required, category)
            if not scope:
                return respond("I couldn’t confirm an in-stock option that fits those requirements.", "conversation")
            if commute and "earbud" in normalized_phrase(shared_category_name(scope)):
                quiet = products_with_features(scope, ["anc"])
                if quiet:
                    scope = quiet
            recommendation, picks = catalogue_reply(
                message, scope, language, "", conversation_history, recommend=True, reference=reference,
            )
            if recommendation and MISSING_FACT_MARKER not in recommendation:
                if len(picks) == 1:
                    return respond(
                        recommendation.replace(ANSWERED_MARKER, "").strip(), "show-category",
                        response_products=picks, selected_product_id=picks[0]["id"], is_translated=True,
                    )
            reply_language = shopping_reply_language(language, message)
            if commute and scope and all(product_mentions_feature(p, "anc") for p in scope):
                item = min(scope, key=lambda p: p.get("sellingPriceMinor") or float("inf"))
                evidence = product_description_lines(item, NOISE_FEATURES["ANC"])[0]
                reason = conversation_text("spec-pick", reply_language, spec=evidence)
                return respond(f"{item['name']} · {money_text(item['sellingPriceMinor'])}\n{reason}",
                               "show-category", response_products=[item], selected_product_id=item["id"], is_translated=True)
            pick = measurable_pick(scope, "features" if goal == "most_features" else message, reply_language, reference)
            if pick:
                item, reason = pick
                return respond(reason, "show-category", response_products=[item], selected_product_id=item["id"],
                               is_translated=True)
            # Without a supported winner, ask what matters and show the actual trade-offs.
            options = ([reference] if reference else []) + scope
            options = options[:4 if is_meta_chat else MAX_COMPARE_PRODUCTS]
            table = comparison_table(options, whatsapp=is_meta_chat)
            return respond(
                conversation_text("pick-priority", reply_language) + (f"\n\n{table}" if table else ""),
                "show-category", response_products=options, is_translated=True,
            )

    if (use_shown_scope and shown_ids and not referenced_product and not wants_to_order
            and not wants_more_products(message) and not price_objection and not dissatisfied
            and not wants_a_recommendation(message) and not ai_recommendation
            and not intent_is("show_cart", "set_quantity")):
        scope = shown_products
        if named_scope:
            scope = category_products(scope, named_scope)
        if len(named_items) == 1:
            scope = [item for item in scope if item["id"] == named_items[0]["id"]]
        if shopping_budget:
            amount = budget_minor_amount(shopping_budget)
            scope = within_budget(scope, shopping_budget)
            shown_query = shown_query.replace(shopping_budget[0], "")

        # Keep multiword specifications together when checking the seller's evidence.
        terms = feature_terms(shown_query, shared_category_name(scope))
        if required_features:
            terms = list(dict.fromkeys([*required_features, *shopping_concepts(shown_query),
                                        *(t for t in terms if t in FEATURE_PATTERNS or any(c.isdigit() for c in t))]))
        if "water" in terms and {"resistant", "resistance"} & set(terms):
            terms = [term for term in terms if term not in {"water", "resistant", "resistance"}] + ["water resistant"]
        if terms or shopping_budget:
            matches = products_with_features(scope, terms) if terms else scope
            if matches:
                text = conversation_text("shown-feature-matches", language) if terms else conversation_text(
                    "budget-matches", language, amount=money_text(amount),
                )
                return respond(text, "show-category", response_products=matches[:MAX_RESPONSE_PRODUCTS], is_translated=True)

            # Let AI read the scoped descriptions for wording outside the deterministic filters.
            # Exact claims such as ANC and water resistance still require explicit evidence.
            strict = {"anc", "enc", "water resistant", "sim", "call", "calls", "calling", "youtube"} & set(terms)
            if strict:
                scope = products_with_features(scope, strict)
            answer, names = (
                catalogue_reply(message, scope, language, "", conversation_history)
                if scope and terms else (None, [])
            )
            if answer:
                if ANSWERED_MARKER not in answer or MISSING_FACT_MARKER in answer:
                    names = []
                text = answer.replace(ANSWERED_MARKER, "").replace(MISSING_FACT_MARKER, "").strip()
                if names and text:
                    return respond(text, "show-category", response_products=names[:MAX_RESPONSE_PRODUCTS], is_translated=True)
            key = "shown-unconfirmed" if terms else "budget-missing"
            reply_language = shopping_reply_language(language, message)
            category = shared_category_name(scope or shown_products)
            if terms and category:
                ceiling = preferences["ceilingMinor"] if preferences["budgetCategory"] == category else None
                next_alternative_search = {
                    "category": category, "terms": terms, "language": reply_language,
                    "ceilingMinor": budget_ceiling(shopping_budget) if shopping_budget else ceiling,
                    "expiresAt": datetime.now(timezone.utc) + timedelta(minutes=10),
                }
            elif terms:
                key = "no-other-options"
            text = conversation_text(key, reply_language, amount=money_text(amount) if shopping_budget else "")
            return respond(text, "conversation", is_translated=True)

    # "Show me more" used to fall through to the generic prompt, or re-list the
    # same first four. The scope is whatever was last listed; the page is
    # everything in it that has not been shown yet.
    # "thawa dekak" is two *more of this item*, not more products - a digit or
    # a quantity intent means the cart branch below owns the message.
    if (
        wants_more_products(message)
        and session.get("seenProductIds")
        and not intent_is("set_quantity", "add_to_cart", "place_order")
        and not any(character.isdigit() for character in message)
    ):
        scope = (
            category_products(products, session["lastCategoryShown"])
            if session.get("lastCategoryShown")
            else products
        )
        if session.get("selectionIds"):
            scope = products_by_ids(products, session["selectionIds"])
        if preferences.get("budgetCategory") == session.get("lastCategoryShown"):
            if preferences["features"]:
                scope = products_with_features(scope, preferences["features"])
            if preferences["ceilingMinor"] is not None:
                scope = priced_stock(scope, preferences["ceilingMinor"])
        seen = set(session.get("seenProductIds") or [])
        remaining = [item for item in scope if item.get("id") not in seen]

        if remaining:
            return respond(
                "Here are more.",
                "show-category",
                next_state="browsing",
                response_products=remaining[:MAX_RESPONSE_PRODUCTS],
                accumulate_seen=True,
            )

        if not find_matching_products(message, products):
            return respond(
                "That is everything I have"
                + (
                    f" in {session['lastCategoryShown']}"
                    if session.get("lastCategoryShown")
                    else ""
                )
                + ". Tell me what you are looking for and I will help you find it.",
                "prompt",
                next_state="browsing",
            )

    category_request = None if referenced_product else corrected_category or find_category_request(catalogue_query, products)
    matching_products = [referenced_product] if referenced_product else find_matching_products(catalogue_query, products)
    if whatsapp_product_id:
        category_request = None
        matching_products = [whatsapp_product]

    # The classifier pulls the product out of a mixed sentence - "මට black bag
    # එකක් ඕන" yields "black bag" - which the catalogue matcher can then
    # resolve. Only the extracted words are trusted; the product itself is
    # always looked up in this seller's own catalogue.
    if not matching_products and not corrected_category and ai_intent.get("productQuery"):
        matching_products = find_matching_products(
            ai_intent["productQuery"],
            products,
        )

    if not category_request and not referenced_product and ai_intent.get("categoryQuery"):
        category_request = find_category_request(
            ai_intent["categoryQuery"],
            products,
        )

    explicitly_selected_product = (
        matching_products[0] if len(matching_products) == 1 else None
    )
    # A new page link switches the subject once. Later questions follow the last discussed product.
    remembered_product_id = (
        (linked_product_id if new_product_link else None)
        or session.get("selectedProductId") or session.get("productId")
    )
    remembered_product = next(
        (
            product
            for product in products
            if product["id"] == remembered_product_id
        ),
        None,
    )
    unknown_product = (
        intent_is("product_question") and ai_intent.get("productScope") == "product"
        and ai_intent.get("productQuery") and not matching_products
    )
    selected_product = explicitly_selected_product or (remembered_product if not matching_products and not unknown_product else None)

    # Correcting a quantity that is already in the order - "make it 2", "thawa
    # 3k neme okkoma 3k" (not 3 more, 3 in total), "remove it". This runs before
    # the order branch so a correction is never read as a fresh product choice.
    if intent_is("set_quantity") and cart_summary:
        target_line = None

        if selected_product:
            target_line = next(
                (
                    line
                    for line in cart_summary
                    if line["productId"] == selected_product["id"]
                ),
                None,
            )

        # "okkoma 3k" names no product. With a single line there is no doubt
        # which one they mean; with several, guessing would edit the wrong item.
        if not target_line and len(cart_summary) == 1:
            target_line = cart_summary[0]

        if not target_line:
            return respond(
                "Which item should I change the quantity of? "
                + ", ".join(line["productName"] for line in cart_summary)
                + ".",
                "start-order",
                next_state="browsing",
            )

        _target_product, target_variant = find_variant(
            products,
            target_line["variantId"],
        )
        typed, exact_quantity = stated_quantity(message)
        if typed and exact_quantity is None:
            return respond("Please send a whole quantity from 0 to 99.", "edit-cart")
        asked_quantity = exact_quantity if typed else ai_intent.get("quantity", 0)
        cart, line_quantity = set_variant_quantity(
            cart,
            target_line["variantId"],
            asked_quantity,
            (target_variant or {}).get("availableStock", 0),
            ai_intent.get("quantityMode", "total"),
        )
        if line_quantity is None:
            return respond("That quantity is unavailable. Please try a smaller quantity.", "edit-cart")
        cart_summary = summarize_chat_cart(cart, products)

        if line_quantity == 0:
            response_message = (
                f"Removed {target_line['productName']} from your order."
            )
        else:
            response_message = (
                f"Your order now has {line_quantity} x "
                f"{target_line['productName']}."
            )

        return respond(
            f"{response_message} Would you like anything else, or shall we "
            "take your delivery details?",
            "start-order",
            next_state="browsing",
        )

    # A stated quantity is an order however terse the rest is. message_tokens
    # drops one- and two-character words, so "2 GM2 Pro" looked like a bare
    # product name until the quantity was checked separately.
    if (
        wants_to_order
        and not ai_intent.get("quantity")
        and not quantity_from_message(message)
        and message_is_only_a_product_name(message, explicitly_selected_product)
    ):
        # They named a product and nothing else. Show it; the "Order this" chip
        # and any explicit order wording still lead straight to the quantity.
        wants_to_order = False

    # A category named in this message outranks a product remembered from an
    # earlier one: "send me smartwatch" after asking about a power bank must
    # not order the power bank.
    named_category = None if referenced_product else named_scope

    if named_category and not explicitly_selected_product:
        selected_product = None

    # Resolved here, above its first use. It was assigned further down, after
    # the ordering block that reads it, so "I want to order <brand>" with no
    # matching category crashed on an unbound name instead of listing the
    # brand. Nothing between here and there changes the message it reads.
    requested_brand = find_brand_request(message, products)

    def category_response(category_name, matches, heading):
        """Answer a category request, honouring any feature named alongside it.

        Two branches list a category - one for a cued request ("show me smart
        watches"), one for a bare category name. Both must apply the filter, so
        it lives here rather than being written twice and drifting apart.
        """
        feature_message = catalogue_query
        for name, pattern in noise_features.items():
            feature_message = pattern.sub(name, feature_message)
        # Keep an explicit price ceiling separate from the requested product specs.
        if shopping_budget:
            matches = within_budget(matches, shopping_budget)
            feature_message = feature_message.replace(shopping_budget[0], "")
            preferences.update(budget=budget_amount(shopping_budget), ceilingMinor=budget_ceiling(shopping_budget), budgetCategory=category_name,
                                        needsBudget=not matches)
            if not matches and not noise_features:
                return respond(conversation_text("budget-missing", language, amount=money_text(
                    budget_minor_amount(shopping_budget))), "conversation", is_translated=True)
        requested_features = feature_terms(feature_message, category_name)
        if concepts:
            preferences.update(features=concepts, budgetCategory=category_name)

        if noise_features:
            additional_features = set(requested_features) - {name.casefold() for name in noise_features}
            # Give AI the actual spec lines, even if they occur late in a long description.
            confirmed = []
            for item in matches:
                lines = [product_description_lines(item, pattern) for pattern in noise_features.values()]
                if all(product_spec_support(group, pattern) == {True}
                       for group, pattern in zip(lines, noise_features.values())) and all(
                    product_mentions_feature(item, term) for term in additional_features
                ):
                    grounded = dict.fromkeys(line for group in lines for line in group)
                    description = item.get("description") or item.get("aiDescription") or ""
                    confirmed.append({**item, "description": "\n".join([*grounded, description])})
            if confirmed:
                confirmed_ids = {item["id"] for item in confirmed}
                cards = [item for item in matches if item["id"] in confirmed_ids]
                analysis, named = catalogue_reply(
                    message,
                    confirmed,
                    language,
                    store_policies,
                    conversation_history,
                    card_scope=cards,
                )
                names = ", ".join(noise_features)
                heading = conversation_text("feature-matches", language, feature=names)
                if analysis and ANSWERED_MARKER in analysis and MISSING_FACT_MARKER not in analysis:
                    text = analysis.replace(ANSWERED_MARKER, "").strip()
                    if named:
                        heading, cards = text, named
                return respond(
                    heading, "show-category",
                    response_products=cards[:MAX_RESPONSE_PRODUCTS],
                    is_translated=True,
                )
            return unavailable_feature(requested_features, category_name)

        if shopping_budget and not requested_features:
            return respond(conversation_text("budget-matches", shopping_reply_language(language, message),
                                             amount=money_text(budget_minor_amount(shopping_budget))),
                           "show-category", response_products=matches[:MAX_RESPONSE_PRODUCTS], is_translated=True)
        if not requested_features:
            return respond(
                conversation_text("category-products", language, category=category_name)
                if corrected_category else heading,
                "show-category",
                next_state="browsing",
                response_products=matches,
                is_translated=bool(corrected_category),
                selected_product_id=(
                    None if not session.get("productId") else "unchanged"
                ),
            )

        # Keep simple literal filters available during provider outages.
        feature_matches = products_with_features(matches, requested_features)
        feature_text = " ".join(requested_features)

        strict = {"sim", "call", "calls", "calling", "youtube"} & set(requested_features)
        candidates = products_with_features(matches, strict) if strict else matches
        if not candidates and strict:
            return unavailable_feature(requested_features, category_name)
        if feature_matches and strict:
            # Show the condition (e.g. paired phone required) alongside the matching watch.
            lines = []
            for item in feature_matches[:MAX_RESPONSE_PRODUCTS]:
                facts = []
                for key in sorted(strict):
                    pattern = WATCH_FEATURES.get(key, WATCH_FEATURES["calling"])
                    facts.extend(product_description_lines(item, pattern))
                lines.append(f"{item['name']} · {' '.join(dict.fromkeys(facts))[:300]}")
            intro = conversation_text("seller-specs", shopping_reply_language(language, message))
            return respond("\n".join([intro, *lines]), "show-category", response_products=feature_matches[:MAX_RESPONSE_PRODUCTS],
                           is_translated=True)
        # A semantic query can include conditions that keyword matches miss.
        if feature_matches and not search_terms:
            return respond(
                f"Here is what we have in {category_name} with {feature_text}.",
                "show-category",
                next_state="browsing",
                response_products=feature_matches,
            )

        # The seller may have described the feature
        # in words the matcher does not know, so the model gets a look before
        # the customer is told it does not exist.
        feature_answer, named = catalogue_reply(
            message,
            candidates,
            language,
            store_policies,
            conversation_history,
        ) if candidates else (None, [])

        if feature_answer and MISSING_FACT_MARKER not in feature_answer:
            for marker in (MISSING_FACT_MARKER, ANSWERED_MARKER):
                feature_answer = feature_answer.replace(marker, "")


            if named:
                return respond(
                    feature_answer.strip(),
                    "show-category",
                    next_state="browsing",
                    response_products=named[:MAX_RESPONSE_PRODUCTS],
                    is_translated=True,
                )

        if feature_matches:
            return respond(f"Here are the {category_name} matching {feature_text}.", "show-category",
                           response_products=feature_matches[:MAX_RESPONSE_PRODUCTS])
        return unavailable_feature(requested_features, category_name)

    # One gate for every branch that lists a group. A feature named alongside
    # a category is a filter wherever it appears - "send me 20000mah power
    # banks" was reaching the ordering branch, which asked which power bank
    # they wanted and listed all of them. Patching each listing branch in turn
    # is what let this recur; this runs before all of them.
    feature_scope = named_category or category_request
    feature_group = (
        category_products(products, feature_scope) if feature_scope else []
    )

    if not feature_group and len(matching_products) > 1:
        feature_group = matching_products
        feature_scope = shared_category_name(matching_products) or "products"

    # A message naming one product is a question about that product, not a
    # filter over a group - "is the T800 waterproof" must keep its own answer.
    # A category availability question can match a product's category word alone.
    # Keep it a read-only search unless the customer actually names a model.
    if shopping_budget and feature_scope and not (ai_recommendation or wants_a_recommendation(message)):
        return category_response(feature_scope, feature_group, "")

    if noise_features and feature_scope and not referenced_product:
        model_query = catalogue_query
        for pattern in noise_features.values():
            model_query = pattern.sub(" ", model_query)
        if not products_the_customer_named(model_query, feature_group):
            return category_response(feature_scope, feature_group, "")
        if explicitly_selected_product:
            category_request = None

    if (
        feature_scope
        and len(feature_group) > 1
        and len(matching_products) != 1
        and feature_terms(catalogue_query, feature_scope)
    ):
        return category_response(
            feature_scope,
            feature_group,
            f"Here is what we have in {feature_scope}.",
        )

    if wants_to_order:
        # A customer who says "mata GM2 pro dekak ona" has already chosen. Being
        # told to click Add is a dead end for anyone typing Sinhala or speaking,
        # which is exactly who needs to order without calling the seller.
        if selected_product:
            variant = choose_variant(selected_product, ai_intent.get("sizeQuery", ""))
            available_sizes = variant_labels(selected_product)
            if ordinal_order and ordinal_order[1]:
                requested = normalized_phrase(ordinal_order[1])
                if requested != normalized_phrase(selected_product.get("colourName") or ""):
                    options = [v for v in selected_product.get("variants", [])
                               if normalized_phrase(v.get("size") or "") == requested]
                    variant = options[0] if len(options) == 1 else None
                    if not variant and not available_sizes:
                        return respond("I can’t confirm that option for this product. Which colour or size do you need?",
                                       "conversation")

            if not variant and available_sizes:
                # awaiting-variant, not browsing: the reply is a bare word like
                # "orange", which browsing would try to resolve as a product and
                # then ask this same question again.
                return respond(
                    f"Which option of {selected_product['name']} would you "
                    f"like? Available: {', '.join(available_sizes)}.",
                    "select-variant",
                    next_state="awaiting-variant",
                    product=selected_product,
                    selected_product_id=selected_product["id"],
                )

            if variant:
                if ordinal_order:
                    asked_quantity = WHATSAPP_COUNTS.get(ordinal_order[2]) or int(ordinal_order[2])
                else:
                    asked_quantity = ai_intent.get("quantity") or 0
                    typed, exact_quantity = stated_quantity(message)
                    if typed and exact_quantity is None:
                        asked_quantity = 0
                size_label = (
                    f" ({variant["size"]})" if variant.get("size") else ""
                )

                # Confirm which product, and how many, before putting anything
                # in the order. Silently assuming one is how a customer ends up
                # with a quantity they never asked for.
                if asked_quantity <= 0:
                    unit_price = variant.get("sellingPriceMinor") or selected_product.get(
                        "sellingPriceMinor",
                        0,
                    )
                    return respond(
                        f"{selected_product['name']}{size_label} - LKR "
                        f"{unit_price / 100:,.2f} each. How many would you "
                        "like to order?",
                        "collect-item-quantity",
                        next_state="awaiting-item-quantity",
                        product=selected_product,
                        selected_product_id=selected_product["id"],
                        pending_variant_id=variant["id"],
                    )

                cart, line_quantity = set_variant_quantity(
                    cart,
                    variant["id"],
                    asked_quantity,
                    variant.get("availableStock", 0),
                    ai_intent.get("quantityMode", "total"),
                )
                if line_quantity is None:
                    return respond("That quantity is unavailable. Please try a smaller quantity.", "edit-cart")
                cart_summary = summarize_chat_cart(cart, products)
                size_text = f" ({variant["size"]})" if variant.get("size") else ""
                return respond(
                    f"Your order now has {line_quantity} x "
                    f"{selected_product['name']}{size_text}. Would "
                    "you like anything else, or shall we take your delivery "
                    "details?",
                    "start-order",
                    next_state="browsing",
                    product=selected_product,
                    selected_product_id=selected_product["id"],
                )

        # No single product resolved. Before dumping the catalogue, see whether
        # they named a category - "a powerbank", "a smart watch".
        ordering_category = category_request or find_category_request(
            message,
            products,
            require_cue=False,
        )
        category_matches = (
            category_products(products, ordering_category) if ordering_category else []
        )

        if not category_matches and requested_brand:
            ordering_category = requested_brand
            category_matches = brand_products(products, requested_brand)

        if category_matches:
            return respond(
                f"Which {ordering_category} would you like to order? Tell me "
                "the name and how many, or choose one below.",
                "start-order",
                next_state="browsing",
                response_products=category_matches,
            )

        if not cart_summary:
            response_message = (
                "Which product would you like to order? Tell me the name and "
                "how many, or choose one below and use Add to order."
            )
            return respond(
                response_message,
                "start-order",
                next_state="browsing",
                product=selected_product,
                response_products=[selected_product] if selected_product else products,
                selected_product_id=(
                    selected_product["id"] if selected_product else "unchanged"
                ),
            )

        return respond(
            f"Great. Your draft contains {sum(item['quantity'] for item in cart_summary)} "
            "item(s). What is the customer's full name?",
            "collect-name",
            next_state="collecting-name",
        )

    if (price_objection or dissatisfied) and (not new_target or explicitly_selected_product):
        targets = [selected_product] if selected_product and (not use_shown_scope or explicitly_selected_product) else shown_products
        if targets:
            category = shared_category_name(targets)
            excluded = {item["id"] for item in targets}
            alternatives = [
                item for item in category_products(products, category)
                if item["id"] not in excluded and (
                    item.get("availableStock", 0) > 0
                    or any(variant.get("availableStock", 0) > 0 for variant in item.get("variants", []))
                )
            ]
            prices = [item["sellingPriceMinor"] for item in targets if item.get("sellingPriceMinor", 0) > 0]
            cheaper = sorted(
                (item for item in alternatives if prices and 0 < item.get("sellingPriceMinor", 0) < min(prices)),
                key=lambda item: item["sellingPriceMinor"],
            )
            if preferences["budgetCategory"] == category and preferences["features"]:
                cheaper = products_with_features(cheaper, preferences["features"])
                if not cheaper and cheaper_request:
                    labels = ", ".join(term.upper() if term.upper() in NOISE_FEATURES else term
                                       for term in preferences["features"])
                    text = conversation_text("no-cheaper-match", shopping_reply_language(language, message),
                                             features=labels)
                    return respond(text, "conversation", is_translated=True)
            if cheaper:
                previous = [item for item in cheaper if item["id"] in previous_ids]
                cheaper = previous or cheaper
                first = cheaper[0]
                return respond(
                    conversation_text("cheaper-alternatives", shopping_reply_language(language, message), product=first["name"],
                                      amount=money_text(first["sellingPriceMinor"])),
                    "suggest-alternatives", response_products=cheaper[:4], selected_product_id=first["id"],
                    is_translated=True,
                )
            if alternatives and not price_objection:
                return respond(
                    conversation_text("other-options", language), "suggest-alternatives",
                    response_products=alternatives[:4], is_translated=True,
                )
            return respond(conversation_text("budget" if price_objection else "shown-unconfirmed", language),
                           "conversation", is_translated=True)

    if wants_alternatives and selected_product:
        alternatives = category_products(
            products,
            selected_product.get("categoryName"),
            selected_product["id"],
        )
        if not alternatives:
            alternatives = [
                product for product in products if product["id"] != selected_product["id"]
            ]

        return respond(
            (
                f"Here are other {selected_product.get('categoryName') or 'product'} "
                "options you may prefer. Select one to see its photos and details."
                if alternatives
                else "There are no other available products in this category right now."
            ),
            "suggest-alternatives",
            next_state="browsing",
            response_products=alternatives,
        )

    if category_request:
        return category_response(
            category_request,
            category_products(products, category_request),
            f"Here are all available products in {category_request}.",
        )

    if requested_brand and not selected_product:
        brand_matches = brand_products(products, requested_brand)

        if brand_matches:
            return respond(
                f"Here is what we have from {requested_brand}.",
                "show-category",
                next_state="browsing",
                response_products=brand_matches,
            )

    if wants_catalog and not search_terms:
        category_names = catalogue_categories(products)

        # Dumping the whole catalogue makes the customer do the filtering, and
        # on a phone it buries the conversation. Ask what they are after and
        # offer the categories instead - unless the shop is small enough that
        # narrowing would be pointless friction.
        if len(products) > BROWSABLE_CATALOGUE_SIZE and category_names:
            return respond(
                "What kind of product are you looking for? Choose one of these, "
                "or tell me what you need and I will find the closest matches: "
                f"{', '.join(category_names)}.",
                "show-categories",
                next_state="browsing",
                response_categories=category_names,
                selected_product_id=None if not session.get("productId") else "unchanged",
            )

        return respond(
            "Here is everything we have. Choose a product to see its image, "
            "description, price and available sizes.",
            "show-catalog",
            next_state="browsing",
            response_products=products,
            selected_product_id=None if not session.get("productId") else "unchanged",
        )

    if unknown_product:
        return respond("Which product do you mean? Send me the name or a link and I’ll check.", "conversation")

    if selected_product and not wants_catalog and not intent_is("policy_question"):
        if re.search(r"\breviews?\b", lowered_message) or intent_is("reviews"):
            reviews = list_public_product_reviews(
                database,
                session["businessId"],
                selected_product["id"],
            )
            seller_reviews = list_public_seller_reviews(
                database,
                session["businessId"],
            )
            product_rating = round(
                sum(review["rating"] for review in reviews) / len(reviews), 1
            ) if reviews else 0
            seller_average = round(
                sum(review["rating"] for review in seller_reviews) / len(seller_reviews),
                1,
            ) if seller_reviews else 0

            return respond(
                (
                    f"Here are verified reviews for {selected_product['name']}."
                    if reviews
                    else f"{selected_product['name']} does not have approved reviews yet."
                ),
                "show-reviews",
                next_state="browsing",
                product=selected_product,
                response_reviews=reviews[:6],
                review_summary={
                    "averageRating": product_rating,
                    "reviewCount": len(reviews),
                },
                seller_rating={
                    "businessName": catalog["business"].get("name", "Seller"),
                    "averageRating": seller_average,
                    "reviewCount": len(seller_reviews),
                    "recentReviews": seller_reviews[:3],
                },
                selected_product_id=selected_product["id"],
            )

        is_product_overview_request = message_is_only_a_product_name(message, explicitly_selected_product) or is_catalog_number_choice(message) or any(
            phrase in lowered_message
            for phrase in (
                "tell me about",
                "product details",
                "view details",
                "know more",
                "more about",
                "more info",
                "more detail",
                "full detail",
                "full info",
                "specs",
                "specification",
                "තව තොරතුරු",
                "மேலோம் தகவல்",
            )
        )

        feature_question = (
            referenced_product
            or noise_features and not message_is_only_a_product_name(message, selected_product)
            or intent_is("product_question") and not message_is_only_a_product_name(
                message, explicitly_selected_product,
            )
            or re.search(r"\b(?:how long|does it|is it|battery life|kohomada|eppadi)\b", lowered_message)
            or (re.match(r"(?:is|does|has|what)\b", lowered_message) or "?" in message)
            and re.search(r"\b(?:available|stock|price|warranty|capacity|battery|colour|color|anc)\b", lowered_message)
        )
        if is_product_overview_request and not feature_question:
            return product_overview(selected_product)

        # Follow-up questions get a focused answer instead of repeating the product card.
        generated_answer = generate_product_answer(
            message,
            selected_product,
            language,
            None,
            conversation_history,
        )
        reply_language = shopping_reply_language(language, message)
        # The model answers in the customer's language, so an English
        # phrase list can no longer tell whether it knew the answer. It
        # ends the reply with a status marker instead, in any language.
        answer_is_uncertain = (
            not generated_answer or MISSING_FACT_MARKER in generated_answer
            or (is_meta_chat or noise_features) and ANSWERED_MARKER not in generated_answer
        )

        if generated_answer:
            for marker in (MISSING_FACT_MARKER, ANSWERED_MARKER):
                generated_answer = generated_answer.replace(marker, "")
            generated_answer = generated_answer.strip()
        answer_is_uncertain = answer_is_uncertain or not generated_answer
        response_message = generated_answer
        noise_facts = {
            name: product_description_lines(selected_product, pattern) for name, pattern in noise_features.items()
        }
        if noise_facts and any(
            product_spec_support(facts, noise_features[name]) != {True} for name, facts in noise_facts.items()
        ):
            # A model cannot turn an ENC listing or a generic noise claim into confirmed ANC.
            answer_is_uncertain = True
            generated_answer = ""
        keywords = set(feature_terms(message, selected_product.get("name")))
        battery_question = keywords & {"battery", "mah", "playback", "runtime", "playtime"} or (
            "capacity" in keywords and product_description_lines(selected_product, BATTERY_CAPACITY)
        )
        if answer_is_uncertain:
            # Quote matching seller facts when AI is unavailable, without estimating missing runtime.
            terms = {term for key in keywords & FEATURE_SYNONYMS.keys() for term in FEATURE_SYNONYMS[key]}
            direct_facts = direct_spec_evidence(message, selected_product)
            direct_reply = False
            multiple_questions = bool(re.search(r"[?？؟]+\s*\w", message))
            if direct_facts:
                facts = direct_facts
                generated_answer = ""
                answer_is_uncertain = False
                direct_reply = True
            elif noise_facts:
                facts = list(dict.fromkeys(line for values in noise_facts.values() for line in values))
                answer_is_uncertain = bool(generated_answer) or any(
                    len(product_spec_support(values, noise_features[name])) != 1 for name, values in noise_facts.items()
                )
                direct_reply = not answer_is_uncertain
            elif battery_question:
                runtime = product_description_lines(selected_product, BATTERY_RUNTIME)
                runtime = [line for line in runtime if re.search(r"\d+(?:\.\d+)?\s*(?:h(?:rs?)?\b|hours?\b)", line, re.I)]
                capacity = product_description_lines(selected_product, BATTERY_CAPACITY)
                battery_details = product_description_lines(selected_product, re.compile(r"\bbatter(?:y|ies)\b", re.I))
                facts = list(dict.fromkeys([*runtime, *capacity, *battery_details]))
                asks_runtime = bool(re.search(r"\b(?:life|runtime|playback|playtime|hours?|lasts?|how long)\b", lowered_message))
                # "How many hours?" is not a request for capacity or charging
                # specs. Keep those as context when the actual duration is absent.
                focused_runtime = asks_runtime and not multiple_questions and not re.search(
                    r"\b(?:and|also|plus|capacity|m\s*ah|charg\w*|warranty|price)\b", lowered_message,
                )
                if runtime and focused_runtime:
                    facts = runtime
                    direct_reply = True
                answer_is_uncertain = bool(generated_answer) or not (runtime if asks_runtime else facts)
            else:
                # Find seller passages for features outside the built-in spec list.
                query_terms = evidence_words(" ".join([*keywords, *terms, search_terms]))
                facts = list(dict.fromkeys(
                    passage for field in ("description", "aiDescription")
                    if (passage := description_excerpt(selected_product.get(field), query_terms, 360, relevant_only=True))
                ))
            if not generated_answer:
                # Finding one spec cannot settle a second question during a provider outage.
                answer_is_uncertain = answer_is_uncertain or multiple_questions
                label = "seller-specs" if facts else "unknown"
                response_message = conversation_text(label, reply_language)
                if len(facts) == 1:
                    if direct_reply and not answer_is_uncertain and reply_language == "en":
                        response_message = facts[0]
                    else:
                        response_message += f" {facts[0]}"
                elif facts:
                    response_message += "\n" + "\n".join(f"• {fact}" for fact in facts[:4])
                if facts and multiple_questions:
                    response_message += f"\n\n{conversation_text('partial', reply_language)}"
                elif facts and answer_is_uncertain:
                    # A nearby seller fact does not answer the missing detail.
                    # State the limit rather than implying a follow-up.
                    response_message += f"\n\n{conversation_text('unknown', reply_language)}"
            elif battery_question and facts and not re.search(r"\d", generated_answer):
                facts_text = "\n".join(f"• {fact}" for fact in facts[:4])
                response_message += f"\n\n{conversation_text('seller-specs', reply_language)}\n{facts_text}"
            variants = selected_product.get("variants") or []
            if detail_topic and not multiple_questions:
                response_message = listing_detail_text(selected_product, detail_topic, reply_language)
                answer_is_uncertain = False
            if re.fullmatch(r"(?:warranty|what(?:'s| is) the warranty|warranty eka kohomada)", lowered_message.rstrip("?!. ")):
                months = selected_product.get("warrantyPeriodMonths")
                if months and months > 0:
                    response_message = conversation_text("warranty", reply_language, months=months)
                    answer_is_uncertain = False
        if answer_is_uncertain:
            # Group by catalogue data only. Never store the shopper's raw question as a dashboard label.
            topics = [key for key, pattern in FEATURE_PATTERNS.items() if pattern.search(message)]
            topics.extend(sorted(keywords & {"warranty", "playback", "battery", "charging", "bluetooth",
                                            "codec", "gps", "display", "compatibility", "material", "size"}))
            listing_gap = f"{selected_product['name']} · {', '.join(topics[:3]) or 'Other product details'}"
        if is_meta_chat and answer_is_uncertain:
            response_message += f"\n\n{conversation_text('ask-seller', reply_language)}"

        return respond(
            response_message,
            "product-answer",
            next_state="browsing",
            product=selected_product,
            selected_product_id=selected_product["id"],
            is_translated=True,
            offer_seller=is_meta_chat and answer_is_uncertain,
        )

    # The message named several products equally well. Asking which one is a
    # real answer; falling through to the generic prompt is a dead end that
    # also pages the seller for a question the catalogue can settle.
    if len(matching_products) > 1:
        # A feature named alongside the products is a filter, not noise. "sim
        # danna puluwan smart watch nadda" matched both watches on "smart
        # watch" and asked which one they meant - about two products that
        # neither support SIM.
        if feature_terms(message, shared_category_name(matching_products)):
            return category_response(
                shared_category_name(matching_products) or "products",
                matching_products,
                "I found more than one product matching that. Which one would "
                "you like to know about?",
            )

        return respond(
            "I found more than one product matching that. Which one would you "
            "like to know about?",
            "show-catalog",
            next_state="browsing",
            response_products=matching_products[:MAX_RESPONSE_PRODUCTS],
        )

    is_simple_greeting = intent_is("greeting") or normalized_phrase(message) in {
        normalized_phrase(phrase) for phrase in GREETING_PHRASES
    }

    # "What is your cheapest earbud", "anything under 3000", "can I return it"
    # and "do you accept cash on delivery" name no single product, so nothing
    # above matched. Only the catalogue and the seller's own policy text are
    # offered as facts.
    # Ambiguous scope: they are looking at one category and asked for a budget
    # without saying whether they mean that category or the whole shop.
    # Guessing either way is wrong half the time, so ask.
    if (
        has_price_constraint(message)
        and not named_category
        and session.get("lastCategoryShown")
        and current_state != "clarifying-scope"
    ):
        session_snapshot.reference.set(
            {"pendingBudgetQuestion": message},
            merge=True,
        )
        return respond(
            f"Just to be sure - are you asking about "
            f"{session['lastCategoryShown']} in that price range, or any "
            "product in the shop? Reply with the category name, or say "
            "'any product'.",
            "confirm-scope",
            next_state="clarifying-scope",
        )

    if has_price_constraint(message):
        budget_scope = category_products(
            products,
            named_category or session.get("lastCategoryShown"),
        ) if (named_category or session.get("lastCategoryShown")) else []
        budget_answer, named = catalogue_reply(
            message,
            budget_scope or products,
            language,
            store_policies,
            conversation_history,
        )

        if budget_answer:
            for marker in (MISSING_FACT_MARKER, ANSWERED_MARKER):
                budget_answer = budget_answer.replace(marker, "")
            return respond(
                budget_answer.strip(),
                "show-category",
                next_state="browsing",
                response_products=named[:MAX_RESPONSE_PRODUCTS],
                is_translated=True,
            )

    if named_category:
        matches = category_products(products, named_category)

        if matches:
            return category_response(
                named_category,
                matches,
                f"Here is what we have in {named_category}.",
            )

    if not is_simple_greeting and (
        (has_request_context() and getattr(g, "shopping_context", None))
        or (wants_catalog and search_terms)
        or intent_is("product_question", "policy_question", "unknown")
    ):
        # Scope to what they were just shown when the question names nothing.
        recent_category = None if named_category or wants_catalog else session.get("lastCategoryShown")
        scoped_products = (
            category_products(products, recent_category) if recent_category else []
        )

        if use_shown_scope and shown_products:
            scoped_products = shown_products
        catalogue_answer, named = catalogue_reply(
            message,
            scoped_products or products,
            language,
            store_policies,
            conversation_history,
        )

        if catalogue_answer and MISSING_FACT_MARKER in catalogue_answer:
            answer = catalogue_answer.replace(MISSING_FACT_MARKER, "").replace(ANSWERED_MARKER, "").strip()
            reply_language = shopping_reply_language(language, message)
            text = answer or conversation_text("unknown", reply_language)
            if is_meta_chat:
                text += f"\n\n{conversation_text('ask-seller', reply_language)}"
            return respond(text, "conversation", is_translated=True, offer_seller=is_meta_chat)
        if catalogue_answer and MISSING_FACT_MARKER not in catalogue_answer:
            for marker in (MISSING_FACT_MARKER, ANSWERED_MARKER):
                catalogue_answer = catalogue_answer.replace(marker, "")

            return respond(
                catalogue_answer.strip(),
                "show-catalog",
                next_state="browsing",
                response_products=named[:MAX_RESPONSE_PRODUCTS],
                selected_product_id=(
                    named[0]["id"] if len(named) == 1 else "unchanged"
                ),
                is_translated=True,
            )

    fallback_categories = catalogue_categories(products)

    # Before giving up: a half-named request usually reaches for one obvious
    # thing. "watches" is not "Smart watch" to the matcher, which is right -
    # a partial match is a guess - but a guess offered as a question costs
    # nothing, and "I did not catch which product you meant" ends the
    # conversation for a customer who was one word away.
    suggested_product = closest_product(message, products)

    if suggested_product:
        return respond(
            f"Did you mean the {suggested_product['name']}? Tell me yes and I "
            "will pull up its details, or say what you are looking for.",
            "show-catalog",
            next_state="browsing",
            response_products=[suggested_product],
        )

    suggested_category = closest_category(message, products)

    if suggested_category:
        return respond(
            f"Did you mean {suggested_category}? I can show you what we have "
            "there, or tell me more about what you are looking for.",
            "show-categories",
            next_state="browsing",
            response_categories=[suggested_category] + [
                name for name in fallback_categories if name != suggested_category
            ],
        )

    if is_meta_chat and not is_simple_greeting:
        reply_locale = shopping_reply_language(language, message)
        return respond(
            f"{conversation_text('unknown', reply_locale)}\n\n{conversation_text('ask-seller', reply_locale)}",
            "conversation", is_translated=True, offer_seller=True,
        )

    # Nothing matched. Offering the categories is a smaller ask than scrolling
    # a whole catalogue to work out what the shop even sells.
    if len(products) > BROWSABLE_CATALOGUE_SIZE and fallback_categories:
        return respond(
            "I did not catch which product you meant. What kind of item are "
            "you looking for? We have: "
            f"{', '.join(fallback_categories)}.",
            "show-categories",
            next_state="browsing",
            response_categories=fallback_categories,
        )

    return respond(
        "Hi! What are you looking for today?" if is_simple_greeting
        else "What are you looking for? Send me a product name or pick one below.",
        "show-catalog",
        next_state="browsing",
        response_products=products,
    )


def submit_chat_payment(database, reference, session, data_url, payment):
    # A payment form must match the order attached to the authorized session.
    order_id = session.get("orderId")
    if (not isinstance(payment, dict) or not order_id or payment.get("orderId") != order_id
            or session.get("state") != "completed"):
        raise ApiError("payment_order_changed", "This order is no longer active in the chat.", 409)
    if not data_url:
        raise ApiError("validation_error", "An image is required.", 422)
    report_id = payment.get("submissionId")
    if not isinstance(report_id, str) or not re.fullmatch(r"[0-9a-f]{32}", report_id):
        raise ApiError("validation_error", "Invalid receipt submission ID.", 422)
    try:
        amount_minor = parse_chat_transfer_amount(payment.get("amount"))
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    report_reference = chat_payment_report_reference(reference, report_id)
    report = report_reference.get().to_dict()
    if not report:
        # Keep receipt uploads private and use the same verification queue as chat receipts.
        if (session.get("paymentReceiptDraft") or {}).get("orderId") == order_id:
            raise ApiError("receipt_amount_pending", "Enter the amount for the previous receipt or type 'skip' first.", 409)
        order = database.collection("businesses").document(session["businessId"]).collection("orders").document(order_id)
        if not can_report_chat_transfer(order.get().to_dict() or {}):
            raise ApiError("payment_order_changed", "This order is no longer accepting bank transfer receipts.", 409)
        asset = upload_chat_data_url(data_url, session["businessId"], reference.id, review_photo=False)
        report = stage_chat_receipt(
            database, reference, session["businessId"], order_id, asset,
            report_reference=report_reference, amount_minor=amount_minor,
        )
    if not report or report["orderId"] != order_id:
        raise ApiError("payment_order_changed", "This order is no longer accepting bank transfer receipts.", 409)

    attachment = {"privateAttachment": report["receipt"]}
    locale = payment_reply_locale(stored=session.get("language", "en"), preferred=session.get("replyLocale"))
    caption = receipt_chat_text("caption", locale)
    if not report.get("publishedToChat"):
        # Retrying after a chat-write failure reuses the stored receipt and amount.
        save_chat_message(
            reference, "customer", caption,
            {**attachment, "kind": "image", "paymentReport": chat_payment_report_summary(report_id, report)},
            remember_for_ai=False,
        )
        report_reference.update({"publishedToChat": True})
        notify_seller_attention(database, reference, session["businessId"], caption)
    return {**attachment, "caption": caption}


def attach_public_chat_image(database, session_id, provided_token, payload):
    """Store one customer-sent image, such as a bank transfer slip.

    The image is uploaded to Cloudinary and recorded as a customer message, so
    it lands in the seller inbox next to the conversation it belongs to. The
    seller is notified because a slip is something they have to act on.
    """
    session_snapshot, session = authorize_public_chat_session(
        database,
        session_id,
        provided_token,
    )
    data_url = str(payload.get("image") or "").strip()

    if not data_url:
        raise ApiError("validation_error", "An image is required.", 422)

    if "payment" in payload:
        return submit_chat_payment(database, session_snapshot.reference, session, data_url, payload["payment"])

    # Payment, seller handoff and review attachments never go to the vision provider.
    until = session.get("photoSearchUntil")
    if (until and until > datetime.now(timezone.utc) and session.get("state") == "browsing"
            and not session.get("aiPaused") and not session.get("paymentReceiptDraft")
            and not payload.get("caption")):
        from app.services.media_service import shopping_photo
        session_snapshot.reference.update({"photoSearchUntil": None})
        label = read_product_label(shopping_photo(data_url))
        scope = session_catalog(database, session)["products"]
        matches = (exact_product_mentions(label, scope) or find_matching_products(label, scope)) if label and not label.isdecimal() else []
        cards = matches[:5]
        prompt = "Are any of these the model you meant?" if cards else "Please type the brand and model to narrow it down."
        language = session.get("language", "en")
        text = translate_chat_message(prompt, language)
        if cards:
            text += "\n" + "\n".join(f"{i}. {item['name']} – {money_text(item['sellingPriceMinor'])}"
                                      for i, item in enumerate(cards, 1))
        updates = {}
        if cards:
            ids = [item["id"] for item in cards]
            updates = {"lastShownProductIds": ids, "seenProductIds": ids, "previousShownProductIds": [],
                       "selectionIds": ids, "lastCategoryShown": shared_category_name(cards),
                       "selectedProductId": None, "detailProductId": None, "whatsappPreferences": {}}
        save_chat_message(session_snapshot.reference, "assistant", text, {"products": cards},
                          session_updates=updates)
        return {"message": text, "products": cards, "state": "browsing", "action": "show-category",
                "language": language, "photoSearch": True}

    try:
        caption = optional_text(payload.get("caption"), 300)
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    # Only an active review draft is allowed to create a public chat image.
    review_photo = session.get("state") == "collecting-review-photo"
    order_id = session.get("orderId") if session.get("state") == "completed" else None
    if order_id and (session.get("paymentReceiptDraft") or {}).get("orderId") == order_id:
        raise ApiError("receipt_amount_pending", "Enter the amount for the previous receipt or type 'skip' first.", 409)
    uploaded = upload_chat_data_url(
        data_url,
        session["businessId"],
        session_id,
        review_photo=review_photo,
    )
    attachment = {"imageUrl": uploaded["url"]} if review_photo else {"privateAttachment": uploaded}
    draft = stage_chat_receipt(
        database, session_snapshot.reference, session["businessId"], order_id, uploaded,
    ) if order_id and not review_photo else None
    save_chat_message(
        session_snapshot.reference,
        "customer",
        caption or "Sent an image.",
        {**attachment, "kind": "image"},
        remember_for_ai=draft is None,
    )

    # A photo sent while reviewing belongs to the review, not to the seller's
    # attention queue - nothing needs acting on, and the review is submitted
    # when the customer says they are done.
    if review_photo:
        review_draft = dict(session.get("reviewDraft") or {})
        review_draft["media"] = (review_draft.get("media") or [])[
            : MAX_REVIEW_PHOTOS - 1
        ] + [uploaded["url"]]
        session_snapshot.reference.set(
            {"reviewDraft": review_draft, "updatedAt": firestore.SERVER_TIMESTAMP},
            merge=True,
        )
        return {
            "imageUrl": uploaded["url"],
            "message": translate_chat_message(
                "Added to your review. Send another photo, or say done."
                if len(review_draft["media"]) < MAX_REVIEW_PHOTOS
                else "That is the last photo I can attach. Say done to send "
                "your review.",
                session.get("language", "en"),
            ),
        }

    # A bank slip needs a human to look at it and confirm the money.
    notify_seller_attention(
        database,
        session_snapshot.reference,
        session["businessId"],
        caption or "Customer sent an image",
    )
    if draft:
        locale = payment_reply_locale(stored=session.get("language", "en"), preferred=session.get("replyLocale"))
        prompt = receipt_chat_text("ask", locale, order_number=draft["orderNumber"])
        save_chat_message(session_snapshot.reference, "assistant", prompt, remember_for_ai=False)
        return {**attachment, "message": prompt}
    return {
        **attachment,
        "message": "Thank you. I have sent the image to the seller, and they "
                   "will confirm it shortly.",
    }


def create_public_chat_order(database, session_id, provided_token, payload, *, confirmed_amounts=None,
                             checkout_quote_revision=None):
    session_snapshot, session = authorize_public_chat_session(
        database,
        session_id,
        provided_token,
    )
    if checkout_quote_revision is not None:
        quote = require_checkout_quote(session, checkout_quote_revision)
        if quote["cart"] != checkout_cart_key(normalize_chat_cart(payload.get("items"))):
            raise stale_checkout_quote()

    customer_payload = payload.get("customer")

    if not isinstance(customer_payload, dict):
        raise ApiError("validation_error", "Customer details are required.", 422)

    # Contact details must come from this checkout or the session owner's Firebase identity.
    email_val = str(
        customer_payload.get("email")
        or payload.get("customerEmail")
        or ""
    ).strip()

    if not email_val and session.get("customerUid"):
        try:
            user_rec = firebase_auth.get_user(session["customerUid"])
            email_val = (user_rec.email or "").strip()
        except Exception:
            pass

    # Validate required details before matching a phone; a missing phone must never list all customers.
    customer_contact = validate_customer({**customer_payload, "email": email_val})
    try:
        delivery_note = optional_text(payload.get("deliveryNote"), 500)
        payment_method = optional_text(payload.get("paymentMethod"), 40) or "cod"
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    private_note = "Created through the public Vendly chatbot."
    if delivery_note:
        private_note = f"{private_note} Customer delivery note: {delivery_note}"

    # The customer said "half" or "full" in the chat. Converting that to money
    # is the seller's call once the transfer lands, so it is recorded as words
    # on the order rather than as a deposit amount nobody has received.
    deposit_intent = payload.get("depositChoice")
    if deposit_intent:
        stated = (
            "the full amount" if deposit_intent == "full"
            else "part of the total, balance on delivery"
        )
        private_note = (
            f"{private_note} Customer said they will bank transfer {stated}."
        )

    # The customer was quoted the cheapest courier for their district, so the
    # order is assigned that same courier instead of the dashboard's
    # quality-weighted recommendation. Both callers of this function - the chat
    # state machine and the storefront checkout - are covered here.
    courier_id = payload.get("courierId", "")

    if not courier_id:
        district = customer_contact["address"]["district"]
        cart_summary = summarize_chat_cart(
            normalize_chat_cart(payload.get("items")) or [],
            session_catalog(database, session)["products"],
        )
        quote = cheapest_courier_quote(
            database,
            session["businessId"],
            district,
            cart_weight_grams(cart_summary),
        )
        if not quote:
            # Don't let the seller/dashboard fallback pick a known exhausted
            # courier, or create a new guest contact when delivery can't proceed.
            raise ApiError("courier_required", "Delivery isn’t available right now. No order was placed.", 422)
        courier_id = quote["courier"]["id"]

    existing_customers = list_customers(
        database, session["businessId"], phone=customer_contact["normalizedPhone"],
    )
    register_checkout_customer = not existing_customers
    if register_checkout_customer:
        # Allocate an ID only, so rejected or stale checkouts cannot register
        # the shopper's contact or claim the phone number.
        new_customer_reference = (
            database.collection("businesses").document(session["businessId"]).collection("customers").document()
        )
        customer = {"id": new_customer_reference.id}
    else:
        customer = existing_customers[0]

    order_payload = {
        "customerId": customer["id"],
        "items": payload.get("items"),
        "deliveryAddress": customer_payload.get("address"),
        "courierId": courier_id,
        # "deposit" records that the customer intends to transfer. The amount
        # is deliberately left at zero: nothing has actually been received yet,
        # and marking money as paid before it arrives is a far worse error than
        # a seller having to confirm it.
        "paymentMethod": payment_method,
        # Payment status is server-owned. A transfer is always pending, but
        # a stale browser flag must never put a cash-on-delivery order on hold.
        "paymentPending": payment_method in {"paid", "deposit"},
        "source": "chatbot",
        "discountAmount": 0,
        "privateNote": private_note,
        "customerNote": delivery_note,
        "customerUid": session.get("customerUid", ""),
        "customerEmail": customer_contact["email"],
    }

    if session.get("productId"):
        for item in order_payload.get("items") or []:
            variant_snapshot = (
                database.collection("businesses")
                .document(session["businessId"])
                .collection("productVariants")
                .document(item.get("variantId", ""))
                .get()
            )

            if (
                not variant_snapshot.exists
                or variant_snapshot.to_dict().get("productId") != session["productId"]
            ):
                raise ApiError(
                    "product_link_restriction",
                    "This product link can only order the linked product.",
                    403,
                )

    try:
        order = create_order(
            database,
            session["businessId"],
            f"public-chat:{session_id}",
            order_payload,
            # This validated server argument cannot be selected through the order request body.
            customer_contact=customer_contact,
            confirmed_amounts=confirmed_amounts,
            **({"register_checkout_customer": True} if register_checkout_customer else {}),
            **({"checkout_quote_binding": (session_snapshot.reference, checkout_quote_revision)}
               if checkout_quote_revision is not None else {}),
        )
    except ApiError as error:
        if error.code == "customer_phone_already_exists":
            # The seller-facing error includes the competing profile ID.
            # A public retry must not disclose that private record.
            raise ApiError(
                "checkout_customer_conflict",
                "I couldn’t confirm the checkout contact. No order was placed. Please try again.",
                409,
            ) from error
        if error.code == "insufficient_stock":
            raise ApiError(error.code, "The requested quantity is unavailable. Try a smaller quantity.", 409) from error
        if error.code in {"courier_not_found", "invalid_courier", "waybill_range_exhausted"}:
            raise ApiError(
                error.code, "That delivery option isn’t available. No order was placed.", error.status_code,
            ) from error
        raise
    customer_summary = {
        "customerId": customer["id"],
        "name": customer_contact["name"],
        "phoneNumber": customer_contact["normalizedPhone"],
        "secondaryPhoneNumber": customer_contact["normalizedSecondaryPhone"],
        "email": customer_contact["email"],
        "address": customer_contact["address"],
    }
    session_update_dict = {
        "status": "completed",
        "state": "completed",
        "cart": [],
        "orderId": order["id"],
        "orderIds": firestore.ArrayUnion([order["id"]]),
        "customerDraft": customer_summary,
        "customerSummary": customer_summary,
        "checkoutQuote": None,
        "updatedAt": firestore.SERVER_TIMESTAMP,
    }
    if email_val:
        session_update_dict["customerEmail"] = email_val
    session_snapshot.reference.update(session_update_dict)
    confirmation = public_order_confirmation(order)

    # Bank details travel with the order that needs them, never with the
    # catalogue: published there they would be readable by anyone who loads the
    # storefront. This customer has just placed the order they apply to.
    if order_payload.get("paymentPending"):
        business_snapshot = (
            database.collection("businesses")
            .document(session["businessId"])
            .get()
        )
        bank_details = (
            bank_details_for_display((business_snapshot.to_dict() or {}).get("bankDetails"))
            if business_snapshot.exists
            else {}
        )
        confirmation["bankDetails"] = bank_details
        confirmation["paymentPending"] = True

        # Also written into the conversation. The confirmation page is closed
        # once; the chat is where the customer goes back to find the account
        # number when they are actually at their banking app.
        if bank_details.get("accountNumber"):
            reply_locale = payment_reply_locale(stored=session.get("language", "en"),
                                                 preferred=session.get("replyLocale"))
            message = confirmed_bank_transfer_text(
                bank_details, order.get("orderNumber", ""), order.get("totalAmountMinor"),
                deposit=order_payload.get("paymentMethod") == "deposit", locale=reply_locale,
            )
            payment_request = {"orderId": order["id"], "orderNumber": order.get("orderNumber", "")}
            confirmation["paymentRequest"] = {**payment_request, "message": message}
            save_chat_message(
                session_snapshot.reference, "assistant", message,
                {"action": "show-bank-details", "orderId": order["id"], "paymentRequest": payment_request},
                remember_for_ai=False,
            )

    return confirmation
