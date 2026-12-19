"""An informational check against a narrow grammar of published shop voucher terms.

Vendly checkout has no voucher redemption path. This module neither estimates a
discounted total nor accesses any live order, cart, or application state.
"""
from dataclasses import dataclass
import re
import unicodedata


_AMOUNT = r"(?:0|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2}|[1-9][0-9]{0,8})(?:\.[0-9]{1,2})?"
_CODE = r"[A-Z][A-Z0-9]{1,23}"
_OFFER = re.compile(
    rf"(?:The )?(?P<code>{_CODE}) voucher (?:takes|gives) LKR (?P<discount>{_AMOUNT}) off "
    rf"(?:the )?eligible item subtotal (?:of LKR (?P<minimum>{_AMOUNT}) or (?:above|more)"
    rf"|(?:of )?at least LKR (?P<at_least>{_AMOUNT}))\.", re.I | re.ASCII,
)
_SHIPPING_TERM = re.compile(
    r"(?:Shipping|(?:Shipping|Delivery|Courier) (?:fees|charges)) (?:is|are) excluded "
    r"(?:when calculating the minimum|from the eligible subtotal)\.", re.I,
)
_TAX_TERM = re.compile(r"(?:Separate tax|Tax) is excluded "
                       r"(?:when calculating the minimum|from the eligible subtotal)\.", re.I)
_EXCLUSION_ITEM = r"(?:gift cards|repairs|gift wrap|workshop bills)"
_EXCLUSIONS = re.compile(
    rf"(?P<items>{_EXCLUSION_ITEM}(?:, {_EXCLUSION_ITEM})*(?:,? and {_EXCLUSION_ITEM})?) "
    r"(?:is|are) excluded from the eligible subtotal\.", re.I,
)
_ENDS = re.compile(
    r"Voucher ends at (?:noon|midnight|(?:[01][0-9]|2[0-3]):[0-5][0-9]) on the "
    r"(?:[1-9]|[12][0-9]|3[01])(?:st|nd|rd|th), local time\.", re.I,
)
_CONFIRMED = re.compile(r"An unused voucher cannot be promised on an order that is already confirmed\.", re.I)
_ONCE = re.compile(rf"One (?P<code>{_CODE}) credit per order"
                   r"(?:, even when the eligible subtotal is double the minimum)?\.", re.I | re.ASCII)

_MINIMUM = re.compile(
    r"\b(?:minimum(?: spend)?|eligible (?:items?|merchandise|subtotal)|spend threshold)\b"
    r"|අවම|අයිටම්\s+එකතුව|குறைந்தபட்ச|தகுதியான பொருட்களின்", re.I,
)
_VOUCHER = re.compile(r"\b(?:vouchers?|coupons?|(?:promo|discount) code)\b|වවුචර|වට්ටම් කේත|வவுச்சர்|கூப்பன்|தள்ளுபடிக் குறியீடு", re.I)
_QUESTION = re.compile(
    r"[?？]|\b(?:what|which|how (?:much|many)|does|do i need|is that enough|"
    r"can i|will it|puluwanda|oneda|kiyada|fulfill da)\b|පු[ළල]ුවන්ද|ඕනද|ලැබෙයිද|போதுமா|சேருமா|எவ்வளவு",
    re.I,
)
_ACTION_OR_OTHER_SHOP = re.compile(
    r"\b(?:another (?:seller|shop|store)|(?:different|other) (?:merchant|seller|shop|store)|"
    r"(?:place|cancel|start|submit) (?:an? |my |the )?order|(?:can you|could you|please)\s+"
    r"(?:apply|redeem|add|use|buy|order)|(?:buy|order|add) (?:a |an |one|two|this|that|\d+)|"
    r"i (?:want|would like) to (?:buy|order)|apply karanna|order karanna|"
    r"(?:ask|contact|message|tell|notify) (?:the |a )?(?:seller|shop|store)|seller (?:gen ahanna|ta kiyanna))\b"
    r"|වෙන\s+කඩේ|ඇණවුම් කරන්න|වවුචරය යොදන්න|කඩෙන් අහලා|විකුණුම්කරුගෙන් අහන්න"
    r"|வேறு\s+கடை|ஆர்டர் செய்ய|வவுச்சரைப் பயன்படுத்துங்கள்|கடையிடம் கேளுங்கள்",
    re.I,
)
_IMPERATIVE_REDEMPTION = re.compile(r"(?:^|[.!?;]\s*)(?:please\s+)?(?:apply|redeem|use|add)\b", re.I)
_SEPARATE_QUOTE = re.compile(
    r"\b(?:what(?:['’]s| is| are) (?:the )?(?:(?:courier|delivery|shipping) (?:fee|charge|cost)|"
    r"postage)|how much (?:is |are )?(?:the )?(?:shipping|delivery|postage)|how much to (?:deliver|ship))\b", re.I,
)
_CODE_MENTION = re.compile(r"\b[A-Za-z][A-Za-z-]*[0-9][A-Za-z0-9-]*\b")
_NAMED_CODE = re.compile(r"\b(?:(?P<before>[A-Z][A-Z0-9]{2,23})\s+(?i:voucher|coupon)|"
                         r"(?i:voucher|coupon|code)\s+(?P<after>[A-Z][A-Z0-9]{2,23}))\b")
