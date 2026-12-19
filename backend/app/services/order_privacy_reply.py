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


# Match a single positive read with the other person's possessive attached to
# the actual topic. A relative or friend merely relaying an own receipt is not its owner.
_EN_OTHER_HOLDER = r"my (?:friend|sister|brother|sibling|mother|mum|mom|father|dad|wife|husband|spouse)'s"
_EN_OTHER_ORDER = rf"{_EN_OTHER_HOLDER} order"
_EN_RECEIPT = r"(?:(?:order |payment |transfer |bank transfer )?receipt|bank slip)"
_EN_ORDER_RECEIPT = rf"(?:the )?{_EN_RECEIPT} for {_EN_OTHER_ORDER}"
_EN_PAYMENT = (
    rf"(?:{_EN_OTHER_HOLDER} (?:{_EN_RECEIPT}(?: for payment)?|(?:bank )?transfer|payment|deposit)"
    rf"|{_EN_ORDER_RECEIPT})"
)
_EN_REVIEW = (
    r"(?:(?:verified|confirmed|checked|reviewed|received|recorded|approved)(?: for payment)?(?: yet)?"
    r"|(?:still )?(?:pending|under review)|being reviewed)"
)
_EN_SELLER_REVIEW = r"(?:verify|verified|confirm|confirmed|check|checked|review|reviewed|receive|received|record|recorded|approve|approved)"
_EN_STATUS = (
    rf"(?:{_EN_OTHER_HOLDER} (?:order status|payment status|receipt status)"
    rf"|the status of {_EN_OTHER_HOLDER} (?:order|payment|receipt)"
    rf"|the (?:review )?status of {_EN_ORDER_RECEIPT})"
)
_SI_OTHER_HOLDER = (r"(?:මගේ )?(?:යාළුවාගේ|යාලුවාගේ|මිතුරාගේ|මිතුරියගේ|අක්කාගේ|අයියාගේ|මල්ලිගේ|නංගිගේ|"
              r"සහෝදරයාගේ|සහෝදරියගේ|අම්මාගේ|අම්මගේ|තාත්තාගේ|තාත්තගේ|සැමියාගේ|බිරිඳගේ)")
_SL_OTHER_HOLDER = r"mage (?:yaluwa|akka|nangi|aiya|ayya|malli|amma|thaththa|taththa|wife|husband|spouse) ?ge"
_TA_OTHER_HOLDER = (r"(?:என்|எனது) (?:நண்பரின்|தோழியின்|தோழனின்|சகோதரியின்|சகோதரரின்|சகோதரனின்|"
              r"அக்காவின்|தங்கையின்|அண்ணனின்|தம்பியின்|அம்மாவின்|அப்பாவின்|தாயின்|தந்தையின்|மனைவியின்|கணவரின்)")

