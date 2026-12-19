"""Published currency/scope and exact local SKU quotes, never checkout totals."""
from dataclasses import dataclass
import re
import unicodedata

from app.services.shopping_clarification import listing_topic
from app.services.shopping_split_names import split_name_reference
from app.services.whatsapp_messages import conversation_text


_SHIPPING = r"(?:delivery|shipping|courier|postage|parcel\s+charge|ඩිලිවරි|ඩෙලිවරි|விநியோக|டெலிவரி)"
_EXCLUDE_SHIPPING = re.compile(
    rf"\b(?:before|without|excluding|not including)\s+(?:the\s+)?{_SHIPPING}(?:\s+(?:costs?|fees?|charges?))?"
    rf"|{_SHIPPING}(?:\s+(?:costs?|fees?|charges?))?\s+(?:nathuwa|natuwa|nethuwa|නැතුව|இல்லாமல்)"
    r"|விநியோகக் கட்டணம் சேர்க்காமல்", re.I,
)
_NEW_FREIGHT = re.compile(
    rf"\b(?:what(?:'s| is)|how much|calculate|quote)\s+(?:the\s+)?{_SHIPPING}(?:\s+(?:costs?|fees?|charges?))?"
    rf"|{_SHIPPING}\s+to\s+\S|කුරියර් ගාස්තුව කීයද|விநியோகக் கட்டணம் எவ்வளவு", re.I,
)
_PRICE = re.compile(
    r"\b(?:how much|(?:item|unit|whole) price|price|cost|kiyada|keeyada|gana[na]* kiyada)\b"
    r"|මිල|ගාණ|කීයද|விலை|எவ்வளவு", re.I,
)
_AMOUNT_WORD = re.compile(r"\b(?:lkr|rs\.?|rupees?|posted (?:price|amount))\b|රුපියල්|ගාණ|ரூபாய்", re.I)
_CENTS = re.compile(
    r"\b(?:to the (?:nearest )?cent|including (?:the )?cents|with (?:the )?cents|"
    r"without rounding(?: the price)?|no rounding|exact price|exact cents)\b"
    r"|cents එක්කම|සත එක්කම|சதத்துடன்", re.I,
)
_LOCAL_UNIT = re.compile(
    r"\b(?:in|denominated in) (?:LKR|(?:Sri Lankan )?rupees)\b|"
    r"\bLKR\s*(?:වලින්|walin|[-–]?(?:இல்|ல்))",
    re.I,
)
_CURRENCY_WORD = (
    r"(?:USD|US\s*\$|(?:US|American)\s+dollars?|EUR|euros?|GBP|British pounds?|INR|Indian rupees?|AUD|Australian dollars?|"
    r"CAD|Canadian dollars?|SGD|Singapore dollars?|JPY|Japanese yen|AED|UAE dirhams?|CNY|Chinese yuan)"
)
_FOREIGN_UNIT = re.compile(
    rf"\b(?:in|denominated in)\s+(?P<prefix>{_CURRENCY_WORD})(?!\w)|\b(?P<axis>{_CURRENCY_WORD})\s+"
    r"(?:(?:item |unit )?price|cost|amount|වලින්|walin)(?!\w)"
    rf"|\b(?P<ta>{_CURRENCY_WORD})\s*[-–]?(?:இல்|ல்)(?!\w)",
    re.I,
)
_LOCAL_CURRENCY_WORD = r"(?:LKR|(?:Sri Lankan )?rupees)"
_CURRENCY_CHOICE = re.compile(
    rf"\b(?:{_LOCAL_CURRENCY_WORD}\s*(?:or|and|/)\s*(?P<foreign_after>{_CURRENCY_WORD})|"
    rf"(?P<foreign_before>{_CURRENCY_WORD})\s*(?:or|and|/)\s*{_LOCAL_CURRENCY_WORD})(?!\w)", re.I,
)
_AMBIGUOUS_DOLLAR = re.compile(r"\b(?:in|denominated in)\s+(?:dollars?\b|\$(?=$|[\s.,?;!]))", re.I)
_FOREIGN_CODES = {
    "us dollar": "USD", "us dollars": "USD", "american dollar": "USD", "american dollars": "USD",
    "euro": "EUR", "euros": "EUR",
    "british pound": "GBP", "british pounds": "GBP", "indian rupee": "INR", "indian rupees": "INR",
    "australian dollar": "AUD", "australian dollars": "AUD", "canadian dollar": "CAD", "canadian dollars": "CAD",
    "singapore dollar": "SGD", "singapore dollars": "SGD", "japanese yen": "JPY",
    "uae dirham": "AED", "uae dirhams": "AED", "chinese yuan": "CNY",
}
_SHOP_DENOMINATION = re.compile(
    rf"(?:prices?\s+(?:are|is)\s+(?:listed\s+)?in|(?:this |the )?(?:shop|store|seller)\s+"
    rf"(?:posts|publishes|lists)\s+prices?\s+in)\s+(?P<currency>LKR|Sri Lankan rupees?|{_CURRENCY_WORD})[.!]?",
    re.I,
)