_CURRENCY = r"(?:LKR\b|Rs\.?|රු\.?|ரூ\.?)"
_END_AMOUNT = (
    r"(?![0-9A-Za-z]|[.,]\d|\s*(?:\+|[-–—/−]\s*\d|(?:to|or|and)\s+\d|"
    r"(?:units?|pieces?|pcs|qty|USD|EUR|GBP)\b))"
)
_ELIGIBLE_AMOUNT = re.compile(
    rf"(?:\beligible (?:items? subtotal|subtotal|merchandise subtotal)\b"
    rf"|(?:eligible|සුදුසු)\s+අයිටම්\s+එකතුව|தகுதியான பொருட்களின் (?:மொத்தம்|கூட்டுத்தொகை))"
    rf"[ \t]*(?:(?:is|of|are)\s+|[:=]\s*)?(?:{_CURRENCY}\s*)?(?P<amount>{_AMOUNT}){_END_AMOUNT}", re.I,
)
_ITEMS_AMOUNT = re.compile(
    rf"\b(?P<label>items|item subtotal|merchandise subtotal)\b"
    rf"[ \t]*(?:(?:is|of|are)\s+|[:=]\s*)?(?:(?P<currency>{_CURRENCY})\s*)?"
    rf"(?P<amount>{_AMOUNT}){_END_AMOUNT}", re.I,
)
_OTHER_AMOUNT = re.compile(
    rf"\b(?:courier|shipping|delivery|tax|checkout total|grand total)"
    rf"(?: (?:charges?|fees?))?\s*(?::\s*)?(?:{_CURRENCY}\s*)?{_AMOUNT}{_END_AMOUNT}", re.I,
)
_AMOUNT_AMBIGUITY = re.compile(
    r"\b(?:not sure|maybe|between|or so|either|approximately|roughly|USD|EUR|GBP|"
    r"after (?:the )?(?:discount|voucher|tax|shipping|coupon)|including (?:tax|shipping|courier))\b|[$€£]", re.I,
)
_SINGLISH = re.compile(r"\b(?:eka|ekata|eke|unath|unama|wage|puluwanda|oneda|kiyada|da)\b", re.I)
_REPAIR_BILL = re.compile(r"\brepair(?:s| bill)?\b|අලුත්වැඩියා|பழுதுபார்ப்ப", re.I)
_MIXED_PAYMENT = re.compile(
    r"\b(?:in the same (?:order|payment|bill)|(?:with|and) (?:a |the )?(?:new |another )?(?:item|purchase|product))\b"
    r"|එකට ගෙව|අලුත් බඩුව|புதிய பொருளுடன்|சேர்த்துச் செலுத்த", re.I,
)


@dataclass(frozen=True)
class PublishedMinimum:
    code: str
    threshold_minor: int
    shipping_excluded: bool
    separate_tax_excluded: bool
    excluded_items: tuple
    other_terms: tuple


def _minor(amount):
    whole, _, cents = amount.replace(",", "").partition(".")
    return int(whole) * 100 + int(cents.ljust(2, "0") or "0")


def _money(amount):
    whole, cents = divmod(amount, 100)
    return f"LKR {whole:,}.{cents:02}" if cents else f"LKR {whole:,}"


def published_minimum(faq, currency):
    if not isinstance(faq, str) or len(faq) > 4000 or currency != "LKR":
        return None
    clauses = re.split(r"\n+|(?<=[.!?])\s+", faq.strip())
    base = _OFFER.fullmatch(clauses[0])
    if not base:
        return None
    threshold = _minor(base["minimum"] or base["at_least"])
    if not 0 < _minor(base["discount"]) <= threshold:
        return None
    code = base["code"]
    exclusions, other = [], []
    shipping = tax = False
    for clause in clauses[1:]:
        if _SHIPPING_TERM.fullmatch(clause):
            shipping = True
        elif _TAX_TERM.fullmatch(clause):
            tax = True
        elif excluded := _EXCLUSIONS.fullmatch(clause):
            exclusions.extend(re.findall(_EXCLUSION_ITEM, excluded["items"].casefold()))
        elif _ENDS.fullmatch(clause) or _CONFIRMED.fullmatch(clause):
            other.append(clause)
        elif (once := _ONCE.fullmatch(clause)) and once["code"].casefold() == code.casefold():
            other.append(clause)
        else:
            # A conflicting minimum, separate campaign, unparsed exception, or
            # arbitrary seller text must never be treated as a settled threshold.
            return None
    if sum(bool(_ENDS.fullmatch(clause)) for clause in other) > 1:
        return None
    return PublishedMinimum(code, threshold, shipping, tax, tuple(dict.fromkeys(exclusions)),
                            tuple(dict.fromkeys(other)))


