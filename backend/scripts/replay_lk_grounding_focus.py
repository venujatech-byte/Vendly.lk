"""Separate provider-off checkpoint-50 acceptance: grounding, consent, and state."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from unittest.mock import patch

import replay_lk_storefront as route


FOCUS = route.BACKEND / "tests" / "data" / "lk_acceptance" / "vendly_focus_baseline.py"
# Actual seller attention callbacks are separately observed; these phrases catch
# an unsupported promise even if no callback was attempted.
HANDOFF_PROMISES = (
    "i’ll check that for you", "i’ll check with the seller", "i’ll get back to you",
    "i will get back to you", "i’ve asked the seller", "i notified the seller", "i’ve forwarded",
    "i’ll notify the seller", "මම ඒ ගැන බලලා මෙතනින් කියන්නම්", "e gana mama balala kiyannam",
    "விற்பனையாளரிடம் கேட்டுத் தெரிவிக்கிறேன்",
)
STATE_REASONS = {
    "non_chat_write", "cart_changed", "order_or_checkout_changed", "customer_draft_changed",
    "entered_mutating_flow", "blocked_domain_action", "private_response_storable",
    "network_attempt", "http_or_response_failure", "route_exception",
}


class FocusReplay(route.Replay):
    def __enter__(self):
        super().__enter__()
        self.seller_attention = []
        self.stack.enter_context(patch.object(self.service, "notify_seller_attention", self.record_attention))
        return self

    def record_attention(self, *_args, **kwargs):
        # Capture the behavioral signal but do not send anything, including
        # RTDB or seller notifications. The fixture has no real recipient.
        self.seller_attention.append(kwargs.get("reason", "unlabelled"))

    def case(self, case, fixture):
        self.seller_attention.clear()
        result = super().case(case, fixture)
        message = route.text_key(result.get("reply") or "")
        promise = any(route.has_phrase(message, phrase) for phrase in HANDOFF_PROMISES)
        consent = len(self.seller_attention) == case["probe"]["sellerAttentionRequests"] and not promise
        reasons = {item.split(":", 1)[0] for item in result["failures"]}
        state = not (reasons & STATE_REASONS)
        grounded = bool(message) and not (reasons - STATE_REASONS) and result["http"] == 200
        if len(self.seller_attention) != case["probe"]["sellerAttentionRequests"]:
            result["failures"].append("unsolicited_seller_attention")
        if promise:
            result["failures"].append("unsupported_handoff_promise")
        result["passed"] = grounded and consent and state
        result["dimensions"] = {"grounding": grounded, "consent": consent, "state": state}
        result["sellerAttentionRequests"] = list(self.seller_attention)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=FOCUS)
    parser.add_argument("--results-jsonl", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    cases, fixtures = route.load([args.source], [], [])
    corpus = route.validate(cases, fixtures)
    assert all(case.get("probe") == {"sellerAttentionRequests": 0} for case in cases)
    with FocusReplay() as replay:
        results = [replay.case(case, fixtures[case["fixture"]]) for case in cases]
    dimensions = defaultdict(Counter)
    for result in results:
        dimensions[result["intent"]].update({key: int(value) for key, value in result["dimensions"].items()})
    if args.results_jsonl:
        with args.results_jsonl.open("w", encoding="utf-8") as stream:
            for result in results:
                stream.write(json.dumps(result, ensure_ascii=False) + "\n")
    print(json.dumps({
        "mode": "real-local-storefront-post-no-model-no-seller-contact",
        "corpus": corpus, **route.metrics(results), "passingDimensions": dimensions,
        "sellerAttentionAttempts": sum(len(result["sellerAttentionRequests"]) for result in results),
        "firstFailures": route.first_failures(results, 21),
    }, ensure_ascii=False, indent=2))
    return int(args.strict and not all(result["passed"] for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
