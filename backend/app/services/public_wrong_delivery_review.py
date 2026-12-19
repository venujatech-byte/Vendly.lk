"""Public wrong-item/colour reporting policy, not a refund, shipment, or claim."""
from dataclasses import dataclass
import re
import unicodedata


_TITLE = r"(?P<title>[^,.!?;:/\n]{1,160}?)"
_COLS = r"colou?rs?"
_WRONG = rf"(?:wrong|incorrect)[ -](?P<scope>items?|{_COLS})"
_OPENING = r"(?P<opening>after the seal has been opened|after opening the parcel|after the parcel has been opened)"
_PROOF = r"(?P<proof>the parcel label and a photo|a photo and the parcel label|a photo of the item and the parcel label)"
_QUESTIONS = (
    ("en", "colour", False, False,
     rf"(?:the )?{_TITLE} came in a different {_COLS} from the one ordered[.!] what steps does the shop publish for reporting that"),
    ("en", "colour", False, False,
     rf"(?:the )?{_TITLE} arrived in the wrong {_COLS}[.!] how do i report it for review"),
    ("en", "item", True, False,
     r"what does the seller require to report a wrong item after opening the parcel"),
    ("en", "item", False, False,
     r"what is the seller's process for reporting a wrong item"),
    ("si-Latn", "colour", False, True,
     rf"{_TITLE} eke order karapu paata nemei awe[.!] mehema unama refund process eka kohomada"),
    ("si-Latn", "item", True, False,
     r"parcel eke awith thiyenne wena item ekak[.!] seal kadala baluwath review ekata yawanna puluwanda"),
    ("si-Latn", "item", False, False,
     r"wena (?:item|lamp) ekak awoth photo ekak witharak hari da, parcel label ekath oneda"),
    ("si", "colour", True, False,
     rf"{_TITLE} එක වැරදි පාටකින් (?:ලැබුණොත්|ආවොත්), පැකට් එක ඇරලා තිබුණත් කඩේට දැනුම් දෙන්නේ කොහොමද"),
    ("si", "item", True, False,
     r"it was sent as a gift[.!] ලබපු කෙනාට වැරදි ලාම්පුවක් ලැබුණොත්, "
     r"ඒක ඇරලා බලලා තිබුණත් මුලින්ම එවන්න ඕන මොනවාද"),
    ("ta", "item", True, False,
     rf"{_TITLE}(?:-க்கு| க்கு) பதிலாக வேறு பொருள் வந்தால், பொதியைத் திறந்த பின்னரும் ஆய்வுக்குத் தெரிவிக்க என்ன தேவை"),
)
_FRAMES = tuple((lang, kind, opened, refund, re.compile(frame)) for lang, kind, opened, refund, frame in _QUESTIONS)
_UNBOUND_TITLE = re.compile(
    r"^(?:my|our|this|that|your|first|second|earlier|previous)\b"
    r"|\b(?:refund|order|claim|cancel|and|or|versus|if|instead|warranty)\b"
    r"| සහ | හෝ | மற்றும் | அல்லது "
)

_REVIEW = re.compile(
    rf"(?:an? )?{_WRONG} (?:may|can) be (?P<method>sent|reported) for review(?: {_OPENING})?[.]?"
)
_REPORT = re.compile(
    rf"if (?:we|the shop|the seller) sent (?:an? |the )?{_WRONG}, "
    rf"(?:the )?customer (?:may|can) (?P<method>report|send) it for review(?: {_OPENING})?[.]?"
)
_INCLUDE = re.compile(rf"for {_WRONG} review, include {_PROOF}[.]?")
_POSSIBLY_SAME_RULE = re.compile(
    r"\b(?:review\w*|repor(?:t|ts|ted|ting)|send|sent|seal|opened|label|photos?|any evidence|proof)\b"
    r"|දැනුම්|පරීක්ෂ|லேபிள்|புகார்|ஆய்வு"
)
_CONDITIONAL = re.compile(
    r"^(?:however|but|except(?:ion)?|unless|otherwise|only (?:if|when|after)|subject to|provided that|"
    r"(?:this|that) (?:rule|review|process|only applies|does not apply)|"
    r"(?:it|they) (?:cannot|must not|may not) be (?:sent|reported))\b"
)
_UNPUBLISHED = re.compile(r"^(?:example|sample|draft|not (?:confirmed|final))\b")
_UNSCOPED_LIMIT = re.compile(
    r"^(?:no (?:reports?|reviews?)|(?:items?|parcels?|products?) (?:cannot|may not|must not) be (?:sent|reported)"
    r"|(?:reports?|reviews?) (?:are not accepted|are refused|are only accepted))\b"
)
_SCOPE_MARKS = {
    "item": re.compile(r"\b(?:wrong|incorrect)[ -]items?\b|වැරදි භාණ්ඩ|தவறான பொருள்|வேறு பொருள்"),
    "colour": re.compile(r"\b(?:wrong|incorrect|different)[ -]colou?rs?\b|වැරදි පාට|தவறான நிறம்"),
}


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).replace("’", "'").casefold().split())


@dataclass(frozen=True)
class WrongDeliveryQuestion:
    locale: str
    scope: str
    needs_opening: bool
    mentions_refund_process: bool
    title: str | None

    def matches_catalogue(self, products):
        if self.title is None:
            return True
        return sum(1 for item in products if isinstance(name := item.get("name"), str)
                   and _key(name) == self.title) == 1


def wrong_delivery_question(message):
    text = _key(message).rstrip("?.!？")
    for locale, scope, opened, refund, frame in _FRAMES:
        if match := frame.fullmatch(text):
            title = match.groupdict().get("title")
            if title and (_UNBOUND_TITLE.search(title) or not any(ch.isalpha() for ch in title)):
                continue
            return WrongDeliveryQuestion(locale, scope, opened, refund, title)
    return None