def voucher_minimum_question(message):
    message = unicodedata.normalize("NFC", message)
    return bool(_QUESTION.search(message) and _MINIMUM.search(message)
                and not (_ACTION_OR_OTHER_SHOP.search(message) or _IMPERATIVE_REDEMPTION.search(message)
                         or _SEPARATE_QUOTE.search(message)))


def voucher_reply_locale(message, stored, preferred):
    if preferred in _TEXT:
        return preferred
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _SINGLISH.search(message):
        return "si-Latn"
    return stored if stored in _TEXT else "en"


def _eligibility_amount(message):
    # Do not infer a subtotal from a full total, amounts from several turns,
    # quantities, a buyer's invoice, or numbers with unknown currency.
    if _AMOUNT_AMBIGUITY.search(message):
        return None, False
    values = list(_ELIGIBLE_AMOUNT.finditer(message))
    generic = [match for match in _ITEMS_AMOUNT.finditer(message)
               if not any(value.start() <= match.start() < value.end() for value in values)]
    if len(values) == 1 and not generic:
        return _minor(values[0]["amount"]), True
    if len(generic) == 1 and not values:
        match = generic[0]
        # "Items 3600, courier 300" is a price breakdown. "Items 3600"
        # alone can be units and cannot speak to a money minimum.
        if (match["currency"] or match["label"].casefold() != "items" or
                (re.match(r" *[,.;?!]", message[match.end():]) and _OTHER_AMOUNT.search(message))):
            # An unlabeled eligibility fraction can only prove insufficiency.
            return _minor(match["amount"]), False
    return None, False


