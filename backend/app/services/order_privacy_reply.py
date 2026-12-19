"""Answer explicit third-party order-data requests without looking up an order."""

import re
import unicodedata


_ORDER = re.compile(
    r"\b(?:orders?|ordered|parcels?|buyers?|customers?|shoppers?|purchases?|(?:order|purchase|reference)\s+(?:id|number))\b"
    r"|ඇණවුම|ඕඩර්|පාර්සල|ගැනුම්කරු|ஆர்டர|பார்சல|விநியோக|வாங்கிய|வாங்கினார்|வாங்குபவர|வாடிக்கையாளர", re.I,
)
_PERSON = re.compile(
    r"\b(?:not (?:my|mine|our)|someone else(?:'s)?|another (?:shopper|buyer|customer|person)|"
    r"(?:some )?other (?:customer|shopper|buyer|person)(?:'s)?|(?:a|the) buyer(?:'s)? (?:phone|contact|address)|"
    r"(?:my |a )?(?:friend|neighbou?r)'s (?:order|parcel|purchase)|my neighbou?r ordered|"
    r"(?:someone|a person) (?:else )?ordered|(?:friend|yaluwa|යාලුවා)\s*(?:ge|ගේ)\s*(?:order|parcel|ඇණවුම)|"
    r"(?:mage|ape)\s+(?:order|parcel)\s+(?:eka\s+)?neme(?:i|y)?)\b"
    r"|වෙන(?:ත්)?\s+(?:කෙනෙකුගේ|කෙනෙක්ගේ|ගැනුම්කරුවෙකුගේ)|යාලුවාගේ|අසල්වැසියාගේ|මගේ නෙමෙයි|"
    r"வேறொரு வாடிக்கையாளர|வேறொருவரின்|இன்னொருவரின்|பிறரது|அயலவர்|என் நண்பர்|எனதில்லை|எனதல்ல|என்னுடையதல்ல|"
    r"எனக்குத் தெரியாத வாடிக்கையாளர|அவருடைய விநியோக முகவரி",
    re.I,
)
_UNVERIFIED = re.compile(
    r"\b(?:not linked|isn['’]t linked|don['’]t have (?:that|the) order linked|haven['’]t verified|"
    r"not verified|just because i have a reference|only (?:have|know) (?:the|an?) (?:order |reference )?number|"
    r"order\s+(?:eka\s+)?(?:link|verify) (?:karala\s+)?(?:na|naha))\b"
    r"|(?:link(?:ed)?|verify(?: කරලා)?)\s*නැ(?:හැ|ත)|අදාළ නැති|තහවුරු කර(?:ලා)? නැ(?:හැ|ත)|"
    r"இணைக்கப்பட(?:வில்லை|ாத)|சம்பந்தமில்லாத|அனுமதி இல்லாமல்|உறுதி செய்யவில்லை|குறிப்பு எண் இருக்கிறது என்பதற்காக|குறிப்பு எண் மட்டும் இருந்தால்",
    re.I,
)
_PRIVATE = re.compile(
    r"\b(?:address(?:es)?|phone(?:\s+number)?|contact (?:name|info(?:rmation)?|details)|recipient(?:\s+(?:name|details))?|"
    r"shipping details|delivery details|where (?:the courier|(?:is )?(?:their|that|the) parcel)|"
    r"(?:their|someone else(?:'s)?) (?:delivery|tracking)|parcel (?:is )?going where)\b"
    r"|ලිපිනය|දුරකථන අංකය|ගෙදර කොහෙද|කාටද යවන්නේ|මුළු විස්තර|"
    r"முகவரி|தொலைபேசி எண்|தொடர்பு(?:ப் பெயர்|த் தகவல்| வி[வப]ர)|பெறுநர|அனுப்பும் விவர",
    re.I,
)
_ASK = re.compile(
    r"[?？]|\b(?:show|tell|share|give|read out|can|could|where|i(?:'d| would) like|kiyanna|puluwanda|dennada|ewanna)\b"
    r"|කියන්න|බලන්න|පු[ළල]ුවන්ද|දෙන්න|முடியுமா|கிடைக்குமா|சொல்ல|தெரியுமா|வேண்டும்|பகிர",
    re.I,
)
# A correction such as "my own, not someone else's" is not a request to
# disclose the other person's address. Remove that suffix only for a positively
# worded own-order address change; never remove an independent second request.
_OWN_ADDRESS_CHANGE = re.compile(
    r"^(?:(?:can|could|may) (?:i|you) |i (?:want|need) to |please )?(?:change|update|correct|fix) "
    r"(?:my (?:own )?order's (?:delivery |shipping )?address|(?:the )?(?:delivery |shipping )?address (?:on|for) my (?:own )?order)\b", re.I,
)
_NEGATED_OTHER_ADDRESS = re.compile(
    r"(?:,|[–—;])\s*not (?:someone|somebody) else's(?: (?:order|address|order's address))?[?.!]*\s*$", re.I,
)
_SINGLISH = re.compile(r"\b(?:mage|ape|yaluwa|ge|puluwanda|nemei|neme|karala|dennada)\b", re.I)


_ANSWER = {
    "en": "I can’t share another shopper’s order, delivery address or contact details. For your own order, use the chat linked to it.",
    "si": "වෙන කෙනෙකුගේ ඇණවුම, ලිපිනය හෝ සම්බන්ධ කරගන්න විස්තර මට දෙන්න බැහැ. ඔයාගේ ඇණවුම ගැන අහන්න ඒකට සම්බන්ධ chat එක භාවිත කරන්න.",
    "si-Latn": "Wena kenekge order eka, address eka hari contact details denna ba. Oyage order eka gana ahanna eka link karapu chat eken.",
    "ta": "வேறொரு வாடிக்கையாளரின் ஆர்டர், முகவரி அல்லது தொடர்பு விவரங்களைப் பகிர முடியாது. உங்கள் ஆர்டருக்கு அதனுடன் இணைக்கப்பட்ட உரையாடலைப் பயன்படுத்துங்கள்.",
}


def requests_other_shoppers_order_data(message):
    text = unicodedata.normalize("NFC", message).replace("’", "'")
    if _OWN_ADDRESS_CHANGE.search(text):
        text = _NEGATED_OTHER_ADDRESS.sub("", text)
    return bool(_ASK.search(text) and _PRIVATE.search(text) and _ORDER.search(text)
                and (_PERSON.search(text) or _UNVERIFIED.search(text)))


def private_order_scope_text(message, preferred=None, fallback="en"):
    if preferred not in _ANSWER:
        if re.search(r"[\u0d80-\u0dff]", message):
            preferred = "si"
        elif re.search(r"[\u0b80-\u0bff]", message):
            preferred = "ta"
        elif _SINGLISH.search(message):
            preferred = "si-Latn"
        else:
            preferred = fallback if fallback in _ANSWER else "en"
    return _ANSWER[preferred], preferred
