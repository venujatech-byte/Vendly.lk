"""Only seller-published tabletop stand contents for a photo/art frame."""
from dataclasses import dataclass
import re

from app.services.text import word_characters


def _words(value):
    return " ".join(word_characters(str(value).replace("\u200d", "").replace("\u200c", "")).split())


_QUESTION_BREAK = re.compile(r"[!?…。！？;\r\n]+|(?<![0-9])\.|\.(?![0-9])")
_EN_PART = r"(?:table(?:top| top) (?:stand|easel)|table stand|easel stand|desk stand|fold out (?:leg|stand))"
_EN = (
    re.compile(
        rf"does (?:the )?(?P<frame>.+?) (?:come with|include|have) (?:an? |the )?{_EN_PART}"
        r"(?: (?:for tabletop display|so it can sit on (?:a |the |my )?(?:desk|table|shelf)))?"
    ),
    re.compile(rf"is (?:an? |the )?{_EN_PART} included with (?:the )?(?P<frame>.+)"),
)
_SI = re.compile(
    r"(?P<frame>.+?)(?: එකට| එකේ| එක)? "
    r"(?:(?:මේසෙ|මේසේ|මේසය) උඩ (?:හිටවන්න|තියාගන්න) (?:පාදයක්|stand එකක්)|මේස පාදයක්) "
    r"(?:එක්ක )?(?:එනවද|තියෙනවද|ලැබෙනවද)"
)
_SI_LATN = re.compile(
    r"(?P<frame>.+?)(?: eka| eke| ekata)?(?: (?:desk eke|desk eka uda|table eka uda) thiyanna)? "
    rf"(?:{_EN_PART}|table eka uda thiyanna stand) eka "
    r"(?:box eke (?:enawada|thiyenawada)|include da|included da)(?: nathnam wenama ganna oneda)?"
)
_TA = re.compile(
    r"(?P<frame>.+?)(?: இற்கு| உடன்)? "
    r"(?:மேசையின் மேல்|மேசையில்) நிறுத்துவதற்கான (?:ஸ்டாண்ட்|தாங்கி) "
    r"(?:பெட்டியில் )?(?:சேர்க்கப்பட்டுள்ளதா|கிடைக்குமா|உள்ளதா)"
)
# One separate reason or an explicit admission that no frame option is
# selected is safe, not a second request to mount, order or install anything.
_ANCILLARY = re.compile(
    r"(?:(?:i rent and )?(?:i )?(?:can t|cannot|do not want to|don t want to) "
    r"(?:hang it|put hooks) on (?:the |my )?wall|size eka thama thoruwe na)"
)
_DEICTIC = frozenset(map(_words, (
    "this frame", "this photo frame", "මේ frame", "මේ ෆ්‍රේම්",
    "me frame", "meka frame", "இந்த frame", "இந்த புகைப்பட சட்டம்", "இந்தப் படச்சட்டம்",
)))
_FRAME_CATEGORY = re.compile(r"(?:photo|picture|art|poster|gallery|portrait) frames?")
_FRAME_NAME = re.compile(r"\b(?:photo|picture|art|poster|gallery|portrait) frames?\b")
_NAMED_FRAME = re.compile(r"\bframe$")
_OTHER_FRAME = re.compile(r"\b(?:bed|bike|door|window|monitor|glasses|sofa|table|desk|chair|furniture|bicycle) frame\b")


@dataclass(frozen=True)
class FrameStandQuestion:
    subject: str
    locale: str

    def target(self, products, session):
        """Return a current seller frame, or None without choosing another item."""
        live = [p for p in products if p.get("status") in (None, "active")
                and isinstance(p.get("name"), str) and p["name"].strip() and (
            _FRAME_CATEGORY.fullmatch(_words(p.get("categoryName", "")))
            or (_words(p.get("categoryName", "")) in {"frame", "frames"} and _FRAME_NAME.search(_words(p.get("name", ""))))
        )]
        if self.subject in _DEICTIC:
            detail, selected = session.get("detailProductId"), session.get("selectedProductId")
            focused = {key for key in (detail, selected) if isinstance(key, str) and key}
            if len(focused) != 1:
                return None
            if not (isinstance(detail, str) and detail):
                # An old selection alone is not "this", even if this seller
                # has only one live frame. A current singleton can corroborate it.
                shown = session.get("lastShownProductIds")
                if not isinstance(shown, list) or len(shown) != 1 or shown[0] != selected:
                    return None
            matches = [p for p in live if p.get("id") in focused]
        else:
            matches = [p for p in live if _words(p.get("name", "")) == self.subject]
        return matches[0] if len(matches) == 1 else None

    @property
    def refers_to_current_frame(self):
        return self.subject in _DEICTIC

    def is_frame_reference(self):
        # Unknown explicit frame names and missing focused frame get a local
        # clarification. A request about a different kind of furniture does not.
        return self.subject in _DEICTIC or bool(
            _NAMED_FRAME.search(self.subject) and not _OTHER_FRAME.search(self.subject)
        )


