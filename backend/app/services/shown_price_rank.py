"""Price rank only among a shopper's already-shown public product cards."""

import re
import unicodedata

from app.services.shopping_item_money import catalogue_price_currency


_SCOPE = re.compile(
    r"\b(?:among (?:these|those|the (?:shown|listed) (?:options|items|models))|"
    r"(?:of|from) (?:these|those|the options you showed|the (?:shown|displayed))|"
    r"you (?:just )?(?:showed|listed)|"
    r"the (?:cards|items|models) above|last shortlist|"
    r"me (?:deken|tunen|thunen)|pennapu|den pennapu|oya pennapu|uda pennapu|me list eke)\b"
    r"|(?:උඩින් |දැන් |ඔයා )?පෙන්නපු|බලපු .{1,45} ටිකෙන්|මේ (?:දෙකෙන්|තුනෙන්|ලැයිස්තුවෙන්)|මේවාගෙන්"
    r"|இவற்றில்|இந்தப் பட்டியலில்|நீங்கள் (?:காட்டிய|இப்போதுதான் காட்டிய)|காட்டியவற்றில்",
    re.I,
)
_LOW = re.compile(
    r"\b(?:cheapest|lowest (?:listed |starting |item )?price|(?:aduma|adu) (?:mila|gaana|gana|price)|"
    r"(?:mila|gaana|gana|price) aduma)\b|අඩුම (?:මිල|ගාණ|ගණන)|குறைந்த (?:பட்டியல் )?விலை|மலிவான",
    re.I,
)
_HIGH = re.compile(
    r"\b(?:most expensive|highest (?:listed |starting |item )?price|(?:wadima|vedima) (?:mila|gaana|gana|price)|"
    r"(?:mila|gaana|gana|price) (?:wadima|vedima))\b"
    r"|වැඩිම (?:මිල|ගාණ|ගණන)|அதிக (?:பட்டியல் )?விலை|விலை அதிகமான",
    re.I,
)
_ITEM_ONLY = re.compile(
    r"\b(?:before (?:delivery|shipping)|excluding (?:delivery|shipping)(?: charges?)?|"
    r"without (?:delivery|shipping)(?: charges?)?|not including (?:delivery|shipping)|"
    r"(?:delivery|shipping) (?:separate|eka nathuwa|nathuwa))\b"
    r"|(?:delivery|shipping|ඩිලිවරි)(?: ගාස්තුව)? නැතුව|வி[நன]ியோகக் கட்டணம் (?:சேர்க்காமல்|தவிர்த்து)",
    re.I,
)
_OTHER_SCOPE = re.compile(
    r"\b(?:delivery|shipping|courier|parcel|cart|checkout|receipt|payment|total|deposit|discount|"
    r"voucher|coupon|offer|sort|rank all|rental|rented|wholesale|bank|usd|cad|aud|eur|gbp|inr|"
    r"convert|dollars?|exchange rate|variant|colour|color|size|exclude|except|instead of|"
    r"all (?:store|shop) (?:items|products)|budget|"
    r"(?:under|below|less than|at most|up to|within|no more than)(?: (?:lkr|rs\.?|rupees?))? \d|"
    r"(?:add|place|confirm|cancel) (?:an? |my |the )?(?:order|item)|"
    r"(?:buy|order) (?:it|that|the cheapest|the most expensive))\b"
    r"|ඇණවුම් කරන්න|බැංකු|වට්ටම්|ඩිලිවරි|கூடையில்|ஆர்டர் செய்|தள்ளுபடி|விநியோகம்"
    r"|පාට\s+(?:එකෙන්|එකේ|විතරක්|පමණක්|option|වලින්)|நிறம்\s+(?:மட்டும்|உள்ள|கொண்ட)",
    re.I,
)
_OTHER_LIST_OR_BASIS = re.compile(
    r"\b(?:earlier|previous(?:ly)?|prior|before|older|old (?:list|cards|shortlist)|last week|yesterday|"
    r"(?:the |in the )?(?:first|second|third|fourth|\d+(?:st|nd|rd|th)) (?:list|shortlist|batch|group|one)|"
    r"(?:two|three|several|different) (?:lists|shortlists)|not|skip|leave out|other than|all[ -]in|"
    r"(?:(?:in|from|within) )?each (?:category|group|type)|per (?:category|group|type)|"
    r"doorstep|landed|postage|delivered|shipped|(?:home|address) delivery|at (?:my|our) home|"
    r"(?:euros?|pounds?|yen|yuan|dirhams?|singapore dollars?|indian rupees?|rupees? from india)|"
    r"jpy|sgd|aed|hkd|cny|nzd|chf|krw|exchange|poster price|compare with (?:your|my|the other) (?:list|shop|seller)|"
    r"kalin|issella|isella|mulin|nemei|neme|neweyi|nathuwa|category eken eka)\b"
    r"|කලින්|මුලින්|පෙර ලැයිස්තුව|කාණ්ඩ (?:එකකට|වෙන වෙනම)|නෙමෙයි|නෙවෙයි|නොව|(?:හැර|ඇර)(?=[\s?.!,]|$)"
    r"|முன்பு|முந்தைய|பழைய பட்டியல்|முதல் பட்டியல்|ஒவ்வொரு (?:வகை|பிரிவு)|வேண்டாம்|தவிர|(?:இந்தப் பிரிவு )?அல்ல(?:[.!? ]|$)",
    re.I,
)
_PAIRED_RANK = re.compile(
    r"\b(?:highest|lowest)\s+(?:and|or|/)\s+(?:highest|lowest)\s+price\b"
    r"|(?:අඩුම (?:සහ|හා) වැඩිම|වැඩිම (?:සහ|හා) අඩුම) මිල"
    r"|(?:அதிக மற்றும் குறைந்த|குறைந்த மற்றும் அதிக) விலை",
    re.I,
)
_NEGATIVE_RANK = re.compile(
    r"\b(?:not|don't want|do not want)\s+(?:the\s+)?(?:cheapest|most expensive|lowest|highest)\b"
    r"|අඩුම මිල එපා|අඩුම එක නෙමෙයි|மலிவானது வேண்டாம்",
    re.I,
)
_SINGLISH = re.compile(r"\b(?:pennapu|pennuwe|penwipu|wadima|vedima|aduma|gaana|gana|nathuwa|mila)\b", re.I)
_LEGACY_BASIC = re.compile(
    r"which of (?:these|those) (?:is|was) (?:the )?cheapest(?: one)?",
)
_EN_CONTEXT = (
    r"(?:among|of|from|in) (?:these(?: (?:two|three|four))?"
    r"(?: (?:shown |displayed )?(?:cards|items|products|models|choices|options))?"
    r"|those (?:just shown|above)"
    r"|the (?:shown|displayed|current|listed) (?:cards|items|products|models|choices|options)"
    r"|the (?:cards|items|products|models|choices|options) (?:(?:you (?:just )?(?:showed|listed)(?: me)?)|above)"
    r"|(?:this|the (?:current|latest|last)) (?:list|shortlist))"
)
_EN_WH = r"(?:which|what)(?: (?:one|item|product|model|option))?"
_EN_PRICE = r"(?:is|has|costs) (?:the )?(?:cheapest(?: one)?|most expensive(?: one)?|(?:lowest|highest) (?:listed |starting |item )?price)"
_CURRENT_EN = re.compile(
    r"(?:(?:can|could|would) you (?:please )?(?:tell me |say )|please tell me )?"
    rf"(?:(?:{_EN_CONTEXT} {_EN_WH} {_EN_PRICE})|(?:{_EN_WH} {_EN_CONTEXT} {_EN_PRICE})"
    rf"|(?:{_EN_WH} {_EN_PRICE} {_EN_CONTEXT}))"
)
_CURRENT_SI = re.compile(
    r"(?:(?:උඩින්|දැන්|ඔයා|ඔබ) ){1,3}පෙන්නපු "
    r"(?:මේ )?(?:දෙකෙන්|තුනෙන්|හතරෙන්|ටිකෙන්|තේරීම්වලින්|විකල්පවලින්) "
    r"(?:අඩුම|වැඩිම) (?:ආරම්භක )?(?:මිල|ගාණ|ගණන) "
    r"(?:(?:තියෙන|තියෙන්නේ|තියෙන්නෙ) )?(?:(?:එක|model එක|option එක) )?"
    r"(?:මොකක්ද|මොන එකටද|මොන එකද|කීයද|කොච්චරද)"
)
_CURRENT_SINGLISH = re.compile(
    r"(?:(?:(?:uda|dan|den|deng|oya) ){1,3}pennapu (?:deken|tunen|thunen|hatharen|tika|options walin)"
    r"|me list eke) "
    r"(?:aduma|wadima|vedima) (?:starting )?(?:price|gaana|gana|mila)(?: eka)? "
    r"(?:mokakda|kiyada|kochchara da|kochcharada|which one|monawada)(?: kiyanna)?"
)
_COUNT_BY_WORD = {
    "දෙකෙන්": 2, "තුනෙන්": 3, "හතරෙන්": 4,
    "deken": 2, "tunen": 3, "thunen": 3, "hatharen": 4,
}
_CURRENT_TA = re.compile(
    r"(?:நீங்கள் )?(?:இப்போது |இப்போதுதான் )?காட்டிய "
    r"(?:இவற்றில்|இந்தத் தேர்வுகளில்|தேர்வுகளில்) (?:அதிக|குறைந்த) "
    r"(?:ஆரம்ப |பட்டியல் )?விலை (?:எது|என்ன|எவ்வளவு)"
)
_COPY = {
    "en": (
        "Of the options shown, the lowest starting price is {amount}: {names}. Delivery is separate.",
        "Of the options shown, the highest starting price is {amount}: {names}. Delivery is separate.",
        "Some options shown are no longer available. Ask me to show the current options again.",
        "I can’t compare all those options: some starting prices aren’t listed.",
        "I don’t have enough of those options here to compare. Ask me to show the current options.",
    ),
    "si": (
        "පෙන්නපු තේරීම්වලින් අඩුම ආරම්භක මිල {amount}: {names}. ඩිලිවරි ගාස්තුව වෙනමයි.",
        "පෙන්නපු තේරීම්වලින් වැඩිම ආරම්භක මිල {amount}: {names}. ඩිලිවරි ගාස්තුව වෙනමයි.",
        "පෙන්නපු තේරීම්වලින් සමහරක් දැන් ගන්න බැහැ. දැනට තියෙන තේරීම් ආයෙ පෙන්නන්න කියන්න.",
        "සමහර තේරීම්වල ආරම්භක මිල සඳහන් නැහැ. ඒ නිසා ඔක්කොම හරියට සසඳන්න බැහැ.",
        "සසඳන්න තරම් තේරීම් මෙතන නැහැ. දැනට තියෙන තේරීම් ආයෙ පෙන්නන්න කියන්න.",
    ),
    "si-Latn": (
        "Pennapu options walin aduma starting price eka {amount}: {names}. Delivery eka wenama.",
        "Pennapu options walin wadima starting price eka {amount}: {names}. Delivery eka wenama.",
        "Pennapu options samaharak dan ganna ba. Dan thiyena options tika ayeth pennanna kiyanna.",
        "Samahara options wala starting price dala naha. Okkoma compare karanna ba.",
        "Compare karanna tharam options methana naha. Dan thiyena options tika pennanna kiyanna.",
    ),
    "ta": (
        "காட்டியவற்றில் குறைந்த ஆரம்ப விலை {amount}: {names}. விநியோகக் கட்டணம் தனி.",
        "காட்டியவற்றில் அதிக ஆரம்ப விலை {amount}: {names}. விநியோகக் கட்டணம் தனி.",
        "முன்பு காட்டிய சில பொருட்கள் இப்போது கிடைக்கவில்லை. தற்போதுள்ளவற்றை மீண்டும் காட்டச் சொல்லுங்கள்.",
        "சில பொருட்களின் ஆரம்ப விலை குறிப்பிடப்படவில்லை. அதனால் அனைத்தையும் ஒப்பிட முடியாது.",
        "ஒப்பிடப் போதுமான தேர்வுகள் இங்கே இல்லை. தற்போதுள்ள தேர்வுகளைக் காட்டச் சொல்லுங்கள்.",
    ),
}