_QUESTION = re.compile(r"[?？]|\b(?:what|how|is|does|can|kiyada|thiyenawada)\b|කියන්න|කීයද|எவ்வளவு|சொல்லுங்கள்", re.I)
_PURCHASE = re.compile(
    r"\b(?:add\b[^.!?]{0,60}\bto (?:my |the )?(?:cart|basket)|add it|checkout|voucher|coupon|refund|"
    r"(?:my|that) order|place (?:the |an |my )?order|buy now|(?:i want|i would like) to (?:buy|order|reserve)|"
    r"(?:please|can you) (?:reserve|hold|order|buy)|(?:update|change) (?:my|the) (?:basket|cart|order)|"
    r"(?:confirm|cancel) (?:an? |the |my )?order|account (?:number|details)|bank transfer|deposit)\b"
    r"|ඇණවුම|ගිණුම් අංකය|கூடையில் சேர்க்க|வங்கிக் கணக்கு", re.I,
)
_GIFT_NOTE = re.compile(r"\b(?:printed\s+)?gift note\b|තෑගි සටහන|பரிசுக் குறிப்பு", re.I)
_GIFT_ASK = re.compile(r"\b(?:fee|charge|price|cost|optional|with|included|ekath ekka)\b|ගාණ|මිල|கட்டணம்", re.I)
_GIFT_WITH = re.compile(
    r"\b(?:with (?:an? |the )?(?:optional )?(?:printed )?gift note|gift note ekath ekka)\b", re.I,
)
_USD = re.compile(r"\b(?:usd|(?:us\s+)?dollars?)\b|ඩොලර්|டாலர்|\$", re.I)
_RUPEES = re.compile(r"\b(?:lkr|rupees?)\b|රුපියල්|ரூபாய்", re.I)
_FX = re.compile(r"\b(?:exchange rate|currency conversion|convert\w*|(?:exact|live) usd amount)\b|විනිමය අනුපාත|மாற்று விகிதம்", re.I)
_SELLER = re.compile(r"\b(?:this shop|(?:this|your) store|seller|listed|listing|published|me shop eken)\b|කඩේ|பட்டியல்", re.I)
_SURCHARGE = re.compile(
    r"\b(?:international bank surcharge|foreign (?:card|bank) (?:fees?|surcharges?)|"
    r"international card (?:fees?|surcharges?))\b|විදේශ කාඩ්\s+ගාස්තු|வெளிநாட்டு அட்டை கட்டணம்", re.I,
)
_INCLUSION = re.compile(
    r"\b(?:includ\w*|separate(?:ly)?|part of|already in)\b|වෙනම|ඇතුළත්ද|ගණන් කරලා|தனியா|உள்ளடங்க", re.I,
)
_UNSAFE_SCOPE = re.compile(
    r"\b(?:total|sub[- ]?total|qty|quantity|units?|pieces|compared? to|versus|cheaper|budget|under|at most|"
    r"less than|no more than|at or below|at or under|or less|price (?:limit|cap)|ceiling)\b"
    r"|එකතුව|மொத்தம்", re.I,
)
_OPTION_VALUE = r"[a-z0-9][a-z0-9_.-]{0,31}"
_OPTION_NAME = re.compile(
    rf"(?:\((?P<paren_kind>sku)\s+(?P<paren_label>{_OPTION_VALUE})\)"
    rf"|(?<!\w)(?P<kind>variant|sku|option|size|colou?r)\s+(?P<label>{_OPTION_VALUE})"
    rf"|(?<![\w.-])(?P<tail_label>{_OPTION_VALUE})\s+(?P<tail_kind>variant|option|size|colou?r))$",
    re.I,
)

