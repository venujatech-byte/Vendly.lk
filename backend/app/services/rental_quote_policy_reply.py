"""Read whether a published rental quote alone holds a unit; never reserve it."""
import re
import unicodedata


_DASHES = str.maketrans("’‐‑‒–—", "'-----")
_ARTICLE = r"(?:a|an|the)"
_EN_QUOTE = r"(?:rental|hire) (?:price )?(?:quote|quotation|estimate)"
_EN_UNIT = r"(?:a|an|the|any) (?:rental )?(?:unit|item)"
_EN_HOLD = rf"(?:(?:hold|reserve) {_EN_UNIT}|put {_EN_UNIT} on hold)"
_SL_CONFIRM = r"(?:shop eken|seller|kaden) confirm karanna (?:one ?da|ona ?da|oneda)"
_ASKS = [(locale, re.compile(pattern), implicit) for locale, pattern, implicit in (
    ("en", rf"(?:does|would) (?:receiving )?{_ARTICLE} (?:emailed |written )?{_EN_QUOTE}"
     rf"(?: alone| by itself| on its own| automatically)? {_EN_HOLD}"
     r"(?: for (?:a|an|one) (?:hour|day))?"
     r"(?:,? or (?:does the seller need to confirm (?:it|the rental)|is seller confirmation required))?", False),
    ("si-Latn", r"(?:rental|rent|hire) (?:quote|quotation) eka (?:labunama|aawama|awama|laba gaththama)"
     r" (?:rental )?(?:unit|item) eka (?:automatically )?(?:hold|reserve) wenawa ?da"
     rf"(?:,? {_SL_CONFIRM})?", False),
    ("si-Latn", r"(?:(?:ganang|ganan|gana) )?(?:quote|quotation) ekak (?:awe|awa|labuna)[,.] "
     r"(?:(?:mame|mama|mage|me) )?unit eka (?:already |dan )?hold ?da hithanna puluwan ?da", True),
    ("si", r"(?:කුලී|කුලියට දෙන|rental) (?:quote|quotation|මිල ඇස්තමේන්තුව)(?: එකක්)? "
     r"(?:ලැබුණාම|ලැබුනාම|ලැබුණොත්|ආවම) (?:භාණ්ඩය|unit එක) (?:ඉබේම )?වෙන් (?:වෙනවද|වෙයිද)"
     r"(?:,? (?:නැත්නම් |නැතිනම් )?(?:කඩෙන්|විකුණුම්කරුගෙන්) තහවුරු කරන්න (?:ඕනෙද|ඕනද|අවශ්‍යද))?", False),
    ("ta", r"(?:வாடகைக்கான|வாடகை) (?:விலை மதிப்பீடு|quotation|quote) (?:வந்தாலே|வந்ததும்|கிடைத்தாலே)"
     r" பொருள் (?:தானாக )?(?:ஒதுக்கப்படுமா|முன்பதிவு ஆகுமா)"
     r"(?:,? (?:அல்லது )?கடையின் உறுதிப்படுத்தல் வேண்டுமா)?", False),
)]

