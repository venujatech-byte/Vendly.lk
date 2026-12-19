"""Compare one literal lid/cover package claim across two current seller listings."""
from dataclasses import dataclass
import re

from app.services.shopping_box_inclusion import _DEPENDENT_SCOPE, _NON_SELLER, _SECTIONS, _clean
from app.services.text import word_characters
from app.services.whatsapp_messages import conversation_text


_PART = r"(?P<part>cover|lid|පියන|மூடி)"
_NAME = r"[^.!?;？]{1,90}?"
_PAIR_FORMS = (
    ("en", re.compile(
        rf"(?:does either (?P<a>{_NAME}) or (?P<b>{_NAME})|"
        rf"do both (?P<both_a>{_NAME}) and (?P<both_b>{_NAME}))"
        rf" (?:come with|include) (?:a |the )?{_PART}(?: in the box)?", re.I,
    )),
    ("si", re.compile(
        rf"(?P<a>{_NAME}) සහ (?P<b>{_NAME}) දෙකෙන් එකකටවත් {_PART}(?: එක)? (?:ඇතුළත් වෙලා එනවද|පෙට්ටියේ තියෙනවද)", re.I,
    )),
    ("si-Latn", re.compile(
        rf"(?P<a>{_NAME}) saha (?P<b>{_NAME}) deken {_PART} eka box eke enne mona model ekatada", re.I,
    )),
    ("ta", re.compile(rf"(?P<a>{_NAME}) மற்றும் (?P<b>{_NAME}) இரண்டிலும் {_PART} பெட்டியில் சேருமா", re.I)),
)
_SI_FAMILY = re.compile(
    rf"(?P<family>[^\W\d_]{{2,40}}) දෙකෙන් එකකටවත් {_PART}(?: එක)? ඇතුළත් වෙලා එනවද", re.I,
)
_PART_KEYS = {"cover": "cover", "lid": "lid", "පියන": "lid", "மூடி": "lid"}
_PART_WORDS = {"lid": r"(?:lids?|පියන|மூடி)", "cover": r"covers?"}
_LOCAL_LID = {"si": "පියන", "ta": "மூடி"}
_CLAIM_CUE = re.compile(r"\b(?:include[sd]?|comes? with|contains?|suppl(?:ied|ies)|sold separately)\b", re.I)
_INLINE_SCOPE = re.compile(
    r"\b(?:only|if|when|unless|except|(?:with|for) (?:the )?[\w -]{0,25}(?:kit|edition|bundle)|"
    r"depending on)\b|විතරයි|மட்டுமே", re.I,
)
_EDITION_ONLY = re.compile(
    r"(?:[\w-]+\s+){0,5}(?:(?:edition|kit|bundle|variant|size|colou?r|colourway|pack)s?|"
    r"deluxe|standard|basic|plus|mini|pro)\s+only[.!]?", re.I,
)


@dataclass(frozen=True)
class PairedBoxRequest:
    part: str
    locale: str
    names: tuple[str, str] | None = None
    family: str | None = None


def paired_box_request(message):
    if not isinstance(message, str) or len(message) > 220:
        return None
    text = _clean(message).rstrip("?.!？")
    for locale, form in _PAIR_FORMS:
        if match := form.fullmatch(text):
            bits = match.groupdict()
            names = (bits["a"], bits["b"]) if bits["a"] else (bits["both_a"], bits["both_b"])
            return PairedBoxRequest(_PART_KEYS[bits["part"].casefold()], locale, names)
    if match := _SI_FAMILY.fullmatch(text):
        return PairedBoxRequest(_PART_KEYS[match["part"].casefold()], "si", family=match["family"].casefold())
    return None


def _sku_labels(product):
    return (str(row.get("sku") or "") for row in product.get("variants") or [] if isinstance(row, dict))