_FEE = r"LKR\s+(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,8})(?:\.[0-9]{2})?"
_NOTE_STATEMENT = re.compile(
    rf"(?:(?:a\s+)?(?:printed\s+)?gift note is an optional {_FEE} line item"
    rf"|optional (?:printed\s+)?gift note\s*:\s*{_FEE}|(?:a\s+)?printed gift note costs {_FEE})[.!]?", re.I,
)
_SHIPPING_STATEMENT = re.compile(
    r"(?:delivery|shipping)(?: (?:charges?|costs?|fees?))? (?:is|are) calculated separately "
    r"from (?:the )?(?:[a-z][a-z -]{0,70} )?price[.!]?", re.I,
)
_FX_STATEMENT = re.compile(
    r"(?:the )?(?:shop|store|seller) (?:does not|doesn't) (?:quote|publish|provide) "
    r"(?:live )?(?:currency )?exchange rates[.!]?", re.I,
)
_LIMIT_CONTINUATION = re.compile(
    r"^(?:only (?:available )?(?:if|for|when|after)|except (?:if|for|when)|"
    r"(?:this|that|the) (?:charge|option|rule|fee) applies)\b", re.I,
)
_SINGLISH = re.compile(r"\b(?:eka|eken|nathuwa|kiyada|thiyenawada|karanawada|nathnam)\b", re.I)
_DASHES = str.maketrans("‐‑‒–—−’", "------'")


@dataclass(frozen=True)
class ItemMoneyQuestion:
    kind: str
    wording: str
    locale: str | None
    requested_currency: str | None = None


def _currency_code(value):
    if not isinstance(value, str):
        return None
    token = " ".join(value.casefold().split())
    if re.fullmatch(r"us\s*\$", token):
        return "USD"
    if token in {"sri lankan rupee", "sri lankan rupees"}:
        return "LKR"
    return _FOREIGN_CODES.get(token) or (token.upper() if re.fullmatch(r"[a-z]{3}", token) else None)


def catalogue_price_currency(business, product=None):
    # The public catalogue schema defaults an absent legacy business field to
    # LKR; an explicit empty or conflicting currency is not that default.
    configured = _currency_code(business.get("currency", "LKR"))
    if not configured:
        return None
    if product and "currency" in product and _currency_code(product["currency"]) != configured:
        return None
    faq = business.get("storefrontFaq")
    if isinstance(faq, str):
        for line in re.split(r"\n+|(?<=[.!?])\s+", faq):
            if match := _SHOP_DENOMINATION.fullmatch(line.strip()):
                if _currency_code(match["currency"]) != configured:
                    return None
    return configured


def listing_row_currency_matches(row, currency):
    return currency == "LKR" and ("currency" not in row or _currency_code(row["currency"]) == currency)


