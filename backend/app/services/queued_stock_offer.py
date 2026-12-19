"""Pin and recheck only the public saleable offer in a queued Meta stock notice."""
import hashlib
import json
import re
import secrets
from datetime import datetime, timezone

from google.api_core.exceptions import GoogleAPICallError, RetryError


STOCK_WATCH_CLAIM = "availabilityAlertClaimId"
_LISTING_EVIDENCE = ("name", "categoryName", "description", "aiDescription", "productSize", "brand", "colourName")
_VARIANT_EVIDENCE = ("size", "sku")
_SALEABLE = {"in-stock", "low-stock"}


def clear_stock_watch(reference):
    # Explicit stop also revokes a queued claim after its watch was consumed.
    reference.update({"availabilityOffer": None, "availabilityWatch": None, STOCK_WATCH_CLAIM: None})


def _doc_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value))


def _lkr(currency):
    return isinstance(currency, str) and currency.strip().upper() == "LKR"


def _positive(value):
    return type(value) is int and value > 0


def _within_ceiling(price, ceiling):
    return _positive(price) and (ceiling is None or _positive(ceiling) and price <= ceiling)


def _unexpired(value):
    return isinstance(value, datetime) and value.tzinfo is not None and value > datetime.now(timezone.utc)


def _public_evidence(record, fields):
    evidence = [record.get(field) or "" for field in fields]
    if not all(isinstance(value, str) for value in evidence):
        return None
    return hashlib.sha256(json.dumps(evidence, ensure_ascii=False).encode()).hexdigest()


def bind_queued_stock_offer(watch, match, business):
    """Pin one saleable variant that actually backed the already matched price."""
    product_id = match.get("id")
    price = match.get("sellingPriceMinor")
    ceiling, expiry = watch.get("ceilingMinor"), watch.get("expiresAt")
    catalogue_currency = business.get("currency", "LKR")
    if (not _doc_id(product_id) or not _lkr(catalogue_currency)
            or not _lkr(match.get("currency", catalogue_currency))
            or not _within_ceiling(price, ceiling) or not _unexpired(expiry)):
        return None
    listing = _public_evidence(match, _LISTING_EVIDENCE)
    if not listing:
        return None
    for variant in match.get("variants") or []:
        variant_id = variant.get("id")
        choice = _public_evidence(variant, _VARIANT_EVIDENCE)
        if (_doc_id(variant_id) and choice and _lkr(variant.get("currency", catalogue_currency))
                and _positive(variant.get("availableStock"))
                and type(variant.get("sellingPriceMinor")) is int and variant["sellingPriceMinor"] == price):
            return {"claimId": secrets.token_hex(16), "productId": product_id, "variantId": variant_id,
                    "priceMinor": price, "ceilingMinor": ceiling, "expiresAt": expiry,
                    "listingEvidence": listing, "variantEvidence": choice}
    return None


def queued_stock_offer_current(database, business_id, claim, *, transaction=None):
    """Use current tenant-scoped public pricing evidence, never the store cache or inventory internals."""
    product_id, variant_id = claim.get("productId"), claim.get("variantId")
    price = claim.get("priceMinor")
    if (not all(_doc_id(value) for value in (business_id, product_id, variant_id))
            or not _within_ceiling(price, claim.get("ceilingMinor")) or not _unexpired(claim.get("expiresAt"))):
        return False
    def projected(reference, fields):
        options = {"transaction": transaction} if transaction is not None else {}
        return reference.get(field_paths=fields, **options).to_dict() or {}

    try:
        seller_ref = database.collection("businesses").document(business_id)
        seller = projected(seller_ref, ("status", "currency", "shortCode"))
        store_code = seller.get("shortCode")
        # The presentation catalogue's LKR fallback isn't a verified seller
        # denomination. Only an explicitly stored LKR may be inherited below.
        currency = seller.get("currency")
        if seller.get("status") != "active" or not _lkr(currency) or not _doc_id(store_code):
            return False
        link = projected(database.collection("shortLinks").document(store_code), ("status", "type", "businessId"))
        if link.get("status") != "active" or link.get("type") != "store" or link.get("businessId") != business_id:
            return False
        product = projected(seller_ref.collection("products").document(product_id),
                            ("status", "currency", "availableStock", "stockStatus", *_LISTING_EVIDENCE))
        evidence = _public_evidence(product, _LISTING_EVIDENCE)
        if (product.get("status") != "active" or not _lkr(product.get("currency", currency))
                or not _positive(product.get("availableStock"))
                or product.get("stockStatus") not in _SALEABLE or not evidence or evidence != claim.get("listingEvidence")):
            return False
        variant = projected(seller_ref.collection("productVariants").document(variant_id),
                            ("productId", "status", "currency", "stockAvailable", "stockStatus",
                             "sellingPriceMinor", *_VARIANT_EVIDENCE))
        choice = _public_evidence(variant, _VARIANT_EVIDENCE)
        return (variant.get("productId") == product_id and variant.get("status") == "active"
                and _lkr(variant.get("currency", currency))
                and _positive(variant.get("stockAvailable")) and variant.get("stockStatus") in _SALEABLE
                and type(variant.get("sellingPriceMinor")) is int and variant["sellingPriceMinor"] == price
                and bool(choice) and choice == claim.get("variantEvidence") and _unexpired(claim.get("expiresAt")))
    except (GoogleAPICallError, RetryError):
        # A catalogue read we couldn't verify cannot revive a one-time offer.
        return False
