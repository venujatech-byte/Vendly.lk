"""Conservative same-catalogue spelling equivalence for a read-only buyer enquiry."""
from dataclasses import dataclass
import unicodedata


# These separators may change within a full printed model name. A slash,
# paragraph break, or arbitrary punctuation must not join two references.
_NAME_GAPS = frozenset(" \t\u00a0\u202f-\u2010\u2011")
_MAX_WORDS = 8
_MAX_QUERY_WORDS = 48


@dataclass(frozen=True)
class SplitNameMatch:
    phrase: str
    products: tuple[dict, ...]


def _word_spans(text):
    start = None
    for index, char in enumerate(text):
        # Sinhala and Tamil vowel signs/viramas are part of the product
        # spelling, not separators to strip or transliterate.
        if unicodedata.category(char)[0] in "LMN":
            if start is None:
                start = index
        elif start is not None:
            yield start, index
            start = None
    if start is not None:
        yield start, len(text)


def _has_model_number(text):
    return any("0" <= char <= "9" for char in text)


def _compact(text):
    return unicodedata.normalize("NFC", "".join(char for char in text if char not in _NAME_GAPS).casefold())


def _name_key(value):
    if not isinstance(value, str):
        return None
    text = unicodedata.normalize("NFC", value).strip()
    if len(text) > 160 or not _has_model_number(text):
        return None
    words = list(_word_spans(text))
    if not 1 <= len(words) <= _MAX_WORDS:
        return None
    if words[0][0] != 0 or words[-1][1] != len(text):
        return None
    if any(char not in _NAME_GAPS and unicodedata.category(char)[0] not in "LMN" for char in text):
        return None
    key = _compact(text)
    return key if len(key) >= 8 and any(char.isalpha() for char in key) else None


def split_name_reference(message, products):
    """Return one buyer span and all matching full names from the supplied shop.

    Call only after rejecting an exact match. Multiple separate mentions are
    not a single listing enquiry. A shared compact key stays ambiguous.
    """
    text = unicodedata.normalize("NFC", message)
    if not _has_model_number(text):
        return None
    words = list(_word_spans(text))
    if len(words) > _MAX_QUERY_WORDS:
        return None
    spans = {}
    for first, (start, _) in enumerate(words):
        for index in range(first, min(len(words), first + _MAX_WORDS)):
            current, end = words[index]
            if index > first and any(char not in _NAME_GAPS for char in text[words[index - 1][1]:current]):
                break
            phrase = text[start:end]
            if _has_model_number(phrase):
                spans.setdefault(_compact(phrase), []).append((start, end))
    matches = {}
    for product in products:
        key = _name_key(product.get("name"))
        if key in spans:
            for span in spans[key]:
                matches.setdefault(span, {})[product["id"]] = product
    outermost = [
        span for span in matches
        if not any(other != span and other[0] <= span[0] and span[1] <= other[1] for other in matches)
    ]
    if len(outermost) != 1:
        return None
    start, end = outermost[0]
    return SplitNameMatch(text[start:end], tuple(matches[(start, end)].values()))