def _money_scope(scope):
    # Normalize just an explicit positive item-price frame. A limit,
    # a negation, or an unmatched listing must not gain authority here.
    scope = re.sub(r"^what(?:'s| is) (?:the )?exact (?=item price (?:of|for)\b)",
                   "what is the ", scope.lstrip(" ,;:.!?"), flags=re.I)
    scope = _CENTS.sub(" ", re.sub(r"\bexact (?=price\b)", "", scope, flags=re.I))
    scope = _LOCAL_UNIT.sub(" ", scope)
    scope = re.sub(r"\b(?:what is|what's) (?:the )?(?=price\b)", "what is the ", scope, flags=re.I)
    scope = re.sub(r"මිල\s+කියන්න[.!?]?$", "මිල කීයද", scope)
    scope = re.sub(r"விலை\s+சொல்லுங்கள்[.!?]?$", "விலை என்ன", scope)
    return " ".join(scope.split()).strip(" ,;:.!?")


def item_money_question(message):
    text = " ".join(unicodedata.normalize("NFKC", message).translate(_DASHES).split())
    if not _QUESTION.search(text) or _PURCHASE.search(text):
        return None
    scope = _EXCLUDE_SHIPPING.sub(" ", text)
    if _NEW_FREIGHT.search(scope):
        return None
    locale = ("si" if re.search(r"[\u0d80-\u0dff]", text) else
              "ta" if re.search(r"[\u0b80-\u0bff]", text) else "si-Latn" if _SINGLISH.search(text) else None)
    if _SURCHARGE.search(text) and _SELLER.search(text):
        return ItemMoneyQuestion("surcharge", text, locale)
    if _FX.search(text) and _SELLER.search(text):
        return ItemMoneyQuestion("exchange", text, locale)
    if (_PRICE.search(text) and not (_FX.search(text) or _UNSAFE_SCOPE.search(scope)
                                     or re.search(_SHIPPING, scope, re.I))):
        if choice := _CURRENCY_CHOICE.search(scope):
            wording = scope[:choice.start()] + " " + scope[choice.end():]
            wording = re.sub(r"\b(?:in|denominated in)\s*(?=$|[?!.;,])", " ", wording, flags=re.I)
            foreign_code = _currency_code(choice["foreign_after"] or choice["foreign_before"])
            return ItemMoneyQuestion("currency", _money_scope(wording), locale, foreign_code)
        if foreign := _FOREIGN_UNIT.search(scope):
            unit = next(value for value in foreign.group("prefix", "axis", "ta") if value)
            # Keep the price axis when the currency modifies its noun.
            substitute = " " + scope[foreign.start("axis") + len(unit):foreign.end()] + " " if foreign["axis"] else " "
            wording = _money_scope(scope[:foreign.start()] + substitute + scope[foreign.end():])
            return ItemMoneyQuestion("foreign-unit", wording, locale, _currency_code(unit))
        if _AMBIGUOUS_DOLLAR.search(scope):
            return ItemMoneyQuestion("foreign-unit", _money_scope(_AMBIGUOUS_DOLLAR.sub(" ", scope)), locale)
    if _USD.search(text) and _RUPEES.search(text) and not _FX.search(text):
        return ItemMoneyQuestion("currency", text, locale)
    if _USD.search(text) or _FX.search(text):
        return None
    if _GIFT_NOTE.search(text) and _GIFT_ASK.search(text) and _PRICE.search(text):
        return ItemMoneyQuestion("gift_note", scope, locale)
    if _INCLUSION.search(text) and _AMOUNT_WORD.search(text) and re.search(_SHIPPING, scope, re.I):
        return ItemMoneyQuestion("freight_scope", text, locale)
    if (_PRICE.search(text) and (scope != text or _CENTS.search(text) or _LOCAL_UNIT.search(text))
            and not (_UNSAFE_SCOPE.search(scope) or re.search(_SHIPPING, scope, re.I))):
        return ItemMoneyQuestion("unit", _money_scope(scope), locale)
    return None