def frame_stand_question(message):
    parts = [clause for part in _QUESTION_BREAK.split(message) if (clause := _words(part))]
    if len(parts) == 2:
        main = [clause for clause in parts if not _ANCILLARY.fullmatch(clause)]
        if len(main) != 1:
            return None
        parts = main
    if len(parts) != 1:
        return None
    for locale, rules in (("en", _EN), ("si", (_SI,)), ("si-Latn", (_SI_LATN,)), ("ta", (_TA,))):
        for rule in rules:
            if match := rule.fullmatch(parts[0]):
                return FrameStandQuestion(match["frame"], locale)
    return None


_FOR_FRAME = r"(?:the |this )?(?:(?:photo|art|picture) )?frame"
_SELLER_STAND = r"(?:an? |the )?(?:(?:matching|attached) )?(?:tabletop easel stand|tabletop stand|table top stand|table stand|easel stand|desk stand)"
_SELLER_PUBLISHED = (
    ("separate", re.compile(rf"{_SELLER_STAND} (?:is )?sold separately")),
    ("absent", re.compile(
        rf"(?:{_SELLER_STAND} (?:is )?not included(?: in the (?:box|package))?"
        rf"|(?:the |this )?package does not include {_SELLER_STAND}"
        rf"|{_FOR_FRAME} does not (?:have|include|come with) {_SELLER_STAND}"
        rf"|no {_SELLER_STAND} (?:is )?included)"
    )),
    ("included", re.compile(
        rf"(?:{_SELLER_STAND} (?:is )?included(?: for tabletop display| in the (?:box|package))?"
        rf"|{_FOR_FRAME} (?:includes|comes with) {_SELLER_STAND})"
    )),
    ("included", re.compile(r"மேசையில் நிறுத்துவதற்கான (?:ஸ்டாண்ட்|தாங்கி) பெட்டியில் சேர்க்கப்பட்டுள்ளது")),
    ("absent", re.compile(r"மேசையில் நிறுத்துவதற்கான (?:ஸ்டாண்ட்|தாங்கி) பெட்டியில் சேர்க்கப்படவில்லை")),
    ("included", re.compile(r"මේස පාදයක් (?:පෙට්ටියට ඇතුළත්|එක්ක එනවා)")),
    ("absent", re.compile(r"මේස පාදයක් (?:පෙට්ටියට ඇතුළත් නැහැ|එක්ක එන්නේ නැහැ)")),
)
_PACKAGE_HEADING = re.compile(
    r"\A(?:package contents|in the box|what(?:'|’)s included|පෙට්ටියේ ඇතුළත් දේ|பெட்டியில் உள்ளவை)"
    r"[ \t]*:[ \t]*(?:\r?\n[ \t]*)?", re.I,
)


def published_frame_stand(product):
    description = product.get("description")
    variants = product.get("variants")
    if (not isinstance(description, str) or product.get("hasSizes")
            or (isinstance(variants, list) and len(variants) > 1)):
        return None
    # The *whole* seller description must be the fact, with at most a
    # specific package heading and one final full stop. Never search prose,
    # headings/qualifiers or multiple statements for a fragment to endorse.
    raw = _PACKAGE_HEADING.sub("", description.strip(), count=1).strip()
    if raw.endswith((".", "。")):
        raw = raw[:-1]
    letters = word_characters(raw.replace("\u200d", "").replace("\u200c", "").replace("-", " "))
    if not raw or any(char == "-" and not (i and raw[i-1].isalpha() and raw[i+1:i+2].isalpha())
                      for i, char in enumerate(raw)):
        return None
    # Only linear word formatting is allowed after stripping the one
    # declared heading/stop. Questions, quoted text and intervening
    # punctuation never become an unconditional claim.
    if any(not (char in " \t-\u200d\u200c" or word_characters(char).strip()) for char in raw):
        return None
    clause = " ".join(letters.split())
    return next((kind for kind, rule in _SELLER_PUBLISHED if rule.fullmatch(clause)), None)