def shown_price_direction(message):
    clean = unicodedata.normalize("NFC", message).replace("’", "'").casefold()
    if not _SCOPE.search(clean) or _NEGATIVE_RANK.search(clean):
        return None
    question = _ITEM_ONLY.sub(" ", clean)
    # Established bare cheapest replies include product cards; a richer
    # text-only follow-up must not hide them from existing shopping flows.
    if question == clean and _LEGACY_BASIC.fullmatch(question.strip(" .?!")):
        return None
    if (_OTHER_SCOPE.search(question) or _OTHER_LIST_OR_BASIS.search(question) or _PAIRED_RANK.search(question)
            or any(unicodedata.category(character) == "Sc" for character in question)):
        return None
    low, high = bool(_LOW.search(question)), bool(_HIGH.search(question))
    return ("min" if low else "max") if low != high else None


def shown_price_locale(message, fallback):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    return "si-Latn" if _SINGLISH.search(message) else fallback if fallback in _COPY else "en"


def named_price_categories(message, products):
    # Mark explicit public category names and leave generic browsing history
    # alone. A shorter category must not bind inside a longer explicit name.
    remaining = unicodedata.normalize("NFC", message).casefold()
    categories = {name for product in products
                  if isinstance(name := product.get("categoryName"), str) and name.strip()}
    named = set()
    for category in sorted(categories, key=lambda value: (-len(value), value.casefold(), value)):
        label = unicodedata.normalize("NFC", category).casefold().strip()
        pattern = rf"(?<!\w){re.escape(label)}(?!\w)"
        remaining, count = re.subn(pattern, " ", remaining)
        if count:
            named.add(category)
    return named


