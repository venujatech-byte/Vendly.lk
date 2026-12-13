"""Measure top-five retrieval on a local snapshot without sending messages or calling AI."""
import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.ai_service import _catalogue_rows


def evaluate(products, cases):
    ids = {p["id"] for p in products}
    if len(ids) != len(products):
        raise ValueError("Use unique product IDs from one shop.")
    results = defaultdict(list)
    for case in cases:
        if case["expectedId"] not in ids:
            raise ValueError("Expected product absent from snapshot.")
        start = perf_counter()
        rows = _catalogue_rows(case["question"], products)
        elapsed = (perf_counter() - start) * 1000
        found = case["expectedId"] in [row["productId"] for row in rows[:5]]
        results[case["language"]].append((found, elapsed))
    for language, samples in results.items():
        times = sorted(ms for _, ms in samples)
        yield {"size": len(products), "language": language, "cases": len(samples),
               "recallAt5": sum(match for match, _ in samples) / len(samples),
               "p95Ms": round(times[math.ceil(len(times) * .95) - 1], 2)}


def smoke_cases():
    for name, phrases in [
        ("anc", ["block outside noise", "eliye sadde", "පිටත ශබ්ද", "வெளி சத்தம்"]),
        ("gaming", ["low latency", "sound late wenne", "ශබ්දය පරක්කු", "ஒலி தாமதம்"]),
        ("sport", ["sweat resistant", "dahadiya", "දාඩිය", "வியர்வை"]),
    ]:
        for language, phrase in zip(("en", "si-Latn", "si", "ta"), phrases):
            yield {"language": language, "question": phrase, "expectedId": name}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", nargs="?", type=Path, help="JSON with products and cases from one shop")
    args = parser.parse_args()
    if args.snapshot:
        data = json.loads(args.snapshot.read_text())
        groups = [(data["products"], data["cases"])]
    else:
        targets = [{"id": key, "name": key, "description": text} for key, text in [
            ("anc", "Active noise cancellation."), ("gaming", "Low latency mode."), ("sport", "Sweat resistant.")]]
        groups = [([{"id": str(i), "name": f"Buds {i}", "description": "No ANC. ENC for calls."}
                   for i in range(size - 3)] + targets, list(smoke_cases())) for size in (10, 100, 1000)]
    for products, cases in groups:
        for row in evaluate(products, cases):
            print(json.dumps(row))


if __name__ == "__main__":
    main()
