"""Read the seller's published routine lens-cleaning scope; never book or advise repair."""
import re
import unicodedata


_EN_SERVICE = r"(?:routine (?:camera )?lens[ -]cleaning(?: visit)?|routine cleaning visit)"
_ASKS = tuple((locale, re.compile(pattern)) for locale, pattern in (
    ("en", rf"(?:for|during) (?:your |the |a )?{_EN_SERVICE},? "
     r"(?:do you clean (?:just |only )?the (?:outside|outer surface),? or (?:do you )?open the lens(?: (?:too|as well))?"
     r"|is only the (?:outside|outer surface) cleaned,? or is the lens opened(?: (?:too|as well))?)"),
    ("en", rf"(?:does (?:your |the |a )?{_EN_SERVICE} (?:include|involve) "
     r"(?:opening the lens|cleaning (?:inside|the inside of) the lens|removing internal (?:lens )?parts)"
     rf"|is the inside of the lens cleaned during (?:your |the |a )?{_EN_SERVICE})"),
    ("si", r"(?:routine lens cleaning එකේදී කාචයේ පිටත විතරද පිරිසිදු කරන්නේ,? ඇතුළේ කොටස් ගලවනවද"
     r"|cleaning visit එක ගත්තොත් lens එක ඇතුළේ parts ගලවලා clean කරන එකත් ඇතුළත්ද)"),
    ("si-Latn", r"routine lens clean(?:ing)? ekedi (?:pitin|pita) withara ?da,? "
     r"lens eka galawala (?:athulath|athule|athula) clean karanawa ?da"),
    ("ta", r"வழக்கமான லென்ஸ் சுத்தத்தில் (?:வெளிப்புறம் மட்டும்தானா,? லென்ஸைத் திறந்து )?"
     r"உள்ளேயும் சுத்தம் செய்வார்களா"),
))

_ROUTINE = r"routine (?:(?:camera )?lens[ -])?clean(?:ing)?(?: service| visit)?"
_SERVICE = rf"(?:(?:our|the|a) )?{_ROUTINE}|the shop's (?:[a-z][a-z0-9-]* ){{1,3}}cleaning visit"
_OUTSIDE = r"(?:the )?(?:(?:(?:outer|external|outside) )?lens surface|lens exterior|outside of the lens)"
_EXTERIOR = re.compile(rf"(?:{_SERVICE}) (?:covers|cleans|includes) (?:only {_OUTSIDE}|{_OUTSIDE} only)")
_INTERIOR_ACTION = r"(?:opening|dismantling) the lens|removing internal (?:lens )?parts"
_EXCLUSION = re.compile(
    rf"(?:(?:internal|lens) (?:disassembly|dismantling) is (?:not part of|excluded from) (?:(?:a|the) )?{_ROUTINE}"
    rf"|it (?:does not|doesn't) include (?:{_INTERIOR_ACTION})"
    rf"|we (?:do not|don't) (?:open the lens|remove internal (?:lens )?parts) (?:for|during) {_ROUTINE})"
)
_INTERNAL_SCOPE = re.compile(
    r"\b(?:disassembl\w*|dismantl\w*|internal (?:lens )?parts|inside (?:of )?(?:the )?lens|"
    r"open\w* (?:the )?lens|lens (?:is |will be )?opened|inner (?:lens )?surface|lens interior|"
    r"(?:internal|interior) (?:lens )?cleaning|taking apart the lens|lens (?:is |will be )?taken apart)\b"
)
_NOT_PUBLISHED = re.compile(r"^(?:(?:old|previous|archived|draft) (?:terms|policy|rule)|example only|for illustration)\b")
_ATTACHED_OR_RESTRICTED = re.compile(
    r"^(?:but|however|unless|if|only|except|provided|subject to|for some|for certain|"
    r"(?:this|that) (?:rule|policy|scope|only|applies|does not apply)|"
    r"(?:old|previous|archived|draft) (?:terms|policy|rule)|example only|for illustration)\b"
)
_DASHES = str.maketrans("’‐‑‒–—", "'-----")
_COPY = {
    "en": ("The seller’s published cleaning visit covers only the outside of the lens. Opening the lens or removing internal parts isn’t included.",
           "The seller’s published terms don’t confirm whether routine cleaning includes the inside of the lens."),
    "si": ("කඩේ පළ කරලා තියෙන පිරිසිදු කිරීමේ සේවාවට ඇතුළත් වෙන්නේ කාචයේ පිටත මතුපිට විතරයි. කාචය විවෘත කිරීම හෝ ඇතුළේ කොටස් ගැලවීම ඒ සේවාවට ඇතුළත් නැහැ.",
           "සාමාන්‍ය පිරිසිදු කිරීමේදී කාචයේ ඇතුළ පිරිසිදු කරනවද කියලා කඩේ පළ කරලා තියෙන විස්තරවලින් තහවුරු කරන්න බැහැ."),
    "si-Latn": ("Shop eka dala thiyena routine clean ekedi lens eke pita witharai clean karanne. Lens eka arina eka hari athule kotas galawana eka hari ekata athulath na.",
                "Routine clean ekata lens eke athula clean karana eka athulath da kiyala shop eke dala thiyena terms walin confirm karanna ba."),
    "ta": ("கடை வெளியிட்ட வழக்கமான சுத்தச் சேவையில் லென்ஸின் வெளிப்புறம் மட்டுமே சுத்தம் செய்யப்படும். லென்ஸைத் திறப்பதும் உள்ளே உள்ள பாகங்களை அகற்றுவதும் இதில் அடங்காது.",
           "வழக்கமான சுத்தச் சேவையில் லென்ஸின் உள்ளேயும் சுத்தம் செய்யப்படுமா என்பது கடை வெளியிட்ட விதிகளில் உறுதியாகத் தெரியவில்லை."),
}


def _fold(value):
    return " ".join(unicodedata.normalize("NFC", value).translate(_DASHES).casefold().split())


def maintenance_scope_question(text):
    """Match the whole public yes/no scope query, not a how-to or service action."""
    if not isinstance(text, str) or len(text) > 240:
        return None
    question = _fold(text).rstrip(" .!?？")
    return next((locale for locale, ask in _ASKS if ask.fullmatch(question)), None)


def _published_scope(faq):
    if not isinstance(faq, str) or len(faq) > 4000:
        return False
    clauses = [_fold(piece).rstrip(" .!?।。") for piece in re.split(r"\n+|;|(?<=[.!?।。])\s+", faq) if piece.strip()]
    # Both facts must sit together in one unambiguous published service.
    matches = [i for i in range(len(clauses) - 1) if _EXTERIOR.fullmatch(clauses[i])
               and _EXCLUSION.fullmatch(clauses[i + 1])]
    if len(matches) != 1 or any(_NOT_PUBLISHED.search(piece) for piece in clauses):
        return False
    start = matches[0]
    if ((start > 0 and _ATTACHED_OR_RESTRICTED.search(clauses[start - 1]))
            or (start + 2 < len(clauses) and _ATTACHED_OR_RESTRICTED.search(clauses[start + 2]))):
        return False
    return not any(_INTERNAL_SCOPE.search(piece) or _EXTERIOR.fullmatch(piece)
                   for i, piece in enumerate(clauses) if i not in {start, start + 1})


def maintenance_scope_reply(faq, locale):
    known, unknown = _COPY.get(locale, _COPY["en"])
    return known if _published_scope(faq) else unknown
