"""Four language styles for each of 130 independent seller facts."""
from pathlib import Path
import os

import pytest

from app.services import public_chat_service as service
from test_chat_conversation import chat


def listing_examples():
    listings, examples = [], []
    for line in Path(__file__).with_name("data").joinpath("shopping_facts.txt").read_text().splitlines():
        if line.startswith("#"):
            continue
        if line.startswith("["):
            name = line[1:-1]
            product = {"id": name, "name": name, "sellingPriceMinor": 150000, "description": "",
                       "aiDescription": "", "variants": [{"id": name + "-v", "sellingPriceMinor": 150000,
                                                         "availableStock": 2}], "availableStock": 2}
            listings.append(product)
            index = 0
            continue
        topic, fact, english, singlish = line.split("|")
        field = "description" if index < 3 else "aiDescription"
        product[field] += fact + "\n"
        sinhala = [
            f"{name} එකේ {topic} ගැන විස්තර කියන්න පුළුවන්ද?",
            f"{name} ගැන අහන්නේ. {topic} කොහොමද?",
            f"{name} එකට අදාළ {topic} විස්තර ටික එවන්න.",
            f"{name} එකේ {topic} ගැන මොනවද සඳහන් වෙලා තියෙන්නේ?",
            f"{name} ගන්න කලින් {topic} ගැන දැනගන්න ඕන.",
        ][index]
        tamil = [
            f"{name} இல் {topic} பற்றிச் சொல்ல முடியுமா?",
            f"{name} வாங்க நினைக்கிறேன். {topic} எப்படி இருக்கும்?",
            f"{name} இன் {topic} விவரங்களை அனுப்ப முடியுமா?",
            f"{name} பற்றிய விளக்கத்தில் {topic} பற்றி என்ன சொல்லியிருக்கிறது?",
            f"{name} வாங்கும் முன் {topic} பற்றி தெரிந்துகொள்ள வேண்டும்.",
        ][index]
        for language, question in (("en", f"{name} - {english}"), ("si", f"{name} eke {singlish}"),
                                   ("si", sinhala), ("ta", tamil)):
            examples.append((name, language, question, fact))
        index += 1
    return listings, examples


LISTINGS, EXAMPLES = listing_examples()


def test_question_bank_is_distinct():
    assert len({question.casefold() for _, _, question, _ in EXAMPLES}) == 520


@pytest.mark.parametrize("channel", ["website", "whatsapp", "messenger"])
@pytest.mark.parametrize(("name", "language", "question", "fact"), EXAMPLES, ids=[str(i) for i in range(len(EXAMPLES))])
@pytest.mark.parametrize("context", ["fresh", "other_selection", "cart", "stale_list"]
                         if os.environ.get("VENDLY_CHAT_MATRIX") == "1" else ["fresh"])
def test_description_question(chat, monkeypatch, name, language, question, fact, channel, context):
    other = next(item for item in LISTINGS if item["name"] != name)
    if context == "other_selection":
        chat.session["selectedProductId"] = other["id"]
    elif context == "cart":
        chat.session["cart"] = [{"variantId": other["variants"][0]["id"], "quantity": 1}]
    elif context == "stale_list":
        chat.session["lastShownProductIds"] = ["removed", other["id"]]
        chat.session["productId"] = "removed"
    original_cart = [dict(item) for item in chat.cart]
    if channel != "website":
        chat.session["channel"] = channel
    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": {"name": "Test Shop"}, "products": LISTINGS,
    })
    reply = chat.say(question)
    assert reply["action"] == "product-answer" and reply["product"]["name"] == name, (question, reply["message"])
    assert fact in reply["message"], (question, reply["message"])
    assert reply["language"] == language, question
    assert chat.state == "browsing" and chat.cart == original_cart


@pytest.mark.parametrize(("question", "answer", "missing"), [
    ("Key Deck eke light eke paata wenas karanna puluwanda?", "Light eke paata wenas karanna ba.", True),
    ("Key Deck - Can I change the backlight colour?", "The backlight is white only and cannot be changed.", False),
])
def test_incomplete_evidence_does_not_turn_into_a_denial(chat, monkeypatch, question, answer, missing):
    import json
    from app.services import ai_service

    monkeypatch.setattr(service, "session_catalog", lambda *_: {
        "business": {"name": "Test Shop"}, "products": LISTINGS,
    })
    monkeypatch.setattr(service, "generate_product_answer", ai_service.generate_product_answer)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **kw: json.dumps({
        "answer": answer, "evidence": ["White backlight has three brightness levels."], "missing": missing,
    }))
    reply = chat.say(question)
    assert answer not in reply["message"]
    assert "White backlight has three brightness levels." in reply["message"]
    assert "sadahan wela na" in reply["message"] or "don’t see that detail" in reply["message"]
    assert "balala kiyannam" not in reply["message"] and "I’ll check" not in reply["message"]


def contextual_questions():
    """Related follow-ups use the same facts but change how the product is identified."""
    for i, (name, language, question, fact) in enumerate(EXAMPLES):
        other = next(item["id"] for item in LISTINGS if item["id"] != name)
        for context, prefix in (
            ("second", ("Second one", "deweni eka", "දෙවෙනි එක", "இரண்டாவது பொருள்")),
            ("focused", ("For this one", "meke", "මේකේ", "இதில்")),
            ("third", ("Third one", "thunweni eka", "තුන්වෙනි එක", "மூன்றாவது பொருள்")),
        ):
            suffix = question[len(name):].lstrip(" -")
            if suffix.startswith("eke "):
                suffix = suffix[4:]
            intro = prefix[i % 4]
            if context == "focused":
                suffix = suffix.removeprefix("இல் ").removeprefix("එකේ ")
            yield name, language, f"{intro} {suffix}", fact, context, other


FOLLOWUPS = list(contextual_questions())


def test_followup_scenarios_are_distinct():
    assert len({(name, q) for name, _, q, *_ in FOLLOWUPS}) == 1560


@pytest.mark.parametrize("channel", ["website", "whatsapp", "messenger"])
@pytest.mark.parametrize("case", range(len(FOLLOWUPS)) if os.getenv("VENDLY_CHAT_FOLLOWUPS") else [0, 4, 8, 11])
def test_contextual_question(chat, monkeypatch, channel, case):
    name, language, question, fact, context, other = FOLLOWUPS[case]
    chat.session.update(channel=channel, language=language, selectedProductId=other)
    if context == "focused":
        chat.session.update(detailProductId=name, selectedProductId=name, lastShownProductIds=[name])
    else:
        chat.session["lastShownProductIds"] = [other, name] if context == "second" else [other, "removed", name]
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Test Shop"}, "products": LISTINGS})
    reply = chat.say(question)
    assert reply["action"] == "product-answer" and reply["product"]["id"] == name, (question, reply["message"])
    assert fact in reply["message"] and reply["language"] == language, (question, reply["message"])
    assert not chat.cart and chat.state == "browsing"