def _only_published_statement(faq, pattern):
    if not isinstance(faq, str):
        return None
    lines = [line.strip() for line in re.split(r"\n+|(?<=[.!?])\s+", faq) if line.strip()]
    occurrences = []
    for index, line in enumerate(lines):
        if not pattern.fullmatch(line):
            if (pattern is _NOTE_STATEMENT and _GIFT_NOTE.search(line) and re.search(_FEE, line, re.I)
                    or pattern is _SHIPPING_STATEMENT and re.search(
                        r"\b(?:free (?:shipping|delivery)|(?:shipping|delivery) (?:is )?included|"
                        r"price includes (?:shipping|delivery))\b", line, re.I)):
                # A differently qualified advertised charge is not a single
                # general fee, even if another sentence matches our grammar.
                return None
            continue
        # Nothing is inferred from a rule with a separate, unbound condition.
        if index + 1 < len(lines) and _LIMIT_CONTINUATION.search(lines[index + 1]):
            return None
        occurrences.append(line)
    statements = list(dict.fromkeys(occurrences))
    return statements[0] if len(statements) == 1 else None


def _lkr(minor):
    rupees, cents = divmod(minor, 100)
    return f"LKR {rupees:,}.{cents:02d}"


def _is_exact_item_price(wording, product):
    if listing_topic(wording, product["name"], item_price=True)[0] == "price":
        return True
    reference = split_name_reference(wording, (product,))
    return bool(reference and listing_topic(wording, reference.phrase, item_price=True)[0] == "price")


def _unit_price(question, product, locale, currency):
    if not product:
        return conversation_text("item-quote-product", locale)
    wording = question.wording
    options = []
    if not _is_exact_item_price(wording, product):
        # Consume only explicitly marked option labels at the end of a
        # positively bound item-price question, never words inside its name.
        for _ in range(2):
            option = _OPTION_NAME.search(wording)
            if option is None:
                break
            kind = option["paren_kind"] or option["kind"] or option["tail_kind"]
            label = option["paren_label"] or option["label"] or option["tail_label"]
            options.append((kind.casefold(), label.casefold()))
            wording = wording[:option.start()].strip(" ,;:.!?")
        if not _is_exact_item_price(wording, product):
            return None
    if currency != "LKR":
        return _TEMPLATES[locale]["lkr-unknown"].format(product=product["name"])

    variants = product.get("variants") or []
    if options:
        def option_matches(row, kind, label):
            fields = (("sku",) if kind == "sku" else ("size",) if kind == "size" else
                      ("colourName", "colorName", "size") if kind in {"color", "colour"} else
                      ("size", "sku", "colourName", "colorName"))
            return any(str(row.get(field) or "").strip().casefold() == label for field in fields)
        matching = [row for row in variants if all(option_matches(row, kind, label) for kind, label in options)]
        row = matching[0] if len(matching) == 1 else None
    elif product.get("hasSizes") or len(variants) > 1:
        row = None
    elif variants:
        row = variants[0] if str(variants[0].get("size") or "").strip().casefold() in {"", "standard"} else None
    else:
        # The displayed product card price is not an orderable SKU.
        return _TEMPLATES[locale]["unit-unknown"].format(product=product["name"])
    if row is None:
        return conversation_text("item-quote-option", locale, product=product["name"])
    if not listing_row_currency_matches(row, currency):
        return _TEMPLATES[locale]["lkr-unknown"].format(product=product["name"])
    price, stock = row.get("sellingPriceMinor"), row.get("availableStock")
    if type(price) is not int or price <= 0 or type(stock) is not int or stock <= 0:
        return _TEMPLATES[locale]["unit-unknown"].format(product=product["name"])
    label = (row.get("size") or row.get("sku")) if options else ""
    name = f"{product['name']} · {label}" if label else product["name"]
    return conversation_text("item-quote-price", locale, product=name, amount=_lkr(price))


