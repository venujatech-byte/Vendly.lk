"""A session-bound reference to the exact cart shown on a web checkout card."""
import secrets

from google.cloud import firestore

from app.core.errors import ApiError


def checkout_cart_key(cart):
    if cart is None:
        return {}
    if not isinstance(cart, list):
        return None
    key = {}
    for row in cart:
        if (not isinstance(row, dict) or not isinstance(row.get("variantId"), str)
                or type(row.get("quantity")) is not int):
            return None
        key[row["variantId"]] = row["quantity"]
    return key


def new_checkout_quote(cart):
    return {"revision": secrets.token_urlsafe(18), "cart": checkout_cart_key(cart)}


def stale_checkout_quote():
    return ApiError(
        "checkout_quote_stale",
        "That checkout card is no longer current. Review the latest quote, "
        "or reply 'change order' to review checkout again.",
        409,
    )


def stored_checkout_quote(session):
    quote = session.get("checkoutQuote")
    if not isinstance(quote, dict):
        return None
    expected = quote.get("revision")
    if not isinstance(expected, str) or not expected or not expected.isascii() or not isinstance(quote.get("cart"), dict):
        return None
    return quote


def require_checkout_quote(session, revision):
    quote = stored_checkout_quote(session)
    if (session.get("state") != "awaiting-confirmation" or session.get("status") != "active"
            or session.get("aiPaused") or not quote or not isinstance(revision, str)
            or not revision.isascii() or not secrets.compare_digest(quote["revision"], revision)
            or quote["cart"] != checkout_cart_key(session.get("cart"))):
        raise stale_checkout_quote()
    return quote


def update_checkout_at_revision(database, session_reference, revision, changes):
    """Compare and update together before publishing a versioned button reply."""
    @firestore.transactional
    def update(transaction):
        row = session_reference.get(transaction=transaction).to_dict() or {}
        require_checkout_quote(row, revision)
        transaction.update(session_reference, changes)

    update(database.transaction())
