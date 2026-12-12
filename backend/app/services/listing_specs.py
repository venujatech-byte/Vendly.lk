"""Derive evidence from the current listing so edits and removals cannot leave stale facts."""
import re

WATER_RESISTANCE = re.compile(r"\b(?:water[- ]resistan(?:t|ce)|waterproof)\b", re.I)
NOISE_FEATURES = {
    "ANC": re.compile(r"\b(?:anc|active noise cancel(?:l)?(?:ation|ing)|active noise reduction)\b", re.I),
    "ENC": re.compile(r"\b(?:enc|environmental noise cancel(?:l)?(?:ation|ing))\b", re.I),
}
BATTERY_CAPACITY = re.compile(r"\bm\s*ah\b|\bbattery capacity\b", re.I)
BATTERY_RUNTIME = re.compile(
    r"\b(?:play\s?time|playback|talk time|battery life|runtime|listening time)\b|"
    r"\blasts?\s+(?:up to\s+)?\d+(?:\.\d+)?\s*(?:h|hrs?|hours?)\b", re.I,
)


def product_description_lines(product, pattern):
    # Prefer the published description when it addresses the same specification.
    for field in ("description", "aiDescription"):
        parts = re.split(r"\n+|(?<=[.!?])\s+", str(product.get(field) or ""))
        matches = [part.strip(" •-*") for part in parts if pattern.search(part)]
        if matches:
            return list(dict.fromkeys(matches))
    return []


def product_spec_support(lines, pattern):
    # Read each clause on its own. "No ANC, ENC for calls" describes two features.
    support = set()
    for line in lines:
        for clause in re.split(r"[,;!?]|\.(?!\d)", line):
            clause_support = set()
            for match in pattern.finditer(clause):
                prefix = clause[:match.start()]
                suffix = clause[match.end():]
                denied = re.search(r"\b(?:no|non|without|lacks?|not|doesn['’]t|cannot|can['’]t)\b[^:]{0,20}$", prefix, re.I) or re.match(
                    r"\s*[:=–(-]?\s*(?:is\s+)?(?:no\b|false\b|(?:not|isn['’]t) "
                    r"(?:supported|available|included)|unsupported|unavailable|n/a)",
                    suffix, re.I,
                )
                clause_support.add(not denied)
            if clause_support:
                support.add(False not in clause_support)
    return support


WATCH_FEATURES = {
    "sim": re.compile(r"\b(?:nano[- ]?|micro[- ]?)?sim(?: card)?(?: slot)?\b", re.I),
    "calling": re.compile(r"\b(?:bluetooth (?:phone )?calls?|calling|(?:make|take|answer|receive)(?: phone)? calls?)\b", re.I),
    "youtube": re.compile(r"\byoutube(?! (?:alerts?|notifications?|remote|controls?))\b", re.I),
}


FEATURE_PATTERNS = {
    **{name.lower(): pattern for name, pattern in NOISE_FEATURES.items()},
    **WATCH_FEATURES,
    "water resistant": WATER_RESISTANCE,
    "low latency": re.compile(r"\blow[- ]latency\b", re.I),
    "sweat resistant": re.compile(r"\bsweat[- ]?(?:proof|resistan(?:t|ce))\b", re.I),
    "bass boost": re.compile(r"\b(?:bassup|bass boost|enhanced bass|deep bass)\b", re.I),
    "standalone calls": re.compile(r"\b(?:standalone (?:voice )?call(?:ing|s)|calls? without (?:a )?phone)\b", re.I),
}


def listing_specs(product):
    facts = {}
    for key, pattern in {**FEATURE_PATTERNS, "capacity": BATTERY_CAPACITY, "runtime": BATTERY_RUNTIME}.items():
        for field in ("description", "aiDescription"):
            lines = product_description_lines({field: product.get(field)}, pattern)
            if not lines:
                continue
            support = product_spec_support(lines, pattern)
            facts[key] = {
                "source": field, "evidence": lines,
                "supported": next(iter(support)) if len(support) == 1 and key in FEATURE_PATTERNS else None,
            }
            break
    return facts
