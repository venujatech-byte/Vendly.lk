"""Only standalone refusals of the current chat's pending phone check."""
import re
import unicodedata


_EN_NUMBER = r"my (?:mobile|phone) number"
_EN_ORDER = r"(?:my|the|this) order"
_EN_STOP = (
    rf"(?:please,? )?(?:stop (?:verifying {_EN_ORDER}|asking (?:me )?for {_EN_NUMBER}|"
    rf"(?:the )?(?:(?:order|phone) verification|verification (?:for|of) {_EN_ORDER}))|"
    rf"(?:don't|do not) (?:verify {_EN_ORDER}|ask (?:me )?for {_EN_NUMBER})|"
    rf"i (?:don't|do not) want to verify {_EN_ORDER})(?:,? please)?"
)
_EN_DECLINE = (
    rf"(?:i (?:won't|will not|can't|cannot|would rather not|would prefer not to|prefer not to|"
    rf"don't want to|do not want to)|i'd (?:rather not|prefer not to)) "
    rf"(?:share|send|provide|give) (?:you )?{_EN_NUMBER}"
)

_COMMANDS = (
    ("en", r"(?:no,? )?", _EN_STOP, _EN_DECLINE),
    ("si", r"(?:නැහැ,? )?",
     r"(?:කරුණාකර )?(?:මගේ ඇණවුම (?:තහවුරු කිරීම නවත්වන්න|තහවුරු කරන්න එපා)|"
     r"මගේ (?:ජංගම )?දුරකථන අංකය අහන්න එපා)",
     r"(?:මම )?මගේ (?:(?:ජංගම )?දුරකථන අංකය|ෆෝන් නම්බර් එක) (?:දෙන්නේ නැහැ|දෙන්න කැමති නැහැ|දෙන්න බැහැ)"),
    ("si-Latn", r"(?:(?:na|naha),? )?",
     r"(?:please )?(?:mage order eka verify (?:karana eka nawaththanna|karanna epa)|"
     r"phone verification eka nawaththanna|mage (?:mobile|phone) number eka ahanna epa)",
     r"(?:mage )?(?:mobile|phone) number eka denna (?:ba|bae|baha|kamathi na)"),
    ("ta", r"(?:இல்லை,? )?",
     r"(?:தயவுசெய்து )?(?:என் ஆர்டரைச் (?:சரிபார்ப்பதை நிறுத்துங்கள்|சரிபார்க்க வேண்டாம்)|"
     r"என் (?:மொபைல்|தொலைபேசி) எண்ணைக் கேட்க வேண்டாம்)",
     r"என் (?:மொபைல்|தொலைபேசி) (?:எண்ணைத் தர|எண்ணைக் கொடுக்க) (?:விரும்பவில்லை|முடியாது)|"
     r"என் மொபைல் எண்ணைப் பகிர விரும்பவில்லை"),
)

_RULES = tuple((locale, re.compile(
    rf"{heading}(?:(?:{stop})(?:[.;,] (?:{decline}))?|(?:{decline}))[.!]?", re.I,
)) for locale, heading, stop, decline in _COMMANDS)

_TEXT = {
    "stopped": {
        "en": "I stopped the phone check. I haven’t cancelled or changed any order.",
        "si": "දුරකථන අංකයෙන් තහවුරු කිරීම නැවැත්තුවා. කිසිම ඇණවුමක් අවලංගු කළේවත් වෙනස් කළේවත් නැහැ.",
        "si-Latn": "Phone number eken thahawuru karana eka nawaththuwa. Kisima order ekak cancel kale wath wenas kale wath na.",
        "ta": "தொலைபேசி எண் சரிபார்ப்பை நிறுத்திவிட்டேன். எந்த ஆர்டரும் ரத்து செய்யப்படவோ மாற்றப்படவோ இல்லை.",
    },
    "protected": {
        "en": "I left the current steps unchanged. You don’t have to share a phone number here.",
        "si": "දැනට තියෙන පියවර වෙනස් කළේ නැහැ. ඔයාගේ දුරකථන අංකය මෙතැන දෙන්න ඕනෑ නැහැ.",
        "si-Latn": "Danata thiyena steps wenas kale na. Oyata phone number eka methana denna one na.",
        "ta": "தற்போதைய படிகளை மாற்றவில்லை. உங்கள் தொலைபேசி எண்ணை இங்கே தர வேண்டியதில்லை.",
    },
    "changed": {
        "en": "I couldn’t confirm this was still the same phone check. I didn’t stop it or change any order. If you still want to stop it, tell me again.",
        "si": "මේක තවමත් ඒ දුරකථන තහවුරු කිරීමමද කියලා හඳුනාගන්න බැරි වුණා. මම ඒක නැවැත්තුවේවත් ඇණවුමක් වෙනස් කළේවත් නැහැ. නවත්වන්න තවමත් ඕනෑ නම් ආයෙත් කියන්න.",
        "si-Latn": "Me thiyenne e phone check ekamada kiyala mata thahawuru karaganna bari una. Mama eka nawaththuwe na, order ekak wenas kaleth na. Nawaththanna thawamath ona nam ayeth kiyanna.",
        "ta": "இது அதே தொலைபேசி எண் சரிபார்ப்புதானா என்பதை உறுதிப்படுத்த முடியவில்லை. நான் அதை நிறுத்தவோ எந்த ஆர்டரையும் மாற்றவோ இல்லை. இன்னும் நிறுத்த விரும்பினால் மீண்டும் சொல்லுங்கள்.",
    },
    "stale": {
        "en": "That phone check is no longer current. I haven’t changed any order.",
        "si": "ඒ දුරකථන අංක තහවුරු කිරීම දැන් ක්‍රියාත්මක නැහැ. කිසිම ඇණවුමක් වෙනස් කළේ නැහැ.",
        "si-Latn": "E phone check eka dan active na. Kisima order ekak wenas kale na.",
        "ta": "அந்தத் தொலைபேசி எண் சரிபார்ப்பு இப்போது நடப்பில் இல்லை. எந்த ஆர்டரையும் மாற்றவில்லை.",
    },
}


def pending_phone_opt_out_locale(message):
    text = " ".join(unicodedata.normalize("NFC", message).replace("’", "'").split())
    if len(text) > 220:
        return None
    return next((locale for locale, rule in _RULES if rule.fullmatch(text)), None)


def pending_phone_opt_out_text(kind, locale):
    return _TEXT[kind][locale]
