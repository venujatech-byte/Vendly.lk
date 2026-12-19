"""A single explicit local price ceiling, without speculative shopping filters."""
from dataclasses import dataclass
import re
import unicodedata

from app.services.shopping_item_money import catalogue_price_currency, listing_row_currency_matches


_NUMBER = re.compile(
    r"(?<![0-9.,+\-])(?:[0-9]{1,7}(?:\.[0-9]{1,5})?k|"
    r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,8})(?:\.[0-9]{1,2})?)(?![0-9]|[.,][0-9])"
)
_CURRENCY = r"(?:lkr|rs\.?|rupees?|රුපියල්|රු\.?|ரூபாய்|ரூ\.?)"
_CURRENCY_BEFORE = re.compile(rf"(?<!\w){_CURRENCY}\s*$", re.I)
_CURRENCY_AFTER = re.compile(rf"^\s*{_CURRENCY}(?![a-z])", re.I)
_BEFORE = (
    (True, re.compile(
        r"(?<!\w)(?:at or (?:under|below)|(?:no|not) more than|at most|up to|within|"
        r"(?:maximum|max|(?:price )?(?:cap|limit)|budget)(?:\s+(?:is|of))?|උපරිම(?:ය)?|அதிகபட்சம்|விலை வரம்பு)"
        r"\s*[:=]?\s*$", re.I,
    )),
    (False, re.compile(r"(?<!\w)(?:(?:strictly )?(?:under|below|less than)|cheaper than|අඩුවෙන්)\s*$", re.I)),
)
_SI_SUFFIX = r"(?:ට|කට|ක්)?\s*"
_TA_SUFFIX = r"(?:க்குக்|க்கும்|க்கு|ஐத்|ஐ)?\s*"
_AFTER = (
    (True, re.compile(
        rf"^\s*(?:or (?:less|lower)|max(?:imum)?|(?:ta\s*)?(?:wenakan|venakan)|"
        rf"{_SI_SUFFIX}(?:දක්වා|හෝ\s+(?:ඊට\s+)?අඩු(?:වෙන්)?)|"
        rf"{_TA_SUFFIX}(?:வரை(?:யில்|யுள்ள)?|க்குள்|வரம்புக்குள்|அல்லது\s+(?:அதற்குக்\s+)?குறைவாக|"
        r"தாண்டாத|மேல்\s+வேண்டாம்)|inclusive)"
        r"(?=$|[\s,;:.?!])", re.I,
    )),
    (False, re.compile(
        rf"^\s*(?:(?:ta|kata)?\s*(?:wada\s+)?adu(?:wen|wa|i)?|"
        rf"{_SI_SUFFIX}(?:වඩා\s+)?අඩු(?:වෙන්|ට|යි)?|"
        rf"{_TA_SUFFIX}(?:கீழ(?:்|ே|ாக)|(?:விட(?:க்)?\s*)?குறை(?:வு|வா|வாக(?:த்தான்|க்)?|ந்த|வான(?:து)?)))"
        r"(?=$|[\s,;:.?!])", re.I,
    )),
)
_PRICE_CONTEXT = re.compile(
    r"\b(?:price(?:s)?|costs?|budget|cap|limit|before shipping|shipping separate|before the courier charge)\b"
    r"|මිල|ගාණ|ගණන|වියදම|விலை|செலவு|விநியோகக் கட்டணம்", re.I,
)
_EQUALITY = (
    (False, r"(?:not (?:ones|items|options) that cost exactly that|not exactly that|excluding the exact limit|exact limit வேண்டாம்)"),
    (True, r"(?:including (?:the exact limit|the exact price|exactly that|the limit)|equal price is fine|அந்த விலையும் சேர்த்து)"),
)
_RECOGNIZED_SCOPE = re.compile(
    r"\b(?:only\s+)?among\s+(?:these|the options you just showed(?: me)?)\b|"
    r"\b(?:between these|of these(?: only)?|your last recommendations|(?:from )?(?:that|the last|the shown) shortlist(?: only)?|"
    r"same cards|already shown shortlist|options you just showed(?: me)?)\b"
    r"|මේ (?:දෙකෙන්|පෙන්නපු (?:දේවල්|තේරීම්) වලින්)|"
    r"நீங்கள் இப்போதுதான் காட்டிய|இந்தத் தேர்வுகளில்|கடைசியாகப் பரிந்துரைத்தவற்றில்|இவற்றில் மட்டும்", re.I,
)
_CATEGORY_ALIASES = {
    "powerbanks": (r"(?:power[- ]?banks?|පවර්\s*(?:බෑන්ක්(?:ස්)?|බැංකු)|"
                   r"பவர்\s+பேங்க(?:்|ுக்கு|ுக்கான|ும்|ிற்கு|ின்|ைக்|ுகளை(?:ப்|க்|த்)?|ுகள்|ுகளின்|ுகளில்|ுகளிலேயே|ுகளிலிருந்து))"),
    "smartwatches": r"(?:smart[- ]?watch(?:es)?|ස්මාර්ට්\s+ඔරලෝසු|ஸ்மார்ட்\s+வாட்ச்(?:கள்)?)",
}
# Only ancillary wording we can honour and discard without changing the ask.
_AUX = re.compile(
    r"(?<!\w)(?:before (?:shipping|delivery|the courier charge)|(?:shipping|delivery|courier charge) separate|"
    r"excluding (?:delivery|shipping)(?: charges?)?|not including (?:shipping|delivery)|"
    r"including cents|without rounding(?: the ceiling)?|without rounding up|rather than chopping the decimals|"
    r"new search வேண்டாம்|dont make a new search|don'?t make a new search|"
    r"i(?:'m| am) comparing the listed prices|available variant மட்டும்|"
    r"actual in[- ]stock variant price மட்டும் பார்க்கவும்|"
    r"sold[- ]out cheap options don'?t count)(?=$|[\s,;:.?!])"
    r"|වෙනම ඩිලිවරි(?: ගාස්තුව)?|විනியோகக் கட்டணம் சேர்க்காமல்|கூரியர் செலவு தனி",
    re.I,
)
_STOP = frozenset("""
    a an and any anything are at available can choices come cost costs could
    current device do does fit fits for from get have hit i in is it keep list looking
    match matches me my of offer on one only option options or please price prices pricecheck
    product products qualifying qualify see show shop shortlist some store tell that the
    their there these those to up version want what which whose you your as using
    actual buyable variant variants stock listed filter
    eka ekak ekata ganata budget da da kiyanna denna pennanna thiyenawada tiyenawada
    monawada puluwanda me meka thiyena thiyena wage balanna balamu
    මට මේ එක ඒක වලින් වල තියෙන තියෙනවද පෙන්වන්න පෙන්නන්න දෙන්න ගාණ මිල අයිතම බලන්න මොනවද විතරක් පමණක්
    என்ன எது எவை என்னென்ன இருக்கா இருக்கிறது உள்ளவை உள்ளவற்றை உள்ள காண்பிக்க காட்டுங்க காட்டுங்கள்
    மட்டும் பார்க்க வேண்டும் சொல்லுங்கள் எது கிடைக்குமா கிடைக்கிறது இருக்குமா பொருந்தும்
    அந்த எனக்கு என் பார்க்கலாம் காட்டவும் பட்டியலிடுங்கள் விலை செலவிட முடியும் போடுங்க
    இருப்பது இருக்க இருப்பில் இப்போது வகை வகைகள் எந்தப் தேர்வுகள் எனக்குப் பொருந்தும் என்னுடைய
    கண்டிப்பாக விரும்புகிறேன் மட்டுமே அதற்குள் ஏதேனும் தர வருகிறது
    filter budget max itself okay
""".split())
_SINGLISH = re.compile(r"(?<!\w)(?:aduwen|aduwa|wada|wenakan|venakan|thiyenawada|tiyenawada|pennanna|monawada)(?!\w)", re.I)
_DASHES = str.maketrans("‐‑‒–—−’", "------'")
# Separate whole-turn forms; never strip other buyer constraints to fit.
_MARKED_SINGLISH_BUDGET = re.compile(
    r"(?P<category>[^.,:;!?]{1,100}?)\s+ekak\s+balanne\.\s+"
    r"(?:lkr|rs\.?)\s*(?P<amount>[0-9][0-9.,]{0,15}?)\s*"
    r"(?P<relation>wadi\s+wenna\s+ba|ta\s+(?:wada\s+)?aduwen)"
    r"(?:\s*,\s*|\s+)stock\s+thiyena\s+options\s+monawada[?.]?"
)