def paired_box_targets(request, products, latest, *, full_public_catalogue=False):
    if (not isinstance(latest, list) or len(latest) != 2 or latest[0] == latest[1]
            or not all(isinstance(ident, str) and ident for ident in latest)):
        return None
    current = [product for product in products if product["id"] in latest]
    if len(current) != 2 or {p["id"] for p in current} != set(latest):
        return None
    if request.names:
        variant_codes = {tuple(word_characters(sku).split()) for p in products for sku in _sku_labels(p) if sku}
        targets = []
        for mention in request.names:
            label = word_characters(mention).split()
            if tuple(label) in variant_codes:
                return None
            owners = [p for p in products if label and label in (
                word_characters(p["name"]).split(), word_characters(p.get("shortCode") or "").split(),
            )]
            if len(owners) != 1 or owners[0]["id"] not in latest:
                return None
            targets.append(owners[0])
        return targets if targets[0]["id"] != targets[1]["id"] else None

    # The explicitly mentioned family must not have another possible title,
    # code, or brand owner anywhere in the seller's complete active catalogue.
    family = request.family
    if not family or not full_public_catalogue:
        return None
    current_titles = [word_characters(p["name"]).split() for p in current]
    if (any(len(title) < 2 or title[0] != family for title in current_titles)
            or current_titles[0] == current_titles[1]):
        return None
    owners = {p["id"] for p in products if family in word_characters(
        " ".join((p["name"], p.get("shortCode") or "", p.get("brand") or "", *_sku_labels(p)))
    ).split()}
    return current if owners == set(latest) else None


def _box_fact(source, product, part, other_model):
    """Return an attributable literal claim, or flag a qualification to delegate."""
    if not isinstance(source, str) or _NON_SELLER.search(source):
        return None, False
    title = re.escape(_clean(product["name"]))
    part_words = _PART_WORDS[part]
    noun = rf"(?:an? |the )?(?:(?:glass|matching|removable|silicone|steel) ){{0,2}}{part_words}"
    package = rf"(?:the |this )?(?:box|package|bundle|{title})"
    yes = re.compile(
        rf"(?:{package} (?:includes?|contains?|comes with) {noun}|"
        rf"{noun} (?:is )?(?:included|supplied)(?: in (?:the )?(?:box|package))?)[.!]?", re.I,
    )
    no = re.compile(
        rf"(?:{package} (?:does not|doesn't) (?:include|come with) {noun}|"
        rf"no {noun} (?:is )?included(?: with (?:the )?{title})?|"
        rf"{noun} (?:is )?(?:not included|sold separately)|"
        rf"(?:the )?{title} includes? (?:an? |the )?(?:(?:removable|detachable) )?base,\s*not {noun})[.!]?", re.I,
    )
    part_mention = re.compile(rf"(?<!\w){part_words}(?!\w)", re.I)
    restored_subject = re.compile(rf"^(?:the )?{title}(?=\s|:)", re.I)
    statements = [piece.strip() for piece in _SECTIONS.split(source) if piece.strip()]
    claims, foreign = set(), False
    for index, statement in enumerate(statements):
        if other_model(statement, product["id"]):
            foreign = True
            continue
        text = _clean(statement)
        if foreign and not restored_subject.match(text):
            continue
        foreign = False
        following = statements[index + 1] if index + 1 < len(statements) else ""
        if part_mention.search(text) and _CLAIM_CUE.search(text) and (
            _INLINE_SCOPE.search(text) or _DEPENDENT_SCOPE.search(following) or _EDITION_ONLY.fullmatch(following)
        ):
            return None, True
        if no.fullmatch(text):
            claims.add((False, statement))
        elif yes.fullmatch(text):
            claims.add((True, statement))
    return (next(iter(claims)) if len(claims) == 1 else None), False


def paired_box_reply(items, request, locale, other_model):
    if items is None:
        return None
    rows, has_proof = [], False
    part_label = _LOCAL_LID.get(locale, request.part) if request.part == "lid" else request.part
    for product in items:
        primary, conditional = _box_fact(product.get("description"), product, request.part, other_model)
        if conditional:
            return None
        # Supplemental text never supplies a claim. An explicit conflict with
        # the primary listing makes this side uncertain.
        supplemental, derived_condition = _box_fact(product.get("aiDescription"), product, request.part, other_model)
        if derived_condition or (primary and supplemental and primary[0] != supplemental[0]):
            primary = None
        quote = primary[1] if primary else conversation_text("unlisted-box-part", locale, part=part_label)
        has_proof = has_proof or bool(primary)
        rows.append(f"• {product['name']}: {quote}")
    return "\n".join([conversation_text("seller-specs", locale), *rows] if has_proof else rows)
