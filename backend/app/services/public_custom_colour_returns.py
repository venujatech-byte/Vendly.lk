"""Read a seller's exact listing exclusion for ordinary custom-colour returns."""
from dataclasses import dataclass
import re
import unicodedata


_DASHES = str.maketrans("‐‑‒–—−’", "------'")
_TITLE = r"(?P<title>[^,!?;:/\n]{1,160}?)"
_CUSTOM_COLOUR = r"custom[- ]colou?r"
_EN_UNOPENED = r"(?: (?:(?:if i (?:leave|keep) it|even if it's|even if it is) unopened))?"
_FRAMES = (
    ("en", rf"can i return (?:a |the )?{_CUSTOM_COLOUR} {_TITLE}{_EN_UNOPENED}"),
    ("en", rf"what(?:'s| is) the return window (?:for|on) (?:a |the )?{_CUSTOM_COLOUR} {_TITLE}{_EN_UNOPENED}"),
    ("en", rf"can i return {_TITLE} if (?:i order it in|it is made in) (?:a |my )?{_CUSTOM_COLOUR}"),
    ("si", rf"{_TITLE} එක (?:මට ඕන පාටකින් හදවා ගත්තොත්|custom පාටකින් ගත්තොත්)"
           r"(?:,? පැකට් එක ඇරලා නැති වුණත්)? ආපහු දෙන්න පුළුවන්ද"),
    ("si-Latn", rf"{_TITLE} (?:(?:eke|ekata) )?{_CUSTOM_COLOUR} ekak (?:gaththoth|gattoth|order kaloth)"
                r"(?:,? (?:unopened unath|pack eka open nokarath))? return karanna puluwanda"),
    ("ta", rf"{_TITLE}(?:-ஐ| ஐ) (?:எனக்கு வேண்டிய நிறத்தில் செய்தால்|விருப்ப நிறத்தில் வாங்கினால்)"
           r"(?:,? (?:பொதியைத் திறக்காமல்|பெட்டியைத் திறக்காவிட்டாலும்))? திருப்பிக் கொடுக்க முடியுமா"),
)
_QUESTIONS = tuple((locale, re.compile(pattern)) for locale, pattern in _FRAMES)
_UNBOUND_TITLE = re.compile(
    r"\b(?:and|or|vs|versus|for|with|without|if|when|except|but|instead|"
    r"refund|damaged|defective|faulty|wrong|cancel|order|earlier|previous|sku|warranty)\b"
    r"|(?: සහ | හෝ | පමණක් | මගේ ඇණවුම| மற்றும் | அல்லது |என் ஆர்டர்|பணத்தைத் திரும்ப)"
)
_UNNAMED_TITLE = re.compile(
    r"(?:(?:this|that|my|our|your|the (?:first|second|third|selected|listed|shown))(?: .+)?"
    r"|(?:the )?(?:it|one|custom[- ]colou?rs?|items?|products?|model|order))"
)
_POLICY_WORD = re.compile(
    r"\b(?:returns?|returned|returnable|refun\w+|exchang\w+|eligib\w+|rescind|"
    r"(?:send|bring|take|give|accept)(?:ing)? (?:\w+ ){0,2}back)\b"
    r"|ආපසු|නැවත භාර|திருப்பி|பணத்தைத் திரும்ப"
)
_POLICY_CONTINUATION = re.compile(
    r"^(?:except(?:ion)?\b|unless\b|however\b|but\b|only (?:if|when)\b|subject to\b|"
    r"(?:example|sample|draft)\b|not (?:confirmed|final)\b|"
    r"(?:this|that) (?:condition|exclusion|policy|rule|only applies|does not apply)\b)"
)
_CUSTOM_TERMS = re.compile(r"\b(?:custom[ -]?(?:made)?|bespoke|personali[sz]\w*|made[- ]to[- ]order)\b|"
                           r"ඇණවුමට හද|வேண்டிய நிறம்|விருப்ப நிறம்")
_EXCLUSION = re.compile(
    rf"(?:ordinary returns: )?(?:{_CUSTOM_COLOUR}s|{_CUSTOM_COLOUR} orders)"
    r"(?: of this (?:item|product|cover))? "
    r"(?:are not eligible for ordinary returns|are excluded from (?:the shop's )?ordinary returns"
    r"|cannot be returned|are non-returnable)"
    r"(?:,? even if (?P<condition>unopened and unused|unopened|unused))?[.]?"
)


def _normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).translate(_DASHES).casefold().split())


@dataclass(frozen=True)
class CustomColourQuestion:
    title: str
    locale: str

    def listings(self, products):
        # Compare the entire title, not a selected/shown item, partial model,
        # similar name, SKU, or a guessed generic category.
        return [product for product in products if isinstance(name := product.get("name"), str)
                and _normalize(name) == self.title]

    def is_category(self, categories):
        return any(isinstance(name, str) and _normalize(name) == self.title for name in categories)


def custom_colour_return_question(message):
    normalized = _normalize(message).rstrip("?.!？")
    for locale, frame in _QUESTIONS:
        if match := frame.fullmatch(normalized):
            title = match["title"]
            if _UNBOUND_TITLE.search(title) or _UNNAMED_TITLE.fullmatch(title) or not any(ch.isalpha() for ch in title):
                continue
            return CustomColourQuestion(title, locale)
    return None


@dataclass(frozen=True)
class CustomColourExclusion:
    condition: str | None