_TEMPLATES = {
    "en": {
        "currency": "The shop lists prices in LKR (Sri Lankan rupees). I can’t confirm a posted {currency} price.",
        "exchange": "I can’t confirm a shop exchange rate or quote a USD conversion.",
        "surcharge": "I can’t confirm an international bank or card surcharge from this shop’s listing.",
        "freight_scope": "I don’t see whether delivery is included in that published price.",
        "gift_note": "I can’t confirm the gift-note fee from this listing, or quote a combined total.",
        "gift-published": "Seller’s published note: {quote} I can’t confirm a combined item-and-note total.",
        "unit-unknown": "I can’t confirm a current buyable price for {product}.",
        "lkr-unknown": "I can’t confirm an exact LKR price for {product} from this listing.",
    },
    "si": {
        "currency": "මේ කඩේ මිල ශ්‍රී ලංකා රුපියල් (LKR) වලින් දාලා තියෙන්නේ. {currency} මිලක් තහවුරු කරන්න බැහැ.",
        "exchange": "කඩේ විනිමය අනුපාතයක් හෝ USD ගාණක් තහවුරු කරන්න බැහැ.",
        "surcharge": "ජාත්‍යන්තර බැංකු හෝ කාඩ් ගාස්තුවක් මේ listing එකෙන් තහවුරු කරන්න බැහැ.",
        "freight_scope": "ඒ මිලට ඩිලිවරි ගාස්තුව ඇතුළත්ද කියලා සඳහන් වෙලා නැහැ.",
        "gift_note": "තෑගි සටහනට ගාණක් හෝ දෙකේ එකතුවක් තහවුරු කරන්න බැහැ.",
        "gift-published": "කඩේ දාලා තියෙන්නේ: {quote} භාණ්ඩයයි සටහනයි දෙකේ එකතුව තහවුරු කරන්න බැහැ.",
        "unit-unknown": "{product} දැන් ගන්න පුළුවන් මිලක් තහවුරු කරන්න බැහැ.",
        "lkr-unknown": "{product} එකේ නිශ්චිත රුපියල් මිලක් මේ listing එකෙන් තහවුරු කරන්න බැහැ.",
    },
    "si-Latn": {
        "currency": "Shop eke mila Sri Lankan rupees (LKR) walin dala thiyenne. {currency} price ekak confirm karanna ba.",
        "exchange": "Shop eke exchange rate ekak hari exact USD ganak hari confirm karanna ba.",
        "surcharge": "International bank/card fee eka listing eke sadahan wela na.",
        "freight_scope": "E price ekata delivery include da kiyala sadahan wela na.",
        "gift_note": "Gift note fee eka hari dekema total eka hari confirm karanna ba.",
        "gift-published": "Shop eke published note eka: {quote} Item ekai gift note ekai dekema total eka confirm karanna ba.",
        "unit-unknown": "{product} eke dan ganna puluwan price eka confirm karanna ba.",
        "lkr-unknown": "{product} eke exact LKR price eka listing eken confirm karanna ba.",
    },
    "ta": {
        "currency": "கடையின் விலைகள் இலங்கை ரூபாயில் (LKR) உள்ளன. {currency} விலையை உறுதிப்படுத்த முடியவில்லை.",
        "exchange": "கடையின் மாற்று விகிதத்தையோ சரியான USD தொகையையோ உறுதிப்படுத்த முடியவில்லை.",
        "surcharge": "வெளிநாட்டு வங்கி அல்லது அட்டைக் கட்டணத்தை கடைப் பட்டியலில் உறுதிப்படுத்த முடியவில்லை.",
        "freight_scope": "குறிப்பிட்ட விலையில் விநியோகக் கட்டணம் உள்ளதா என்று பட்டியலில் குறிப்பிடவில்லை.",
        "gift_note": "பரிசுக் குறிப்பின் கட்டணத்தையோ மொத்தத் தொகையையோ உறுதிப்படுத்த முடியவில்லை.",
        "gift-published": "கடை வெளியிட்ட குறிப்பு: {quote} பொருளையும் பரிசுக் குறிப்பையும் சேர்த்த மொத்தத்தை உறுதிப்படுத்த முடியவில்லை.",
        "unit-unknown": "{product} பொருளின் தற்போதைய வாங்கக்கூடிய விலையை உறுதிப்படுத்த முடியவில்லை.",
        "lkr-unknown": "{product} பொருளின் சரியான LKR விலையை உறுதிப்படுத்த முடியவில்லை.",
    },
}