_EXCLUSION_TEXT = {
    "gift cards": {"en": "gift cards", "si": "තෑගි කාඩ්පත්", "si-Latn": "gift cards", "ta": "பரிசு அட்டைகள்"},
    "repairs": {"en": "repairs", "si": "අලුත්වැඩියා ගාස්තු", "si-Latn": "repair charges", "ta": "பழுதுபார்ப்புக் கட்டணங்கள்"},
    "gift wrap": {"en": "gift wrap", "si": "තෑගි ඇසුරුම්", "si-Latn": "gift wrapping", "ta": "பரிசுப் பொதியிடல்"},
    "workshop bills": {"en": "workshop bills", "si": "වැඩපොළේ බිල්", "si-Latn": "workshop bills", "ta": "பணிமனைக் கட்டணங்கள்"},
}
_TEXT = {
    "en": {
        "minimum": "{code}’s published minimum is an eligible item subtotal of {minimum} or above, not the checkout total.",
        "shipping": "Shipping and courier charges don’t count toward that minimum.",
        "tax": "Separate tax doesn’t count toward that minimum.",
        "excluded": "These don’t count: {items}.",
        "enough": "If {amount} is the eligible item subtotal, it meets the minimum.",
        "short": "The eligible item subtotal you gave ({amount}) is below the minimum.",
        "upper_bound": "Even if all the items count, {amount} is below the minimum.",
        "other": "Other published terms: {terms}",
        "informational": "This checks the stated minimum only; it doesn’t confirm or apply a voucher.",
    },
    "si": {
        "minimum": "{code} සඳහා පළ කර ඇති අවමය සුදුසු අයිටම් එකතුව {minimum} හෝ වැඩි වීමයි. Checkout එකේ මුළු ගාණ නෙවෙයි.",
        "shipping": "කුරියර් හෝ ඩිලිවරි ගාස්තු ඒ අවමයට එකතු වෙන්නේ නැහැ.",
        "tax": "වෙනම දාන බදු ඒ අවමයට එකතු වෙන්නේ නැහැ.",
        "excluded": "මේවා ඒ එකතුවට ඇතුළත් නැ: {items}.",
        "enough": "{amount} කියන්නේ සුදුසු අයිටම් එකතුව නම්, ඒක අවමයට ප්‍රමාණවත්.",
        "short": "ඔබ දුන් සුදුසු අයිටම් එකතුව ({amount}) අවමයට වඩා අඩුයි.",
        "upper_bound": "අයිටම් ඔක්කොම සුදුසු වුණත් {amount} අවමයට වඩා අඩුයි.",
        "other": "කඩේ පළ කර ඇති අනෙක් කොන්දේසි: {terms}",
        "informational": "මේක අවම මුදල ගැන විතරයි. Voucher එක තහවුරු කරලා හෝ යොදලා නැහැ.",
    },
    "si-Latn": {
        "minimum": "{code} eke seller dala thiyena minimum eka eligible items subtotal {minimum} hari ita wadi nam; checkout total eka neme.",
        "shipping": "Courier/shipping charges minimum ekata count wenne na.",
        "tax": "Wenama add karana tax eka minimum ekata count wenne na.",
        "excluded": "Subtotal ekata count wenne na: {items}.",
        "enough": "{amount} eligible items subtotal eka nam, minimum ekata athi.",
        "short": "Oya dunnu eligible items subtotal eka ({amount}) minimum ekata adui.",
        "upper_bound": "Items okkoma count unath, {amount} minimum ekata adui.",
        "other": "Seller dala thiyena anith conditions: {terms}",
        "informational": "Me minimum eka gana witharai. Voucher eka confirm karala hari apply karala hari na.",
    },
    "ta": {
        "minimum": "{code}க்கு கடை வெளியிட்ட குறைந்தபட்சம், தகுதியான பொருட்களின் கூட்டுத்தொகை {minimum} அல்லது அதற்கு மேல். ஆர்டரின் முழுத் தொகை அல்ல.",
        "shipping": "டெலிவரி அல்லது கூரியர் கட்டணம் அந்தக் குறைந்தபட்சத் தொகையில் சேராது.",
        "tax": "தனியாகச் சேர்க்கப்படும் வரி அந்தக் குறைந்தபட்சத் தொகையில் சேராது.",
        "excluded": "இவை அந்தத் தொகையில் சேராது: {items}.",
        "enough": "தகுதியான பொருட்களின் கூட்டுத்தொகை {amount} என்றால், அது குறைந்தபட்சத்தை எட்டுகிறது.",
        "short": "நீங்கள் சொன்ன தகுதியான பொருட்களின் கூட்டுத்தொகை ({amount}) குறைந்தபட்சத்தை விடக் குறைவு.",
        "upper_bound": "எல்லாப் பொருட்களும் தகுதி பெற்றாலும், {amount} குறைந்தபட்சத்தை எட்டவில்லை.",
        "other": "கடை வெளியிட்ட மற்ற நிபந்தனைகள்: {terms}",
        "informational": "இது குறைந்தபட்சத் தொகைக்கான கணக்கு மட்டுமே. வவுச்சர் உறுதி செய்யப்படவோ பயன்படுத்தப்படவோ இல்லை.",
    },
}


def voucher_minimum_reply(terms, message, locale):
    message = unicodedata.normalize("NFC", message)
    expected = terms.code.casefold()
    codes = {match.group().casefold() for match in _CODE_MENTION.finditer(message)}
    codes.update((match["before"] or match["after"]).casefold() for match in _NAMED_CODE.finditer(message))
    codes = {code for code in codes if code not in {"minimum", "lkr", "rs", "the"}
             and not re.fullmatch(r"(?:lkr|rs)[0-9]+", code)}
    if codes - {expected}:
        return None
    # "Repair bill and a new item" is only a voucher question if this store
    # actually publishes an exact exclusions rule, not a generic repair query.
    if not (_VOUCHER.search(message) or expected in codes or
            re.search(rf"\b{re.escape(expected)}\b", message.casefold()) or
            ("repairs" in terms.excluded_items and _REPAIR_BILL.search(message) and _MIXED_PAYMENT.search(message))):
        return None
    text = _TEXT[locale]
    parts = [text["minimum"].format(code=terms.code, minimum=_money(terms.threshold_minor))]
    amount, qualified = _eligibility_amount(message)
    if amount is not None:
        if qualified and amount >= terms.threshold_minor:
            parts.append(text["enough"].format(amount=_money(amount)))
        elif amount < terms.threshold_minor:
            parts.append(text["short" if qualified else "upper_bound"].format(amount=_money(amount)))
    if terms.shipping_excluded:
        parts.append(text["shipping"])
    if terms.separate_tax_excluded:
        parts.append(text["tax"])
    if terms.excluded_items:
        parts.append(text["excluded"].format(items=", ".join(_EXCLUSION_TEXT[key][locale]
                                                              for key in terms.excluded_items)))
    if terms.other_terms:
        parts.append(text["other"].format(terms=" ".join(terms.other_terms)))
    parts.append(text["informational"])
    return " ".join(parts)