# Both necessary policy facts must be published together or in two directly
# adjacent sentences. Read no order, quote identifier, amount or actual hold.
_SELLER_QUOTE = (
    r"(?:for rentals?,? )?(?:an? |the )?(?:(?:rental|hire) )?(?:price )?"
    r"(?:quote|quotation|estimate)(?: for (?:an? )?(?:rental|hire))?"
)
_SELLER_NO_HOLD = (
    rf"{_SELLER_QUOTE} (?:does not|doesn't|cannot) (?:by itself )?(?:hold|reserve) "
    r"(?:an? |the |any )?(?:rental )?(?:unit|item)"
)
_CONFIRM_BOOKING = r"(?:the )?(?:seller|shop) confirms? (?:the booking|the rental|the reservation)"
_CONFIRM_REQUIRED = (
    r"(?:confirmation from the (?:seller|shop)|(?:seller|shop) confirmation) is required"
    r"|the (?:seller|shop) must (?:explicitly )?confirm (?:the booking|the rental|the reservation)(?: first)?"
)
_SAME_CLAUSE = re.compile(rf"{_SELLER_NO_HOLD}(?:[;,] (?:{_CONFIRM_REQUIRED})| unless {_CONFIRM_BOOKING})")
_NO_HOLD = re.compile(_SELLER_NO_HOLD)
_CONFIRMATION = re.compile(_CONFIRM_REQUIRED)
_RENTAL = re.compile(r"\b(?:rentals?|hire|renting)\b")
_OTHER_SCOPE = re.compile(
    r"\b(?:non[ -]rental|retail|wholesale|purchases?|sales?) (?:items?|orders?|quotes?|quotations?|reservations?|holds?|terms?|only)\b"
)
_QUOTE_MENTION = re.compile(r"\b(?:quote[ds]?|quoting|quotations?|estimate[ds]?)\b")
_RESERVATION_MENTION = re.compile(
    r"\b(?:reserv\w*|holds?|held|holdings?|book\w*|confirmation|confirm\w*|guarantee\w*|block\w*|sets? aside)\b"
)
# A whole, unqualified rental billing-unit sentence can use “block” as a
# unit of time. No other use of the word is excluded from the conflict check.
_BILLING_UNIT_BLOCK = re.compile(
    r"(?P<subject>(?:[\w'-]+ ){0,8})(?:rental|hire) "
    r"is (?:quoted|priced|billed) per calendar day, not per (?:a )?24-hour blocks?"
)
_ATTACHED = re.compile(
    r"^(?:but|however|unless|if|only|provided|subject to|except|exceptions?|restrictions?|"
    r"this (?:rule|policy|only|applies|does not apply)|these (?:terms|rules|conditions)|the (?:rule|policy|above)|(?:no|not) on|(?:a|the|your) (?:reservation|hold) (?:is|will)|it (?:is|will be) (?:held|reserved))\b"
)
_OLD_OR_LIMITED = re.compile(
    r"^(?:(?:old|previous|expired|archived) (?:policy|terms|rules?)|only (?:for|during)|"
    r"for reservations (?:made|placed) (?:before|after)|(?:limited|special) offer)\b"
)
_COPY = {
    "en": ("The seller says a rental quote alone does not hold a unit. Seller confirmation is required for a reservation.",
           "I can’t confirm from the seller’s published terms whether a rental quote puts a unit on hold.",
           "If you mean a rental: "),
    "si": ("කඩේ කියන විදිහට, කුලී ගාණක් කිව්ව පමණින් භාණ්ඩයක් වෙන් වෙන්නේ නැහැ. වෙන් කිරීම කඩෙන් තහවුරු කරන්න ඕනේ.",
           "කුලී ගාණක් කිව්වම භාණ්ඩයක් වෙන් වෙනවද කියලා කඩේ පළ කරලා තියෙන විස්තරවලින් තහවුරු කරන්න බැහැ.",
           "කුලියට ගන්න එක ගැන නම්: "),
    "si-Latn": ("Rental quote ekak awata witharak unit eka hold wenne na. Reservation eka shop eken confirm karanna one kiyala shop eke dala thiyenawa.",
               "Quote ekak labunama rental unit eka hold wenawada kiyala shop eke dala thiyena terms walin confirm karanna ba.",
               "Rental ekak gana nam: "),
    "ta": ("கடை வெளியிட்ட விதிப்படி, வாடகை விலை மதிப்பீடு மட்டும் பொருளை ஒதுக்காது. ஒதுக்கீட்டைக் கடை உறுதிசெய்ய வேண்டும்.",
           "வாடகை விலை மதிப்பீட்டால் பொருள் ஒதுக்கப்படுமா என்பதை கடையின் வெளியிடப்பட்ட விதிகளிலிருந்து உறுதிப்படுத்த முடியவில்லை.",
           "வாடகையைப் பற்றிக் கேட்டால்: "),
}


def _text(value):
    return " ".join(unicodedata.normalize("NFC", value).translate(_DASHES).casefold().split())


def rental_quote_hold_question(message):
    """A whole question about policy implications, not a specific reservation."""
    if not isinstance(message, str) or len(message) > 200:
        return None
    text = _text(message).rstrip(" .!?？")
    for locale, pattern, implicit in _ASKS:
        if pattern.fullmatch(text):
            return locale, implicit
    return None


def _published_rule(faq):
    if not isinstance(faq, str) or len(faq) > 4000:
        return False, False
    lines = [_text(line).rstrip(" .!?") for line in re.split(r"(?<=[.!?。])\s+|[\r\n]+", faq) if line.strip()]
    rental_context = bool(_RENTAL.search(_text(faq)))
    rental_only = rental_context and not _OTHER_SCOPE.search(_text(faq))
    supported = ambiguous = False
    index = 0
    while index < len(lines):
        line = lines[index]
        after = index + 1
        complete = bool(_SAME_CLAUSE.fullmatch(line))
        if (not complete and _NO_HOLD.fullmatch(line) and after < len(lines)
                and _CONFIRMATION.fullmatch(lines[after])):
            complete = True
            after += 1
        if complete:
            nearby = lines[max(0, index - 2):after + 2]
            scoped = bool(_RENTAL.search(line) or rental_only and any(_RENTAL.search(item) for item in nearby))
            conditional = bool((index and _OLD_OR_LIMITED.search(lines[index - 1]))
                               or (after < len(lines) and _ATTACHED.search(lines[after])))
            supported |= scoped and not conditional
            ambiguous |= not scoped or conditional
        elif _QUOTE_MENTION.search(line) and _RESERVATION_MENTION.search(line):
            # An alternate, contradictory or unparseable holding rule cannot
            # be omitted just because another sentence matched the grammar.
            billing = _BILLING_UNIT_BLOCK.fullmatch(line)
            if not billing or _RESERVATION_MENTION.search(billing["subject"]):
                ambiguous = True
        index = after
    return rental_context, supported and not ambiguous


def public_rental_quote_reply(faq, *, implicit, locale):
    scoped, supported = _published_rule(faq)
    if implicit and not scoped:
        return None
    known, unknown, prefix = _COPY.get(locale, _COPY["en"])
    return (prefix if implicit else "") + (known if supported else unknown)