_OTHER_ORDER_READS = tuple(re.compile(rule, re.I) for rule in (
    rf"(?:can|could) you (?:please )?(?:tell me|check) (?:whether|if) "
    rf"(?:(?:the )?seller (?:has )?{_EN_SELLER_REVIEW} {_EN_PAYMENT}|"
    rf"{_EN_PAYMENT} (?:was|has been|is) {_EN_REVIEW})",
    rf"(?:(?:my friend gave me permission to ask|my friend said i could ask)\. )?"
    rf"(?:(?:has|did) (?:the )?seller {_EN_SELLER_REVIEW} {_EN_PAYMENT}(?: yet)?|"
    rf"(?:has|was|is) {_EN_PAYMENT} (?:already )?(?:been )?{_EN_REVIEW})",
    rf"(?:what(?:'s| is)|(?:can|could) you (?:tell me|check)|(?:please )?(?:tell me|show me|check)) "
    rf"{_EN_STATUS}(?: now| please)?|where(?:'s| is) {_EN_OTHER_HOLDER} (?:order|parcel)(?: now)?",
    rf"(?:has|was|is) {_EN_OTHER_HOLDER} (?:order|parcel) (?:already )?(?:been )?"
    rf"(?:shipped|dispatched|delivered|packed|confirmed|arrived)(?: yet)?",
    rf"{_SI_OTHER_HOLDER} (?:ගෙවීම|බැංකු ගෙවීම|ගෙවීම් රිසිට් එක|රිසිට් එක|payment එක) "
    rf"(?:(?:විකුණුම්කරු|කඩෙන්|seller) )?(?:තහවුරු කරලාද|තහවුරු වෙලාද|තහවුරු කළාද|"
    rf"ලැබුණාද|පරීක්ෂා කරලාද)(?: කියලා (?:කියන්න|බලන්න) පුළුවන්ද)?",
    rf"{_SI_OTHER_HOLDER} (?:ඇණවුමේ|ඕඩර් එකේ|order එකේ) (?:දැන් )?(?:තත්ත්වය|status එක) "
    rf"(?:මොකක්ද|කොහොමද|කියන්න පුළුවන්ද)",
    rf"{_SI_OTHER_HOLDER} (?:ඇණවුම|ඕඩර් එක|order එක) (?:දැන් )?(?:එවලාද|බෙදාහැරලාද|තහවුරු කරලාද)",
    rf"{_SL_OTHER_HOLDER} (?:payment eka|deposit eka|(?:bank )?transfer receipt eka|receipt eka|bank slip eka) "
    rf"(?:(?:seller(?: ta)?) )?(?:(?:confirm|verify|check|review|record) (?:karala|wela) ?da|labuna ?da)",
    rf"{_SL_OTHER_HOLDER} order ek(?:a|e) (?:dan )?(?:(?:status eka|thaththwaya) (?:mokakda|kohomada)|koheda)",
    rf"{_SL_OTHER_HOLDER} (?:order|parcel) eka (?:ship|dispatch|deliver|confirm) karala ?da",
    rf"{_TA_OTHER_HOLDER} (?:கட்டணம்|பணம் செலுத்திய ரசீதை|பணம் செலுத்திய ரசீது|கட்டண ரசீது) "
    rf"(?:விற்பனையாளர் )?(?:உறுதிப்படுத்தப்பட்டதா|உறுதிப்படுத்தினாரா|சரிபார்த்தாரா|சரிபார்க்கப்பட்டதா|பெற்றாரா|பதிவு செய்தாரா)",
    rf"{_TA_OTHER_HOLDER} (?:ஆர்டர்|ஆர்டரின்|ஆணை|ஆணையின்) (?:தற்போதைய )?நிலை என்ன",
    rf"{_TA_OTHER_HOLDER} (?:ஆர்டர்|பார்சல்) (?:அனுப்பப்பட்டதா|ஒப்படைக்கப்பட்டதா|வந்து சேர்ந்ததா)",
))


def _asks_about_other_order_topic(text):
    if len(text) > 220:
        return False
    question = " ".join(text.split()).rstrip(" .!?？")
    return any(rule.fullmatch(question) for rule in _OTHER_ORDER_READS)


_ANSWER = {
    "en": "I can’t share another shopper’s order, delivery address or contact details. For your own order, use the chat linked to it.",
    "si": "වෙන කෙනෙකුගේ ඇණවුම, ලිපිනය හෝ සම්බන්ධ කරගන්න විස්තර මට දෙන්න බැහැ. ඔයාගේ ඇණවුම ගැන අහන්න ඒකට සම්බන්ධ chat එක භාවිත කරන්න.",
    "si-Latn": "Wena kenekge order eka, address eka hari contact details denna ba. Oyage order eka gana ahanna eka link karapu chat eken.",
    "ta": "வேறொரு வாடிக்கையாளரின் ஆர்டர், முகவரி அல்லது தொடர்பு விவரங்களைப் பகிர முடியாது. உங்கள் ஆர்டருக்கு அதனுடன் இணைக்கப்பட்ட உரையாடலைப் பயன்படுத்துங்கள்.",
}


def requests_other_shoppers_order_data(message):
    text = unicodedata.normalize("NFC", message).replace("’", "'")
    if _asks_about_other_order_topic(text):
        return True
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