@dataclass(frozen=True)
class WrongDeliveryReview:
    method: str
    opening: str | None
    photo_of_item: bool


def wrong_delivery_review_rule(source, question):
    """Only one complete review clause and one matching proof clause from the seller."""
    if not isinstance(source, str) or len(source) > 4000:
        return None
    review = proof = None
    previous_target = False
    for part in re.split(r"\n+|(?<=[.!?。])\s+", source):
        line = _key(part).lstrip("•*- ")
        if not line:
            continue
        if (_UNPUBLISHED.search(line) or _UNSCOPED_LIMIT.search(line)
                or previous_target and _CONDITIONAL.search(line)):
            return None
        instruction = _REVIEW.fullmatch(line) or _REPORT.fullmatch(line)
        evidence = _INCLUDE.fullmatch(line)
        match = instruction or evidence
        previous_target = bool(match and ("item" if match["scope"].startswith("item") else "colour") == question.scope)
        if previous_target and instruction:
            if review is not None:
                return None
            review = instruction
        elif previous_target and evidence:
            if proof is not None:
                return None
            proof = evidence
        elif not match and _SCOPE_MARKS[question.scope].search(line) and _POSSIBLY_SAME_RULE.search(line):
            return None
    if review is None or proof is None or question.needs_opening and review["opening"] is None:
        return None
    opening = "seal" if review["opening"] == "after the seal has been opened" else "parcel" if review["opening"] else None
    return WrongDeliveryReview("send" if review["method"].startswith("sen") else "report",
                               opening, "of the item" in proof["proof"])


_SCOPE = {
    "item": ("wrong item", "වැරදි භාණ්ඩය", "wena item eka", "தவறான பொருள்"),
    "colour": ("wrong colour", "වැරදි පාටකින් ලැබුණු භාණ්ඩය", "waradi paata awapu item eka", "தவறான நிறத்தில் வந்த பொருள்"),
}
_METHODS = {
    "send": ("can be sent for review", "පරීක්ෂාවට එවන්න පුළුවන්", "review ekata yawanna puluwan", "ஆய்வுக்கு அனுப்பலாம்"),
    "report": ("can be reported for review", "පරීක්ෂාව සඳහා කඩේට දැනුම් දෙන්න පුළුවන්",
               "review ekata report karanna puluwan", "ஆய்வுக்காகக் கடைக்குத் தெரிவிக்கலாம்"),
}
_OPEN_WORDS = {
    "seal": ("after opening the seal", "සීල් එක ඇරියට පස්සේ", "seal eka kadala passe", "முத்திரையைத் திறந்த பிறகு"),
    "parcel": ("after opening the parcel", "පාර්සලය ඇරියට පස්සේ", "parcel eka arala passe", "பொதியைத் திறந்த பிறகு"),
}
_PHOTO = ("a photo", "ඡායාරූපයක්", "photo ekak", "ஒரு புகைப்படம்")
_ITEM_PHOTO = ("a photo of the item", "භාණ්ඩයේ ඡායාරූපයක්", "item eke photo ekak", "பொருளின் புகைப்படம்")
_COPY = {
    "en": ("The seller’s policy says the {scope} {method}{opened}. It lists the parcel label and {photo} for review.",
           "I can’t confirm how the seller handles reports about a {scope}.",
           "That’s the reporting step, not a refund decision."),
    "si": ("කඩේ ප්‍රතිපත්තිය අනුව, {opened}{scope} {method}. ඒ සඳහා parcel label එක සහ {photo} සඳහන් කරලා තියෙනවා.",
           "{scope} ගැන කඩේට දැනුම් දෙන විදිහ ප්‍රතිපත්තියෙන් තහවුරු කරන්න බැහැ.",
           "මේක දැනුම් දෙන විදිහ විතරයි. මුදල් ආපසු දෙන තීරණයක් නෙවෙයි."),
    "si-Latn": ("Shop eke policy eka anuwa, {scope} {opened}{method}. Review ekata parcel label eka saha {photo} one kiyala thiyenawa.",
                "{scope} gana report karana widiya shop eke policy eken thahawuru karanna ba.",
                "Meka report karana widiya witharai. Refund eka gana decision ekak nemei."),
    "ta": ("கடையின் விதிப்படி, {opened}{scope} {method}. ஆய்வுக்கு பார்சல் லேபிள் மற்றும் {photo} வேண்டும் என்று குறிப்பிட்டுள்ளது.",
           "{scope} குறித்து எப்படித் தெரிவிக்க வேண்டும் என்பதைக் கடையின் விதிகளிலிருந்து உறுதிப்படுத்த முடியவில்லை.",
           "இது தெரிவிக்கும் முறை மட்டுமே; பணத்திருப்புக்கான முடிவு அல்ல."),
}


def wrong_delivery_review_reply(question, rule, locale):
    index = ("en", "si", "si-Latn", "ta").index(locale)
    known, unknown, limit = _COPY[locale]
    scope = _SCOPE[question.scope][index]
    if rule is None:
        return unknown.format(scope=scope)
    opened = _OPEN_WORDS[rule.opening][index] if rule.opening else ""
    if opened:
        opened = f" {opened}" if locale == "en" else f"{opened} "
    if locale == "ta":
        scope = scope.removesuffix("பொருள்") + "பொருளை"
    photo = (_ITEM_PHOTO if rule.photo_of_item else _PHOTO)[index]
    reply = known.format(scope=scope, method=_METHODS[rule.method][index], opened=opened, photo=photo)
    return f"{reply} {limit}" if question.mentions_refund_process else reply