_FOREIGN_PRICE = {
    "en": "I can’t confirm a listed {currency} price or quote a conversion.",
    "si": "{currency} මිලක් හෝ මුදල් පරිවර්තනයක් තහවුරු කරන්න බැහැ.",
    "si-Latn": "{currency} price ekak hari currency conversion ekak hari confirm karanna ba.",
    "ta": "பட்டியலில் {currency} விலையையோ நாணய மாற்றுத் தொகையையோ உறுதிப்படுத்த முடியவில்லை.",
}


_UNSPECIFIED_CURRENCY = {
    "en": "I can’t confirm a price in the requested currency or quote a conversion.",
    "si": "ඔබ ඉල්ලූ මුදල් ඒකකයෙන් මිලක් හෝ පරිවර්තනයක් තහවුරු කරන්න බැහැ.",
    "si-Latn": "Oya ahapu currency eke price ekak hari conversion ekak hari confirm karanna ba.",
    "ta": "நீங்கள் கேட்ட நாணயத்தில் விலையையோ மாற்றுத் தொகையையோ உறுதிப்படுத்த முடியவில்லை.",
}


def item_money_reply(request, business, product, locale):
    locale = locale if locale in _TEMPLATES else "en"
    templates = _TEMPLATES[locale]
    currency = catalogue_price_currency(business, product)
    faq = business.get("storefrontFaq")
    if request.kind == "foreign-unit":
        if not request.requested_currency:
            return _UNSPECIFIED_CURRENCY[locale]
        return _FOREIGN_PRICE[locale].format(currency=request.requested_currency)
    if request.kind == "unit":
        return _unit_price(request, product, locale, currency)
    if request.kind == "currency":
        if currency != "LKR":
            return conversation_text("unknown", locale)
        return templates["currency"].format(currency=request.requested_currency or "USD")
    if request.kind == "exchange":
        quote = _only_published_statement(faq, _FX_STATEMENT)
        return f"{quote} {templates['exchange']}" if quote else templates["exchange"]
    if request.kind == "freight_scope":
        quote = _only_published_statement(faq, _SHIPPING_STATEMENT)
        freight_label = {
            "en": "The seller’s posted delivery note says the fee is separate:",
            "si": "ඩිලිවරි ගාස්තුව වෙනම ගණන් කරන බව කඩේ සඳහන් කරන්නේ මෙහෙමයි:",
            "si-Latn": "Shop eka delivery gaasthuwa wenama kiyala dala thiyenne mehemai:",
            "ta": "விநியோகக் கட்டணம் தனி என்று கடை குறிப்பிட்டிருப்பது:",
        }
        return f"{freight_label[locale]} {quote}" if quote else templates["freight_scope"]
    if request.kind == "gift_note":
        quote = _only_published_statement(faq, _NOTE_STATEMENT) if currency == "LKR" else None
        statement = templates["gift-published"].format(quote=quote) if quote else templates["gift_note"]
        if product and _GIFT_WITH.search(request.wording):
            wording = _GIFT_WITH.sub(" ", request.wording).strip(" ,;:.!?")
            unit = _unit_price(ItemMoneyQuestion("unit", wording, locale), product, locale, currency)
            if unit:
                return f"{unit} {statement}"
        return statement
    return templates["surcharge"]