def _rank_frame_text(message, categories):
    text = _ITEM_ONLY.sub(" ", unicodedata.normalize("NFC", message).casefold())
    for category in sorted(categories, key=lambda value: (-len(value), value.casefold(), value)):
        label = unicodedata.normalize("NFC", category).casefold().strip()
        text = re.sub(rf"(?<!\w){re.escape(label)}(?!\w)", " ", text)
    return text


def rank_member_count(message, categories):
    wording = _rank_frame_text(message, categories)
    if english := re.search(r"\bthese\s+(two|three|four)\b", wording):
        return {"two": 2, "three": 3, "four": 4}[english[1]]
    words = re.split(r"[\s?.!,;:？]+", wording)
    return next((_COUNT_BY_WORD[word] for word in words if word in _COUNT_BY_WORD), None)


def has_current_rank_only(message, categories):
    """Require one positive current-list rank with no unbound refinements."""
    text = _rank_frame_text(message, categories)
    # Category labels and an optional item-only qualifier are allowed,
    # but separate questions/ranks cannot silently collapse to one answer.
    if re.search(r"[?？.!]\s*\S", text.strip(" .!?？")):
        return False
    if len(_LOW.findall(text)) + len(_HIGH.findall(text)) != 1:
        return False
    if any(unicodedata.category(character) == "Sc" for character in text):
        return False
    compact = re.sub(r"[\s?.!,;:？]+", " ", text).strip()
    has_si = bool(re.search(r"[\u0d80-\u0dff]", compact))
    has_ta = bool(re.search(r"[\u0b80-\u0bff]", compact))
    if has_si and has_ta:
        return False
    if has_si:
        return _CURRENT_SI.fullmatch(compact) is not None
    if has_ta:
        return _CURRENT_TA.fullmatch(compact) is not None
    if _SINGLISH.search(compact):
        return _CURRENT_SINGLISH.fullmatch(compact) is not None
    if len(categories) > 1:
        # Two explicitly named seller categories may form one union, not
        # a pair of independently scoped rankings.
        compact = re.sub(r"\band (?=(?:which|what|is|has|costs)\b)", "", compact, count=1)
    return _CURRENT_EN.fullmatch(compact) is not None