@dataclass(frozen=True)
class LocalBudget:
    amount_minor: int
    inclusive: bool
    category: str | None
    shown_only: bool

    @property
    def ceiling_minor(self):
        return self.amount_minor - int(not self.inclusive)


def _normalized(text):
    return unicodedata.normalize("NFKC", text).translate(_DASHES).casefold()


def _amount_minor(amount):
    major, _, fraction = amount.removesuffix("k").replace(",", "").partition(".")
    digits = 5 if amount.endswith("k") else 2
    return int(major) * 10**digits + int(fraction.ljust(digits, "0"))


def _bound(part, grammar):
    for inclusive, pattern in grammar:
        if match := pattern.search(part):
            return inclusive, part[:match.start()] + " " + part[match.end():]
    return None, part


def _category_pattern(category):
    # Exact seller label, formatting aliases, and two explicit local category
    # names; never resolve a category by a substring or a single vague word.
    words = _normalized(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", category)).replace("-", " ").split()
    if not words:
        return None
    joined = "".join(words)
    bare = joined.removesuffix("s")
    suffix = "" if words[-1].endswith("s") else "s?"
    split = r"[-\s]*".join(re.escape(word) for word in words[:-1])
    last = words[-1]
    if len(last) > 3 and last.endswith("s"):
        last = re.escape(last[:-1]) + "s?"
    else:
        last = re.escape(last) + suffix
    seller_label = (split + r"[-\s]*" if split else "") + last
    alias = _CATEGORY_ALIASES.get(joined) or _CATEGORY_ALIASES.get(bare + "s")
    return re.compile(rf"(?<!\w)(?:{seller_label}" + (f"|{alias}" if alias else "") + r")(?=$|[\s,;:.?!-])")


@dataclass(frozen=True)
class MarkedSinglishBudget:
    buyer_category: str
    amount_minor: int
    inclusive: bool

    def bind(self, categories):
        matches = [name for name in categories
                   if (pattern := _category_pattern(name)) and pattern.fullmatch(self.buyer_category)]
        if len(matches) == 1:
            return LocalBudget(self.amount_minor, self.inclusive, matches[0], False)
        return None


def marked_singlish_budget_question(message):
    match = _MARKED_SINGLISH_BUDGET.fullmatch(_normalized(message).strip())
    if not match or not _NUMBER.fullmatch(match["amount"]):
        return None
    amount = _amount_minor(match["amount"])
    if amount <= 0:
        return None
    return MarkedSinglishBudget(match["category"].strip(), amount, match["relation"].startswith("wadi"))


def marked_budget_prices_are_lkr(business, candidates):
    """Compare only prices known to be in the buyer's requested LKR basis."""
    if catalogue_price_currency(business) != "LKR":
        return False
    for product in candidates:
        rows = product.get("variants") or [product]
        if not isinstance(rows, list) or any(
            not isinstance(row, dict) or type(row.get("availableStock")) is not int or row["availableStock"] < 0
            for row in rows
        ):
            return False
        buyable = [row for row in rows if row["availableStock"] > 0]
        if buyable and not listing_row_currency_matches(product, "LKR"):
            return False
        if any(not listing_row_currency_matches(row, "LKR") or type(row.get("sellingPriceMinor")) is not int
               or row["sellingPriceMinor"] <= 0 for row in buyable):
            return False
    return True


def local_budget_question(message, categories):
    clean = _normalized(message)
    numbers = list(_NUMBER.finditer(clean))
    if len(numbers) != 1:
        return None
    amount = numbers[0]
    left, right = clean[:amount.start()], clean[amount.end():]
    prefix, suffix = _CURRENCY_BEFORE.search(left), _CURRENCY_AFTER.match(right)
    if left and left[-1].isalnum() and not prefix:
        return None
    if prefix:
        left = left[:prefix.start()]
    if suffix:
        right = right[suffix.end():]
    before, left = _bound(left, _BEFORE)
    after, right = _bound(right, _AFTER)
    if before is not None and after is not None and before != after:
        return None
    inclusive = before if before is not None else after
    if inclusive is None:
        return None

    scope = left + " " + right
    shown_only = bool(_RECOGNIZED_SCOPE.search(scope))
    if not (prefix or suffix or _PRICE_CONTEXT.search(clean) or (amount[0].endswith("k") and shown_only)):
        return None
    scope = _RECOGNIZED_SCOPE.sub(" ", scope)
    matched = [(name, pattern) for name in categories if (pattern := _category_pattern(name)) and pattern.search(scope)]
    if len(matched) > 1 or (not matched and not shown_only):
        return None
    category, pattern = matched[0] if matched else (None, None)
    if pattern:
        scope = pattern.sub(" ", scope)

    for equal, grammar in _EQUALITY:
        equality = re.compile(rf"(?<!\w){grammar}(?=$|[\s,;:.?!])", re.I)
        if equality.search(scope):
            if equal != inclusive:
                return None
            scope = equality.sub(" ", scope)
    scope = _AUX.sub(" ", scope)
    # Anything still meaningful is a different request (feature, brand,
    # unit, quantity, freight, purchase, unknown relation, or another scope).
    # ASCII and native combining marks are kept by splitting only punctuation.
    if any(word not in _STOP for word in re.split(r"[\s,.;:!?]+", scope) if word):
        return None
    return LocalBudget(_amount_minor(amount[0]), inclusive, category, shown_only)


def local_budget_locale(message, fallback):
    if re.search(r"[\u0d80-\u0dff]", message):
        return "si"
    if re.search(r"[\u0b80-\u0bff]", message):
        return "ta"
    if _SINGLISH.search(message):
        return "si-Latn"
    return fallback if fallback in _REPLIES else "en"


_REPLIES = {
    "en": (
        "In-stock options below {amount}, before delivery.",
        "In-stock options up to {amount}, before delivery.",
        "I found no in-stock options below {amount} in that list.",
        "I found no in-stock options up to {amount} in that list.",
    ),
    "si": (
        "ඩිලිවරි ගාස්තුවට කලින් {amount}ට අඩු, දැන් ගන්න පුළුවන් තේරීම්.",
        "ඩිලිවරි ගාස්තුවට කලින් {amount} දක්වා දැන් ගන්න පුළුවන් තේරීම්.",
        "ඒ ලැයිස්තුවේ {amount}ට අඩුවෙන් දැන් ගන්න පුළුවන් දෙයක් හම්බ වුණේ නැහැ.",
        "ඒ ලැයිස්තුවේ {amount} දක්වා දැන් ගන්න පුළුවන් දෙයක් හම්බ වුණේ නැහැ.",
    ),
    "si-Latn": (
        "Delivery eka nathuwa {amount}ta aduwen stock thiyena options.",
        "Delivery eka nathuwa {amount} wenakan stock thiyena options.",
        "E list eke {amount}ta aduwen stock thiyena options naha.",
        "E list eke {amount} wenakan stock thiyena options naha.",
    ),
    "ta": (
        "விநியோகக் கட்டணம் தவிர்த்து {amount}க்குக் குறைவாக இருப்பில் உள்ளவை.",
        "விநியோகக் கட்டணம் தவிர்த்து {amount} வரை இருப்பில் உள்ளவை.",
        "அந்தப் பட்டியலில் {amount}க்குக் குறைவான பொருட்கள் இருப்பில் இல்லை.",
        "அந்தப் பட்டியலில் {amount} வரை பொருட்கள் இருப்பில் இல்லை.",
    ),
}


def local_budget_text(request, amount, locale, has_matches):
    index = (0 if has_matches else 2) + int(request.inclusive)
    return _REPLIES[locale][index].format(amount=amount)


_MARKED_BUDGET_TEXT = {
    "en": ("I can’t confirm listed LKR prices for these items.", "{name}: from {price}", "A few options:"),
    "si": ("මේ භාණ්ඩවල රුපියල් මිල තහවුරු කරන්න බැහැ.", "{name}: {price} සිට", "තේරීම් කිහිපයක්:"),
    "si-Latn": ("Me items wala LKR mila thahawuru karanna ba.", "{name}: {price} idala", "Options kihipayak:"),
    "ta": ("இந்தப் பொருட்களின் பட்டியல் விலையை இலங்கை ரூபாயில் உறுதிப்படுத்த முடியவில்லை.",
           "{name}: {price} முதல்", "சில தேர்வுகள்:"),
}


def marked_budget_text(budget, locale, offers, *, money_label, text_only=False):
    unavailable, row, heading = _MARKED_BUDGET_TEXT[locale]
    if offers is None:
        return unavailable
    reply = local_budget_text(budget, money_label(budget.amount_minor), locale, bool(offers))
    if text_only and offers:
        # Signed chat keeps the existing menu and gets text instead of cards.
        # A short sample of buyable starting prices still answers the question.
        lines = [row.format(name=" ".join(item["name"].split()), price=money_label(item["sellingPriceMinor"]))
                 for item in offers[:3]]
        return "\n".join([reply, heading, *lines])
    return reply
