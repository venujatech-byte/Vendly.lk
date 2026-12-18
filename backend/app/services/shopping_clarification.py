"""Bounded read-only repair for an ambiguous shopping follow-up."""
import re
import unicodedata

from app.services.ai_service import money_text
from app.services.whatsapp_messages import conversation_text


_PRICE = {
    "en": r"(?:how much(?: is (?:it|this|that|this one|that one))?|(?:the )?price(?: please)?|what(?:'s| is) (?:the |its )?price)",
    "si": r"(?:(?:මේකෙ? |මේකේ |මේකෙ |මේ |ඒකෙ |ඒකේ )?(?:මිල|ගාන|ගණන) (?:කීයද|කොච්චරද)|(?:මේක|ඒක) (?:කීයද|කොච්චරද))",
    "si-Latn": r"(?:(?:(?:meka|meke|eka|eke) )?(?:(?:price eka|price|gana|mila) )?(?:kiyada|keeyada|kochcharada))",
    "ta": r"(?:(?:இதன் |இதோட |இதோடய |இந்தப் பொருளின் |இந்த பொருளின் )?விலை(?: என்ன| எவ்வளவு)|இது எவ்வளவு)",
}
_STOCK = {
    "en": r"(?:(?:is (?:it|this|that|this one|that one) )?(?:in stock|available)(?: now)?|stock(?: please)?)",
    "si": r"(?:(?:මේක |ඒක )?(?:stock |ස්ටොක් )?තියෙනවද|(?:මේක|ඒක) ගන්න තියෙනවද)",
    "si-Latn": r"(?:(?:meka |eka )?(?:stock )?(?:thiyenawada|tiyenawada|thiyenavada|tiyenavada)|(?:meka|eka) ganna puluwanda)",
    "ta": r"(?:(?:இது |அது )?(?:(?:கையிருப்பில் |ஸ்டாக் |stock )?(?:இருக்கா|இருக்கிறதா)|கிடைக்குமா))",
}
NUMBER_WORDS = {
    "first": 1, "palaweni": 1, "palaweni eka": 1, "පළවෙනි එක": 1, "පළමු එක": 1, "முதல் ஒன்று": 1, "முதலாவது": 1,
    "second": 2, "deweni": 2, "deweni eka": 2, "දෙවෙනි එක": 2, "දෙවැනි එක": 2, "இரண்டாவது": 2, "ரெண்டாவது": 2,
    "third": 3, "thunweni": 3, "thunweni eka": 3, "තුන්වෙනි එක": 3, "மூன்றாவது": 3,
    "fourth": 4, "hatharaweni": 4, "hatharaweni eka": 4, "හතරවෙනි එක": 4, "நான்காவது": 4,
}
MAX_CHOICES = 4


def plain_text(value):
    text = unicodedata.normalize("NFC", str(value)).replace("’", "'").casefold()
    return " ".join(text.split()).rstrip(" ?？!.。")


def listing_topic(message, product_name=None):
    text = plain_text(message)
    if product_name:
        # Only a full catalogue name in a factual shopper question is a
        # referent. Keep "buy it", combinations and other intents out.
        name = plain_text(product_name)
        marker = "\ufff0"
        if not name or marker in text:
            return None, None
        text, found = re.subn(r"(?<!\w)" + re.escape(name) + r"(?!\w)", marker, text)
        if found != 1:
            return None, None
        if re.fullmatch(r"(?:how much (?:is|are) (?:the )?|(?:what(?:'s| is) the )?price (?:of|for) (?:the )?)"
                        + marker, text):
            return "price", "en"
        if re.fullmatch(r"(?:(?:is|are) |do you have )(?:the )?" + marker + r" (?:in stock|available)(?: now)?", text):
            return "stock", "en"
        if not text.startswith(marker + " "):
            return None, None
        text = re.sub(r"^(?:eke |eka |එකේ |එක )", "", text[len(marker) + 1:])
    for topic, phrases in (("price", _PRICE), ("stock", _STOCK)):
        for locale, pattern in phrases.items():
            if re.fullmatch(pattern, text):
                # An isolated English retail word is used in all four languages.
                return topic, None if text in {"price", "stock", "available", "in stock"} else locale
    return None, None


def listing_choice(message, offered, tapped_id=None):
    """Return (choice attempted, chosen ID). Never treat an order phrase as a tap."""
    if tapped_id is not None:
        matched = any(item and item["id"] == tapped_id for item in offered)
        return matched, tapped_id if matched else None
    text = plain_text(message)
    match = re.fullmatch(r"(?:option |#)?([0-9]{1,2})(?:st|nd|rd|th)?", text)
    ordinal = int(match[1]) if match else NUMBER_WORDS.get(text.removesuffix(" one"))
    if ordinal is not None:
        chosen = offered[ordinal - 1] if 1 <= ordinal <= len(offered) else None
        return True, chosen["id"] if chosen else None
    named = [item["id"] for item in offered if item and text == plain_text(item["name"])]
    return bool(named), named[0] if len(named) == 1 else None


def listing_detail_text(product, topic, locale):
    variants = product.get("variants") or []
    items = variants or [product]
    in_stock = [item for item in items if type(item.get("availableStock")) is int and item["availableStock"] > 0]
    unrecorded = [item for item in items if type(item.get("availableStock")) is not int]
    if topic == "stock" or not (in_stock or unrecorded):
        key = "in-stock" if in_stock else "listing-stock-not-listed" if unrecorded else "out-of-stock"
        return conversation_text(key, locale, product=product["name"])
    if not in_stock:
        # Quote only a published price and make the stock limit explicit.
        prices = [item["sellingPriceMinor"] for item in unrecorded
                  if type(item.get("sellingPriceMinor")) is int and item["sellingPriceMinor"] > 0]
        if prices:
            price = conversation_text("price-from" if len(set(prices)) > 1 else "price", locale,
                                      product=product["name"], amount=money_text(min(prices)))
            return price + " " + conversation_text("listing-stock-not-listed", locale, product=product["name"])
    prices = {
        price for item in in_stock if type(price := item.get("sellingPriceMinor")) is int and price > 0
    }
    if not prices:
        return conversation_text("listing-price-not-listed", locale, product=product["name"])
    return conversation_text(
        "price-from" if len(prices) > 1 else "price", locale,
        product=product["name"], amount=money_text(min(prices)),
    )