def shown_price_reply(direction, shown_ids, products, business, locale, categories=(), *, expected_count=None):
    copy = _COPY[locale]
    if (not isinstance(shown_ids, list) or not 2 <= len(shown_ids) <= 12
            or not all(isinstance(key, str) and key for key in shown_ids)
            or len(set(shown_ids)) != len(shown_ids)):
        return copy[4], False
    by_id = {item["id"]: item for item in products}
    if any(key not in by_id for key in shown_ids):
        return copy[2], False
    shown = [by_id[key] for key in shown_ids if not categories or by_id[key].get("categoryName") in categories]
    if len(shown) < 2 or (expected_count is not None and len(shown) != expected_count):
        return copy[4], False
    currency = catalogue_price_currency(business)
    if not currency:
        return copy[3], False
    currency_basis = {"currency": currency}

    prices = []
    for item in shown:
        stock = item.get("availableStock")
        if type(stock) is not int or stock <= 0:
            return copy[2], False
        variants = item.get("variants") or []
        if not isinstance(variants, list) or not all(
                isinstance(row, dict) and type(row.get("availableStock")) is int and row["availableStock"] >= 0
                for row in variants):
            return copy[3], False
        options = [row for row in variants if row["availableStock"] > 0]
        if not options and (item.get("hasSizes") or variants):
            return copy[2], False
        rows = options or [item]
        if (catalogue_price_currency(currency_basis, item) != currency
                or any(catalogue_price_currency(currency_basis, row) != currency for row in options)):
            return copy[3], False
        listed = [row.get("sellingPriceMinor") for row in rows]
        if not all(type(price) is int and price > 0 for price in listed):
            return copy[3], False
        name = item.get("name")
        if not isinstance(name, str) or not (name := " ".join(name.split())):
            return copy[3], False
        prices.append((min(listed), name))
    winner = (min if direction == "min" else max)(price for price, _ in prices)
    major, minor = divmod(winner, 100)
    names = " / ".join(name for price, name in prices if price == winner)
    amount = f"{currency} {major:,}.{minor:02d}"
    return copy[1 if direction == "max" else 0].format(amount=amount, names=names), True