_REPLIES = {
    "en": {
        "included": "The seller’s listing says a tabletop stand is included.",
        "absent": "The seller’s listing says this frame does not come with a tabletop stand.",
        "separate": "The seller’s listing says the tabletop stand is sold separately.",
        "unknown": "I can’t confirm from the seller’s listing whether a tabletop stand comes with this frame.",
        "which": "I can’t confirm which frame you mean. What’s the listing name?",
        "unlisted": "I can’t confirm that named frame in this shop’s current listings. Can you share its link?",
    },
    "si": {
        "included": "මේ frame එක එක්ක මේස පාදයක් ලැබෙනවා කියලා seller listing එකේ දාලා තියෙනවා.",
        "absent": "මේ frame එක එක්ක මේස පාදයක් නැහැ කියලා seller listing එකේ දාලා තියෙනවා.",
        "separate": "මේස පාදය වෙනම විකුණනවා කියලා seller listing එකේ දාලා තියෙනවා.",
        "unknown": "මේ frame එක එක්ක මේස පාදයක් ලැබෙනවද කියලා sellerගේ listing එකෙන් තහවුරු කරන්න බැහැ.",
        "which": "ඔයා කියන්නේ මොන frame එකද කියලා තහවුරු කරන්න බැහැ. Listing එකේ නම මොකක්ද?",
        "unlisted": "ඒ නම තියෙන frame එක මේ කඩේ දැනට තියෙන listing වලින් තහවුරු කරන්න බැහැ. Link එක එවන්න පුළුවන්ද?",
    },
    "si-Latn": {
        "included": "Me listing eka anuwa tabletop stand eka box eke enawa.",
        "absent": "Me frame eka ekka tabletop stand eka enne na kiyala seller dala thiyenawa.",
        "separate": "Me frame eke tabletop stand eka wenama wikunanawa kiyala seller dala thiyenawa.",
        "unknown": "Me frame eka ekka tabletop stand eka enawada kiyala sellerge listing eken confirm karanna ba.",
        "which": "Oya kiyanne mona frame ekada kiyala confirm karanna ba. Listing eke nama mokakda?",
        "unlisted": "E namata thiyena frame eka me shop eke listing walin confirm karanna ba. Link eka ewanna puluwanda?",
    },
    "ta": {
        "included": "இந்தப் பட்டியலில் மேசையில் வைக்கும் ஸ்டாண்ட் சேர்க்கப்பட்டுள்ளது என்று விற்பனையாளர் குறிப்பிட்டுள்ளார்.",
        "absent": "இந்த ஃபிரேமுடன் மேசை ஸ்டாண்ட் சேர்க்கப்படவில்லை என்று பட்டியலில் குறிப்பிடப்பட்டுள்ளது.",
        "separate": "இந்த ஃபிரேமுக்கான மேசை ஸ்டாண்ட் தனியாக விற்கப்படுகிறது என்று விற்பனையாளர் குறிப்பிட்டுள்ளார்.",
        "unknown": "இந்த ஃபிரேமுடன் மேசை ஸ்டாண்ட் வருமா என்பதை விற்பனையாளரின் பட்டியலில் உறுதிப்படுத்த முடியவில்லை.",
        "which": "நீங்கள் எந்த ஃபிரேமைக் குறிப்பிடுகிறீர்கள் என்பதை உறுதிப்படுத்த முடியவில்லை. பட்டியலின் பெயர் என்ன?",
        "unlisted": "அந்தப் பெயருள்ள ஃபிரேமை இந்தக் கடையின் பட்டியலில் உறுதிப்படுத்த முடியவில்லை. அதன் இணைப்பை அனுப்ப முடியுமா?",
    },
}


def frame_stand_reply(product, locale, *, refers_to_current_frame):
    if product is None:
        return _REPLIES[locale]["which" if refers_to_current_frame else "unlisted"]
    # The title is identity evidence only, not reply content: it can
    # contain merchant-controlled price/count text or option labels.
    return _REPLIES[locale][published_frame_stand(product) or "unknown"]