def listed_custom_colour_exclusion(product, shop_returns):
    """Only an explicit standalone exclusion in the primary title-bound listing."""
    # A custom-shop clause could qualify, override, or contradict this listing.
    # The ordinary shop rule by itself neither establishes nor rebuts a custom
    # exclusion, and aiDescription never supplies a binding seller term.
    if isinstance(shop_returns, str):
        terms = _normalize(shop_returns)
        if _CUSTOM_TERMS.search(terms) and _POLICY_WORD.search(terms):
            return None
    source = product.get("description")
    if not isinstance(source, str) or len(source) > 4000:
        return None
    exclusion = None
    for raw in re.split(r"\n+|(?<=[.!?])\s+", source):
        line = _normalize(raw).lstrip("•*- ")
        if not line:
            continue
        match = _EXCLUSION.fullmatch(line)
        if match and exclusion is None:
            exclusion = CustomColourExclusion(match["condition"])
        elif _POLICY_WORD.search(line) or _POLICY_CONTINUATION.search(line):
            # Don't peel exceptions, reinterpret another policy clause or
            # collapse multiple potentially competing seller statements.
            return None
    return exclusion


_COPY = {
    "en": (
        "The seller’s listing for {name} excludes custom colours from ordinary returns{condition}.",
        "I can’t confirm the seller’s return policy for a custom colour of that item.",
        "I can’t find that exact item in this shop’s listings, so I can’t confirm its custom-colour return policy.",
        "More than one listing has that name, so I can’t confirm the custom-colour return policy for the item you mean.",
    ),
    "si": (
        "{name} ලැයිස්තුව අනුව, ඉල්ලීමකට හදන පාටවලට සාමාන්‍ය ආපසු දීමේ ප්‍රතිපත්තිය අදාළ නැහැ{condition}.",
        "ඒ භාණ්ඩයට ඉල්ලීමකට හදන පාටක් ගත්තොත් ආපහු දෙන්න පුළුවන්ද කියලා කඩේ ප්‍රතිපත්තියෙන් තහවුරු කරන්න බැහැ.",
        "ඒ නම තියෙන භාණ්ඩය කඩේ ලැයිස්තුවේ හම්බ වුණේ නැහැ. ඒ නිසා ඉල්ලීමකට හදන පාටකට අදාළ ආපසු දීමේ ප්‍රතිපත්තිය තහවුරු කරන්න බැහැ.",
        "ඒ නම තියෙන භාණ්ඩ එකකට වඩා තියෙනවා. ඔයා අදහස් කරන භාණ්ඩයේ ආපසු දීමේ ප්‍රතිපත්තිය තහවුරු කරන්න බැහැ.",
    ),
    "si-Latn": (
        "{name} eke listing eke kiyanne custom colours ordinary returns walata adala na{condition}.",
        "E item eke custom colour ekak return karanna puluwanda kiyala shop eke policy eken thahawuru karanna ba.",
        "E exact item eka me shop eke listings wala hambune na. E nisa custom-colour return policy eka thahawuru karanna ba.",
        "E namata listings ekakata wada thiyenawa. Oya ahana item eke custom-colour return policy eka thahawuru karanna ba.",
    ),
    "ta": (
        "{name} பொருளின் பட்டியல்படி, விருப்பத்துக்கேற்ப செய்த நிறங்களுக்குச் சாதாரண திருப்பிக் கொடுக்கும் விதி பொருந்தாது{condition}.",
        "அந்தப் பொருளின் விருப்ப நிறத்தைத் திருப்பிக் கொடுக்க முடியுமா என்று கடையின் விதிகளிலிருந்து உறுதிப்படுத்த முடியவில்லை.",
        "அந்தச் சரியான பொருள் கடையின் பட்டியலில் இல்லை. அதனால் அதன் விருப்ப நிறத்திற்கான திருப்பிக் கொடுக்கும் விதியை உறுதிப்படுத்த முடியவில்லை.",
        "அதே பெயரில் ஒன்றுக்கு மேற்பட்ட பொருட்கள் உள்ளன. நீங்கள் குறிப்பிடும் பொருளுக்கான விதியை உறுதிப்படுத்த முடியவில்லை.",
    ),
}
_CONDITIONS = {
    "unopened": (", even if unopened", ", පැකට් එක ඇරලා නැති වුණත්", ", pack eka open karala nathath",
                 ", பொதியைத் திறக்காவிட்டாலும்"),
    "unused": (", even if unused", ", භාවිතා කරලා නැති වුණත්", ", use karala nathath", ", பயன்படுத்தாவிட்டாலும்"),
    "unopened and unused": (", even if unopened and unused", ", පැකට් එක ඇරලත් නැති, භාවිතා කරලත් නැති වුණත්",
                            ", pack eka open karalath nathi, use karalath nathi unath",
                            ", பொதியைத் திறக்காமலும் பொருளைப் பயன்படுத்தாமலும் இருந்தாலும்"),
}
_INDEX = {"en": 0, "si": 1, "si-Latn": 2, "ta": 3}


def custom_colour_return_reply(listings, shop_returns, locale):
    known, unknown, unlisted, ambiguous = _COPY[locale]
    if not listings:
        return unlisted
    if len(listings) != 1:
        return ambiguous
    listing = listings[0]
    if not (exclusion := listed_custom_colour_exclusion(listing, shop_returns)):
        return unknown
    condition = _CONDITIONS[exclusion.condition][_INDEX[locale]] if exclusion.condition else ""
    return known.format(name=listing["name"], condition=condition)
