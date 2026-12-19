"""Sri Lankan customer questions through the storefront router, with a synthetic shop."""
import json

import pytest

from app.services import ai_service, public_chat_service as service
from app.services.messenger_service import _reply_messages
from app.services.whatsapp_messages import format_reply
from test_chat_conversation import FakeBusinessDatabase, catalogue, chat


@pytest.fixture(params=["website", "whatsapp", "messenger"])
def shop(chat, monkeypatch, request):
    if request.param != "website":
        chat.session["channel"] = request.param

    def item(code, category, price, description, notes=""):
        return {"id": code, "name": code, "categoryName": category, "description": description,
                "aiDescription": notes, "sellingPriceMinor": price * 100, "availableStock": 3,
                "variants": [{"id": code + "-v", "sellingPriceMinor": price * 100, "availableStock": 3}]}

    items = [
        item("Echo Lite", "Earbuds", 1800, "ENC for calls. No ANC. Playback up to 4 hours. Bluetooth 5.0."),
        item("Echo Pro", "Earbuds", 4500, "Active noise cancellation (ANC). Playback up to 8 hours with ANC off. "
             "IPX5 splash resistance. Dual device pairing. Bluetooth 5.3. USB-C charging.",
             "Low latency gaming mode. AAC codec. Wireless charging is not supported."),
        item("Echo Mini", "Earbuds", 2400, "Playback up to 6 hours. ANC not supported. Touch controls."),
        item("Pocket Go", "PowerBanks", 1990, "5000mAh. USB-A output. LED indicators."),
        item("Pocket Plus", "PowerBanks", 2000, "10000 mAh. 18W fast charging. Dual USB ports."),
        item("Pocket Max", "PowerBanks", 3900, "20,000 mAh. 22.5W fast charging. USB-C PD. Built-in cable."),
        item("Orbit Basic", "Smart watch", 2500, "Call notifications only. SIM not supported. YouTube: No."),
        item("Orbit Fit", "Smart watch", 3400, "Bluetooth calling requires a paired phone. No SIM slot. "
             "Heart rate sensor. Sleep tracking. YouTube notifications only."),
        item("Orbit Ultra", "Smart watch", 8500, "Nano SIM slot. AMOLED display. GPS tracking.",
             "YouTube video playback supported. Wi-Fi. 4G LTE."),
    ]
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Shop"}, "products": items})
    return items


@pytest.mark.parametrize(("expected", "question"), [
    (expected.split("/"), question) for expected, questions in {
        "Echo Pro": [
            "what are the earbuds with anc", "ANC thiyena earbuds monawada?", "Show ANC earbuds",
            "Do you have earbuds with active noise cancellation?", "ANC තියෙන earbuds මොනවද?",
            "ANC earbuds இருக்கா?", "ANC earbuds below Rs 5000", "earbuds with gaming mode",
            "Any earbuds with AAC?", "Show me earbuds with low latency", "earbuds with dual device pairing",
            "Bluetooth 5.3 earbuds", "earbuds with IPX5", "Do you have USB-C earbuds?",
        ],
        "Echo Lite": ["Which earbuds have ENC?", "ENC thiyena earbuds ewanna", "earbuds below 2000"],
        "Echo Mini": ["earbuds with touch controls", "Show me touch control earbuds"],
        "Pocket Go": [
            "send me powerbanks below Rs 2000", "powerbanks under LKR 2,000", "power banks below Rs. 2000",
            "Rs 2000 ta adu powerbanks ewanna", "2000ට අඩු powerbanks", "2000க்கு கீழ் powerbanks",
            "powerbanks under 2k", "power banks below 2,000 please", "powerbanks with LED indicators",
            "Powerbanks with USB-A output", "5000mah powerbanks",
        ],
        "Pocket Go/Pocket Plus": [
            "powerbanks up to Rs 2000", "power banks within 2000", "Powerbanks max 2,000",
            "powerbanks budget is 2000", "powerbanks Rs 2000 or less",
        ],
        "Pocket Max": [
            "show me 20000mah power banks", "powerbanks with 20,000 mAh", "22.5W powerbanks",
            "power banks with built in cable", "USB-C PD powerbanks", "20k mAh powerbanks",
        ],
        "Pocket Plus": [
            "power banks with 10000mah", "18W powerbanks", "powerbanks with dual USB",
            "fast charging powerbanks below 3000", "powerbanks with 10,000 mAh up to Rs 2000",
        ],
        "Orbit Ultra": [
            "do you have smart watches with sim support", "smart watch eken youtube yanna puluwanda",
            "smart watches with SIM", "sim danna puluwan smart watch thiyenawada?",
            "SIM තියෙන smart watch එවන්න", "SIM smart watch இருக்கா?", "Any watches with YouTube?",
            "smart watches with GPS", "AMOLED smart watches", "smart watches with Wi-Fi",
            "4G smart watch", "watch with nano SIM", "watches with LTE",
        ],
        "Orbit Fit": [
            "smart watch eken call ganna puluwanda", "smart watches with Bluetooth calling",
            "Can I make calls on a smart watch?", "calling smart watches", "smart watches with sleep tracking",
            "smart watch with heart rate sensor", "Bluetooth calling smart watches under Rs 4000",
        ],
    }.items() for question in questions
])
def test_shopping_filter(chat, shop, expected, question):
    reply = chat.say(question)
    assert [p["id"] for p in reply["products"]] == expected, (question, reply["message"])
    assert chat.cart == [] and chat.state == "browsing"


@pytest.mark.parametrize("question", [
    "Compare Echo Lite and Echo Pro", "Echo Lite vs Echo Pro", "Echo Pro versus Echo Lite",
    "Difference between Echo Lite and Echo Pro", "Echo Lite Echo Pro වෙනස මොකක්ද?",
    "Echo Lite Echo Pro ஒப்பிடு", "Echo Lite saha Echo Pro sasandanna",
])
def test_compare_only_requested_models(chat, shop, question):
    reply = chat.say(question)
    assert {p["id"] for p in reply["products"]} == {"Echo Pro", "Echo Lite"}
    assert "5.3" in reply["message"] and "5.0" in reply["message"]
    assert "ANC off" in reply["message"] and not chat.cart


@pytest.mark.parametrize(("category", "winner", "question"), [
    (category, winner, question) for category, winner, examples in [
        ("Earbuds", "Echo Pro", [
            "what is the best earbud", "Which earbuds would you recommend for gaming?",
            "best earbuds with ANC under Rs 5000", "Recommend an earbud with longer playback",
            "hodama earbuds mokakda?", "Earbuds walin hondama eka mokakda?",
            "හොඳම earbuds එක මොකක්ද?", "சிறந்த earbuds எது?",
        ]),
        ("PowerBanks", "Pocket Max", [
            "what is the best powerbank", "best power bank for travel", "Recommend powerbanks for a long trip",
            "Which power bank is best for fast charging?", "Powerbank ekak recommend karanna",
            "හොඳම power bank එක මොකක්ද?", "சிறந்த powerbank எது?",
        ]),
        ("Smart watch", "Orbit Ultra", [
            "Recommend a watch with SIM support", "Best smart watch for YouTube?",
            "which smart watch is best for GPS?", "best smart watch under 9000",
        ]),
        ("shown", "Echo Pro", [
            "mevatin hodama eka mokakda", "mewalin hondama eka mokakda?", "Which of these is best?",
            "මේවලින් හොඳම එක මොකක්ද?", "இவற்றில் சிறந்தது எது?", "Recommend one of the above products",
        ]),
        ("upgrade", "Echo Pro", [
            "can you recommend any earbud better than this", "something better than Echo Lite?",
            "recommend an upgrade from Echo Lite", "mekata wada honda earbud ekak thiyenawada?",
        ]),
    ] for question in examples
])
def test_recommendation_uses_scoped_evidence(chat, shop, monkeypatch, category, winner, question):
    chat.session.update(selectedProductId="Echo Lite", lastShownProductIds=["Echo Lite", "Echo Pro"])
    monkeypatch.setattr(service, "generate_catalogue_answer", ai_service.generate_catalogue_answer)
    evidence = {"Echo Pro": "Playback up to 8 hours with ANC off.", "Pocket Max": "20,000 mAh.",
                "Orbit Ultra": "Nano SIM slot."}[winner]
    if "gaming" in question:
        evidence = "Low latency gaming mode."
    if "fast charging" in question:
        evidence = "22.5W fast charging."
    if "YouTube" in question:
        evidence = "YouTube video playback supported."
    if "GPS" in question:
        evidence = "GPS tracking."

    def model(prompt, **kwargs):
        rows = json.loads(prompt.split("CANDIDATES: ")[1].splitlines()[0])
        if category == "shown":
            assert [p["name"] for p in rows] == ["Echo Lite", "Echo Pro"]
        elif category == "upgrade":
            assert json.loads(prompt.split("BASELINE: ")[1].splitlines()[0])["name"] == "Echo Lite"
            assert {p["name"] for p in rows} == {"Echo Mini", "Echo Pro"}
        else:
            assert {p["category"] for p in rows} == {category}
        if "ANC" in question or "SIM" in question:
            assert [p["name"] for p in rows] == [winner]
        answer = evidence
        if question == "hodama earbuds mokakda?":
            answer = "Mama nam meka gannava. " + evidence
        if "හොඳම" in question:
            answer = "මගේ තේරීම මේක. " + evidence
        if "சிறந்த" in question:
            answer = "என் தேர்வு இதுதான். " + evidence
        return json.dumps({"answer": answer, "name": winner, "evidence": [evidence], "missing": False})

    monkeypatch.setattr(ai_service, "request_ai_text", model)
    reply = chat.say(question)
    assert [p["id"] for p in reply["products"]] == [winner], (question, reply["message"])
    assert chat.session["selectedProductId"] == winner
    if question == "hodama earbuds mokakda?":
        assert "Man meka recommend karanawa" in reply["message"]
        assert "Mama nam" not in reply["message"]
    assert evidence in reply["message"] and "LKR" in reply["message"] and not chat.cart


@pytest.mark.parametrize(("name", "question", "fact"), [
    ("Echo Lite", "Does Echo Lite have ANC?", "No ANC"),
    ("Echo Lite", "Echo Lite ENC thiyenawada?", "ENC for calls"),
    ("Echo Pro", "Echo Pro playback eka kochchara da?", "8 hours with ANC off"),
    ("Echo Pro", "What codec does Echo Pro support?", "AAC codec"),
    ("Echo Pro", "Echo Pro gaming mode thiyenawada?", "Low latency gaming mode"),
    ("Echo Pro", "Can I use wireless charging on Echo Pro?", "Wireless charging is not supported"),
    ("Echo Pro", "What Bluetooth version does Echo Pro have?", "Bluetooth 5.3"),
    ("Echo Pro", "Echo Pro charging port eka mokakda?", "USB-C charging"),
    ("Echo Pro", "What splash resistance does Echo Pro have?", "IPX5 splash resistance"),
    ("Echo Pro", "Echo Pro dual device pairing පුළුවන්ද?", "Dual device pairing"),
    ("Echo Pro", "Echo Pro AAC இருக்கா?", "AAC codec"),
    ("Echo Mini", "Echo Mini touch controls thiyenawada?", "Touch controls"),
    ("Pocket Go", "Does Pocket Go have LED indicators?", "LED indicators"),
    ("Pocket Go", "Pocket Go USB-A output තියෙනවද?", "USB-A output"),
    ("Pocket Plus", "Pocket Plus fast charging wattage?", "18W fast charging"),
    ("Pocket Plus", "How many USB ports on Pocket Plus?", "Dual USB ports"),
    ("Pocket Max", "Pocket Max capacity eka kiyada?", "20,000 mAh"),
    ("Pocket Max", "Pocket Max cable included?", "Built-in cable"),
    ("Pocket Max", "Does Pocket Max support PD?", "USB-C PD"),
    ("Pocket Max", "Pocket Max fast charging இருக்கா?", "22.5W fast charging"),
    ("Orbit Basic", "Can I watch YouTube on Orbit Basic?", "YouTube: No"),
    ("Orbit Basic", "Does Orbit Basic take a SIM?", "SIM not supported"),
    ("Orbit Fit", "Does Orbit Fit have a SIM slot?", "No SIM slot"),
    ("Orbit Fit", "Orbit Fit eken call ganna puluwanda?", "Bluetooth calling requires a paired phone"),
    ("Orbit Fit", "Can Orbit Fit track sleep?", "Sleep tracking"),
    ("Orbit Fit", "Orbit Fit heart rate බලන්න පුළුවන්ද?", "Heart rate sensor"),
    ("Orbit Ultra", "Which SIM size fits Orbit Ultra?", "Nano SIM slot"),
    ("Orbit Ultra", "Orbit Ultra eken YouTube yanna puluwanda?", "YouTube video playback supported"),
    ("Orbit Ultra", "Orbit Ultra display type?", "AMOLED display"),
    ("Orbit Ultra", "Does Orbit Ultra have GPS?", "GPS tracking"),
    ("Orbit Ultra", "Orbit Ultra Wi-Fi இருக்கா?", "Wi-Fi"),
    ("Orbit Ultra", "Orbit Ultra 4G ද?", "4G LTE"),
])
def test_listing_detail_without_provider(chat, shop, name, question, fact):
    reply = chat.say(question)
    assert fact in reply["message"], (question, reply["message"])
    assert reply["product"]["id"] == name and not chat.cart


@pytest.mark.parametrize(("question", "expected", "reason"), [
    ("what is the best earbud", "Echo Pro", "8 hours with ANC off"),
    ("what is the best powerbank", "Pocket Max", "20,000 mAh"),
    ("mevatin hodama eka mokakda", "Echo Pro", "8 hours with ANC off"),
    ("can you recommend any earbud better than this", "Echo Pro", "8 hours with ANC off"),
    ("Best earbuds below Rs 4,500", "Echo Mini", "6 hours"),
    ("Cheapest power bank please", "Pocket Go", "1,990"),
    ("Which powerbank has the best charging speed?", "Pocket Max", "22.5W"),
    ("Best power bank up to 2k", "Pocket Plus", "10000 mAh"),
])
def test_measurable_recommendation_during_outage(chat, shop, question, expected, reason):
    chat.session.update(selectedProductId="Echo Lite", lastShownProductIds=["Echo Mini", "Echo Pro"])
    reply = chat.say(question)
    assert [p["id"] for p in reply["products"]] == [expected]
    assert reason in reply["message"] and not chat.cart


@pytest.mark.parametrize("question", [
    "Any ANC earbuds under Rs 4500?", "Send powerbanks below Rs 1500",
    "smart watches below Rs 2000", "Show me earbuds under 1800",
])
def test_no_models_outside_budget(chat, shop, question):
    reply = chat.say(question)
    assert not reply["products"] and not chat.cart


@pytest.mark.parametrize("question", [
    "smart watch eken call ganna puluwanda", "Do you have smart watches with SIM support?",
    "smart watch eken youtube yanna puluwanda",
])
def test_classifier_hints_cannot_add_unverified_watch_features(chat, shop, monkeypatch, question):
    monkeypatch.setattr(service, "generate_catalogue_answer", lambda *a, **kw: "Orbit Basic [ANSWERED]")
    reply = chat.say(question, intent="product_question", categoryQuery="Smart watch", searchTerms="watch features")
    assert "Orbit Basic" not in [p["id"] for p in reply["products"]]
    if "call" in question:
        assert "paired phone" in reply["message"]


def test_dont_invent_upgrade_when_reference_is_already_highest(chat, shop):
    chat.session["selectedProductId"] = "Echo Pro"
    reply = chat.say("any better than this for playback?")
    assert "What matters" in reply["message"] and chat.session["selectedProductId"] == "Echo Pro"


@pytest.mark.parametrize(("name", "evidence", "reason"), [
    ("Mystery Pro", "ANC", "Best ever"),
    ("Echo Lite", "Playback up to 8 hours", "Lasts 8 hours"),
    ("Echo Pro", "Playback up to 8 hours with ANC off.", "Lasts 18 hours"),
    ("Echo Pro", "Playback up to 8 hours with ANC off.", "Up to 8 hours"),
])
def test_reject_unsupported_recommendation(shop, monkeypatch, name, evidence, reason):
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **kw: json.dumps({
        "answer": reason, "name": name, "evidence": [evidence], "missing": False,
    }))
    assert ai_service.generate_catalogue_answer("Best earbuds?", shop[:3], recommend=True) is None


@pytest.mark.parametrize(("question", "fact"), [
    ("What is the fabric of Coast Tee?", "100% cotton"),
    ("Coast Tee eka slim fit da?", "Relaxed fit"),
    ("Coast Tee hand wash karanna puluwanda?", "Hand wash only"),
    ("Coast Tee එක machine wash කරන්න පුළුවන්ද?", "Do not machine wash"),
    ("Coast Tee fabric thickness?", "180 GSM fabric"),
    ("Coast Tee colour fade wenawada?", "Colour may fade in direct sunlight"),
    ("Coast Tee size M chest measurement?", "M chest measures 38 inches"),
    ("Coast Tee cotton இருக்கா?", "100% cotton"),
    ("Does Metro Bag fit a laptop?", "Laptop pocket fits up to 14 inches"),
    ("Metro Bag eke zip thiyenawada?", "Two zip pockets"),
    ("Metro Bag shoulder strap adjustable da?", "Adjustable shoulder strap"),
    ("What comes in the box with Metro Bag?", "Box includes a rain cover"),
    ("Metro Bag lining material?", "Polyester lining"),
    ("Metro Bag එකේ capacity එක?", "Capacity 18 litres"),
    ("Metro Bag bottle holder இருக்கா?", "Side bottle holder"),
    ("Can I put Lake Cup in the dishwasher?", "Dishwasher safe"),
    ("Lake Cup microwave safe da?", "Do not microwave"),
    ("Lake Cup ekata ml kiyak allanawada?", "350 mL"),
    ("Lake Cup lid eka included da?", "Lid sold separately"),
    ("Lake Cup material eka mokakda?", "Stoneware ceramic"),
    ("Lake Cup එකේ height එක කීයද?", "Height 9 cm"),
])
def test_other_seller_details(chat, shop, monkeypatch, question, fact):
    products = [
        {**shop[0], "id": "tee", "name": "Coast Tee", "categoryName": "Clothing",
         "description": "100% cotton. Relaxed fit. Hand wash only. Do not machine wash. 180 GSM fabric.",
         "aiDescription": "Colour may fade in direct sunlight. M chest measures 38 inches."},
        {**shop[0], "id": "bag", "name": "Metro Bag", "categoryName": "Bags",
         "description": "Laptop pocket fits up to 14 inches. Two zip pockets. Adjustable shoulder strap.",
         "aiDescription": "Box includes a rain cover. Polyester lining. Capacity 18 litres. Side bottle holder."},
        {**shop[0], "id": "cup", "name": "Lake Cup", "categoryName": "Mugs",
         "description": "Dishwasher safe. Do not microwave. 350 mL.",
         "aiDescription": "Lid sold separately. Stoneware ceramic. Height 9 cm."},
    ]
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Shop"}, "products": products})
    reply = chat.say(question)
    assert fact in reply["message"] and not chat.cart


def test_comparison_rejects_swapped_model_ratings(shop):
    table = service.comparison_table(shop[:2], markdown=(
        "| Spec | Echo Lite | Echo Pro |\n| Bluetooth | 5.3 | 5.0 |"
    ))
    assert "| Bluetooth | 5.3 | 5.0 |" not in table
    assert "Bluetooth 5.0 | Bluetooth 5.3" in table


def test_a_notification_is_not_youtube_playback(chat, shop):
    shop[:] = [p for p in shop if p["name"] != "Orbit Ultra"]
    reply = chat.say("smart watch eken youtube yanna puluwanda")
    assert not reply["products"] and "dan stock na" in reply["message"]
    assert "danwannam" not in reply["message"]


def test_wireless_earbuds_with_a_charging_cable_do_not_imply_wireless_charging():
    wired = {"description": "Wireless earbuds. USB charging."}
    wireless = {"description": "Wireless charging supported."}
    assert service.products_with_features([wired, wireless], ["wireless", "charging"]) == [wireless]


def test_same_budget_followup_and_ai_context_on_all_channels(shop, chat, monkeypatch):
    from flask import Flask, g
    from test_chat_conversation import REAL_STOREFRONT_INTENT

    app = Flask(__name__)
    monkeypatch.setattr(service, "storefront_intent", REAL_STOREFRONT_INTENT)
    monkeypatch.setattr(service, "generate_product_answer", ai_service.generate_product_answer)

    def model(prompt, **kwargs):
        if "CUSTOMER MESSAGE:" in prompt:
            return '{"intent":"product_question","language":"en"}'
        assert '"selected": "Echo Lite"' in prompt and '"budgetLKR": 2000' in prompt
        assert "Playback up to 4 hours." in prompt and "Echo Pro" not in prompt
        return json.dumps({"answer": "Up to 4 hours.", "evidence": ["Playback up to 4 hours."], "missing": False})

    monkeypatch.setattr(ai_service, "request_ai_text", model)

    def ask(text):
        with app.test_request_context():
            g.whatsapp_pilot = chat.session.get("channel") in service.META_CHAT_CHANNELS
            return chat.say(text)

    assert ask("I need cheap earbuds")["action"] == "collect-budget"
    assert [p["name"] for p in ask("2000")["products"]] == ["Echo Lite"]
    assert ask("the cheaper one")["products"][0]["name"] == "Echo Lite"
    assert ask("How long is playback?")["message"] == "Up to 4 hours."


@pytest.mark.parametrize("ending", ["thiyenavada", "thiyenawada"])
def test_romanized_sim_request(chat, shop, monkeypatch, ending):
    question = f"oyala laga sim danna puluwan smartwatch {ending}"
    alerts = []
    monkeypatch.setattr(service, "notify_seller_attention", lambda *a: alerts.append(a[3]))
    reply = chat.say(question, intent="show_category", categoryQuery="Smart watch")
    assert [p["id"] for p in reply["products"]] == ["Orbit Ultra"], reply["message"]
    assert not alerts
    shop.pop()
    reply = chat.say(question, intent="show_category", categoryQuery="Smart watch")
    assert not reply["products"]
    assert "SIM danna puluwan smartwatch" in reply["message"]
    assert "notify me" in reply["message"] and "ayeth message kalama" in reply["message"]
    assert "danwannam" not in reply["message"] and not alerts


def test_romanized_recommendation_voice(chat, shop):
    reply = chat.say("hodama earbuds mokakda?")
    assert "Man meka recommend karanawa" in reply["message"]
    assert "8 hours" in reply["message"]


def test_anc_cards_follow_numbered_answer_not_catalogue_order(chat, shop, monkeypatch):
    for item, name in zip(shop, ["Redmi buds 6 play", "Anker Soundcore P30i", "Anker Soundcore R60i NC Earbuds"]):
        item.update(name=name, description="ANC supported.")
    answer = ("Yes, ANC thiyena earbuds thiyenawa:\n"
              "1. Anker Soundcore R60i NC – LKR 2,400.00\n"
              "2. Anker Soundcore P30i – LKR 4,500.00 [ANSWERED]")
    monkeypatch.setattr(service, "generate_catalogue_answer", lambda *a, **kw: answer)
    reply = chat.say("ANC thiyena earbuds monawada?")
    assert "Anker Soundcore R60i NC" in reply["message"]
    assert [p["name"] for p in reply["products"]] == [shop[2]["name"], shop[1]["name"]]
    assert chat.session["lastShownProductIds"] == [shop[2]["id"], shop[1]["id"]]


def test_id_selection_drives_cards_and_channel_choices(chat, shop, monkeypatch):
    from app.services.whatsapp_messages import format_reply
    from app.services.messenger_service import _reply_messages

    for product in shop[:3]:
        product.update(name="Buds", description="ANC supported.")
    ids = [shop[2]["id"], shop[0]["id"]]
    monkeypatch.setattr(service, "generate_catalogue_answer", ai_service.generate_catalogue_answer)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **k: json.dumps({"productIds": ids}))
    reply = chat.say("Show ANC earbuds")
    assert [p["id"] for p in reply["products"]] == chat.session["lastShownProductIds"] == ids
    assert reply["message"].index("2,400") < reply["message"].index("1,800")
    assert not chat.cart
    if chat.session.get("channel") in {"whatsapp", "messenger"}:
        menu = format_reply(reply, reply["message"], "Show ANC earbuds", "/")
        keys = [row["id"] for row in menu["interactive"]["action"]["sections"][0]["rows"]]
        if chat.session["channel"] == "messenger":
            assert [row["payload"] for row in _reply_messages(menu)[-1]["quick_replies"]] == keys
        assert [menu["menu"][key]["productId"] for key in keys] == ids
    shop.reverse()
    assert chat.say("second one")["product"]["id"] == ids[1]


@pytest.mark.parametrize("ids", [["other-shop"], ["Echo Pro", "Echo Pro"], [{}], [], "Echo Pro"])
def test_invalid_selections_cannot_override_feature_filter(chat, shop, monkeypatch, ids):
    monkeypatch.setattr(service, "generate_catalogue_answer", ai_service.generate_catalogue_answer)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **k: json.dumps({"productIds": ids}))
    reply = chat.say("Show ANC earbuds")
    assert [p["id"] for p in reply["products"]] == ["Echo Pro"]
    assert "productIds" not in reply["message"] and not chat.cart


def test_budget_feature_correction_and_category_reset(chat, shop):
    chat.say("earbuds below 4500")
    assert not chat.say("ANC thiyena ewa?")["products"]
    assert [p["id"] for p in chat.say("5000 wenakan balanna")["products"]] == ["Echo Pro"]
    assert len(chat.say("show power banks")["products"]) == 3
    assert not chat.session["whatsappPreferences"]["features"]


@pytest.mark.parametrize("question", [
    "earbuds eliye sadde ahenne nathi", "earbuds to block outside noise",
    "පිටත ශබ්ද අඩු කරන earbuds", "வெளி சத்தம் குறைக்கும் earbuds",
])
def test_indirect_noise_request(chat, shop, question):
    assert [p["id"] for p in chat.say(question)["products"]] == ["Echo Pro"]
    assert not chat.cart


@pytest.mark.parametrize("size", [10, 100, 1000])
def test_concept_retrieval_at_catalogue_tail(size):
    products = [{"id": str(i), "name": "Bus earbuds", "description": "No ANC. ENC for calls."}
                for i in range(size - 1)]
    products.append({"id": "winner", "name": "Travel", "description": "Active noise cancellation."})
    rows = ai_service._catalogue_rows("Bus eke eliye sadde ahenne nathi earbuds", products)
    assert rows[0]["productId"] == "winner"


def test_checkout_questions_keep_private_draft_and_require_explicit_confirmation(chat, shop, monkeypatch):
    shop[0]["warrantyPeriodMonths"] = 6
    cart = [{"variantId": "Echo Lite-v", "quantity": 1}]
    chat.session.update(cart=cart, state="collecting-address", customerDraft={"name": "Test customer"})
    monkeypatch.setattr(service, "create_public_chat_order", lambda *a, **k: pytest.fail("unconfirmed order"))
    reply = chat.say("Warranty eka kochchara da?")
    assert "months 6" in reply["message"] and "address" in reply["message"]
    assert chat.state == "collecting-address" and chat.session["customerDraft"] == {"name": "Test customer"}
    chat.session["state"] = "awaiting-confirmation"
    chat.say("What is your return policy?", intent="confirm_order")
    for text in ["yes", "don't confirm order", "can I confirm order?"]:
        chat.say(text, intent="confirm_order")
        assert chat.state == "awaiting-confirmation" and chat.cart == cart


def test_explicit_one_shot_stock_watch_and_unsubscribe(chat, shop, monkeypatch):
    ultra = shop.pop()
    message = "do you have smart watches with sim support"
    invite = chat.say(message)["message"]
    assert "notify me" in invite and "when you next message" in invite
    assert "we’ll let you know" not in invite.casefold()
    assert not chat.session.get("availabilityWatch")
    saved = chat.say("notify me")["message"]
    assert "when you next message" in saved and "stop alerts" in saved
    assert chat.session["availabilityWatch"]["terms"] == ["sim"]
    assert not service.availability_match(chat.session["availabilityWatch"], [dict(ultra, availableStock=0)])
    chat.say("stop alerts")
    assert not chat.session["availabilityWatch"]
    chat.say(message)
    chat.say("notify me")
    shop.append(ultra)

    def claim(db, ref, watch):
        ref.update({"availabilityWatch": None})
        return True

    monkeypatch.setattr(service, "claim_availability_alert", claim)
    assert "Now available: Orbit Ultra" in chat.say("thanks")["message"]
    assert "Now available" not in chat.say("thanks")["message"]


def test_photo_search_only_returns_public_matches_after_explicit_request(chat, shop, monkeypatch):
    from flask import Flask
    from PIL import Image
    import base64
    import io

    app = Flask(__name__)
    app.config.update(SHOPPING_VISION_MODEL="test", AI_API_KEY="test")
    monkeypatch.setattr(service, "read_product_label", lambda image: "Echo Pro")
    image = io.BytesIO()
    Image.new("RGB", (2, 2)).save(image, format="PNG")
    payload = {"image": "data:image/png;base64," + base64.b64encode(image.getvalue()).decode()}
    with app.test_request_context():
        assert "photo" in chat.say("photo search")["message"]
        reply = service.attach_public_chat_image(None, "session-1", "token", payload)
    assert [p["id"] for p in reply["products"]] == ["Echo Pro"]
    assert not chat.cart and not chat.session["photoSearchUntil"]


@pytest.mark.parametrize("second_label,stock,expected", [
    ("Black", 3, [{"variantId": "black", "quantity": 2}]), ("Black", 1, []), ("Blue", 4, []),
])
def test_order_displayed_variant_without_substitution(chat, shop, second_label, stock, expected):
    chat.session.update(lastShownProductIds=["Echo Pro", "Echo Lite"])
    shop[0]["variants"] = [
        {"id": "white", "size": "White", "availableStock": 3, "sellingPriceMinor": 180000},
        {"id": "black", "size": second_label, "availableStock": stock, "sellingPriceMinor": 210000},
    ]
    reply = chat.say("deweni eka black dekak denna")
    assert chat.cart == expected, reply["message"]
    if expected:
        assert reply["cartSubtotalMinor"] == 420000


def test_more_keeps_structured_selection_order_and_excludes_nonmatches(chat, shop, monkeypatch):
    choices = [dict(shop[1], name=f"New {i}", id=f"new-{i}") for i in range(15)]
    shop.extend(choices)
    ids = [item["id"] for item in reversed(choices)]
    monkeypatch.setattr(service, "generate_catalogue_answer", ai_service.generate_catalogue_answer)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **kw: json.dumps({"productIds": ids}))
    first = chat.say("Show ANC earbuds")
    assert len(first["products"]) == (10 if chat.session.get("channel") in service.META_CHAT_CHANNELS else 12)
    next_page = chat.say("show more")
    assert [p["id"] for p in first["products"] + next_page["products"]] == ids
    assert not chat.say("show more")["products"]


def test_full_seller_description_despite_product_question_intent(chat, shop):
    bank = shop[5]
    bank["name"] = "ASPOR A336 20,000mAh 22.5W Fast Charging Power Bank"
    bank["description"] += "\n" + "Included accessories. " * 100 + "\nFinal seller note."
    reply = chat.say("Tell me about " + bank["name"], intent="product_question",
                     productQuery=bank["name"], productScope="shown")
    assert reply["action"] == "show-product"
    assert reply["product"]["description"] == bank["description"]
    if chat.session.get("channel"):
        meta = format_reply(reply, reply["message"], "", "")
        assert meta["followups"][0]["text"] == bank["description"]
        if chat.session["channel"] == "messenger":
            assert "Final seller note." in "".join(m.get("text", "") for m in _reply_messages(meta))
    assert chat.say("meke full description eka ewanna", intent="product_question")["action"] == "show-product"


@pytest.mark.parametrize(("index", "question", "fact"), [
    (7, "meka water resistant da", "IP67 water resistant"),
    (5, "fast charging", "22.5W fast charging"),
    (0, "Does it have ANC?", "No ANC"),
])
def test_single_visible_item_gets_a_direct_answer(chat, shop, index, question, fact):
    item = shop[index]
    if index == 7:
        item.update(name="T900 Ultra smart watch", description="IP67 water resistant. Bluetooth calling.")
    chat.session.update(lastShownProductIds=[item["id"]], lastCategoryShown=item["categoryName"],
                        whatsappPreferences={"budgetCategory": item["categoryName"]})
    reply = chat.say(question, intent="product_question", productScope="shown", language="si")
    assert reply["action"] == "product-answer", reply["message"]
    assert reply["product"]["id"] == item["id"]
    assert fact in reply["message"]
    assert not reply.get("offerSeller")
    assert "balala" not in reply["message"].lower()


def test_card_tap_resolves_current_store_id_without_ai(chat, monkeypatch):
    shop = catalogue()
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Shop"}, "products": shop})
    monkeypatch.setattr(service, "storefront_intent", lambda *_: pytest.fail("Unexpected classifier call"))
    shop[0]["name"] = shop[1]["name"] = "Echo Pro"

    def tap(product_id):
        return service.answer_public_message(FakeBusinessDatabase(chat.bank), "session-1", "token",
            {"message": "Tell me about Echo Pro", "overviewProductId": product_id})
    assert tap(shop[0]["id"])["product"]["description"] == shop[0]["description"]
    assert tap("unknown")["product"] is None


def test_detail_followup_does_not_filter_related_cards(chat, shop):
    chat.say("show earbuds")
    chat.say("Tell me about Echo Lite", intent="product_question")
    reply = chat.say("meke ANC thiyenawada?", intent="product_question", productScope="shown")
    assert reply["product"]["id"] == "Echo Lite"
    assert "No ANC" in reply["message"]
    assert not reply["products"]


def test_unknown_water_resistance_does_not_list_other_watches(chat, shop):
    chat.session["lastShownProductIds"] = ["Orbit Basic"]
    reply = chat.say("meka water resistant da", intent="product_question", productScope="shown")
    assert reply["action"] == "product-answer"
    assert reply["product"]["id"] == "Orbit Basic"
    assert "sadahan wela na" in reply["message"]


def test_ok_after_offer_checks_other_matching_items_within_budget(chat, shop):
    chat.session.update(lastShownProductIds=["Pocket Go"], lastCategoryShown="PowerBanks",
                        whatsappPreferences={"budgetCategory": "PowerBanks", "ceilingMinor": 250000})
    offer = chat.say("which of these have fast charging?", intent="product_question", productScope="shown")
    assert "other options" in offer["message"]
    reply = chat.say("ok", intent="product_question")
    assert [item["id"] for item in reply["products"]] == ["Pocket Plus"]
    assert not chat.session["alternativeSearch"] and not chat.cart


def test_alternative_offer_expires_on_topic_change(chat, shop):
    chat.session["lastShownProductIds"] = ["Pocket Go"]
    chat.say("which of these have fast charging?", intent="product_question", productScope="shown")
    assert chat.session["alternativeSearch"]
    chat.say("Tell me about Echo Lite")
    assert not chat.session["alternativeSearch"]


def test_partial_question_keeps_known_fact_and_flags_the_gap(chat, shop):
    chat.say("Tell me about Pocket Max")
    reply = chat.say("Does it have fast charging? Is it waterproof?", intent="product_question", productScope="shown")
    assert "22.5W fast charging" in reply["message"]
    assert "can’t confirm the rest" in reply["message"] and "I’ll check" not in reply["message"]
    if chat.session.get("channel") in {"whatsapp", "messenger"}:
        assert reply.get("offerSeller") and reply.get("handoffOfferId")
    else:
        assert not reply.get("offerSeller")


def test_ip_rating_is_quoted_without_promising_safe_swimming(chat, shop):
    shop[7]["description"] = "Water rating: IP67."
    chat.session["lastShownProductIds"] = ["Orbit Fit"]
    reply = chat.say("meka water resistant da", intent="product_question", productScope="shown")
    assert "IP67" in reply["message"] and "balala" not in reply["message"]
    assert "waterproof" not in reply["message"].lower()


def test_short_feature_filters_multiple_cards_without_provider(chat, shop):
    chat.session.update(lastShownProductIds=["Pocket Go", "Pocket Max"], lastCategoryShown="PowerBanks")
    reply = chat.say("fast charging")
    assert [item["id"] for item in reply["products"]] == ["Pocket Max"], reply["message"]


@pytest.mark.parametrize(("question", "intent"), [
    ("20000mah ekak ona", "start_order"),
    ("20,000 mAh ekak ona", None),
    ("20k mAh please", "product_question"),
    ("20000mah එකක් ඕනේ", "start_order"),
    ("20000mah வேண்டும்", "start_order"),
])
def test_capacity_request_after_power_bank_cards(chat, shop, question, intent):
    chat.session.update(lastShownProductIds=["Pocket Go"], lastCategoryShown="PowerBanks",
                        selectedProductId="Pocket Go")
    reply = chat.say(question, intent=intent, productScope="shown", quantity=1)
    assert [p["id"] for p in reply["products"]] == ["Pocket Max"], reply["message"]
    assert "20,000 mAh" in reply["message"]
    assert chat.state == "browsing" and not chat.cart
    if "ekak ona" in question:
        assert "thiyenawa" in reply["message"]


def test_capacity_request_replaces_previous_capacity_and_preserves_budget(chat, shop):
    chat.say("powerbanks below 3000")
    missing = chat.say("20000mah ekak ona", intent="start_order")
    assert not missing["products"] and chat.state == "browsing" and not chat.cart
    assert "3,000" in missing["message"]
    reply = chat.say("10000mah ekak ona", intent="start_order")
    assert [p["id"] for p in reply["products"]] == ["Pocket Plus"]
    assert chat.state == "browsing" and not chat.cart


def test_capacity_with_no_prior_selection_or_category(chat, shop):
    reply = chat.say("20000mah ekak ona", intent="start_order", quantity=1)
    assert [p["id"] for p in reply["products"]] == ["Pocket Max"]
    assert not chat.cart and chat.state == "browsing"


def test_capacity_filter_does_not_leak_incorrect_or_out_of_stock_cards(chat, shop):
    chat.say("show power banks")
    shop[5].update(availableStock=0, variants=[])
    shop[4]["description"] = "10000mAh, not 20000mAh."
    shop[0]["description"] = "20000mAh charging case."
    reply = chat.say("20000mah ekak ona", intent="start_order", quantity=1)
    assert reply["products"] == [] and "20,000 mAh" in reply["message"]
    assert not chat.cart and chat.state == "browsing"


def test_capacity_and_budget_in_same_request(chat, shop):
    reply = chat.say("20000mah ekak ona below 3000", intent="start_order")
    assert reply["products"] == [] and "3,000" in reply["message"]
    assert not chat.cart and chat.state == "browsing"


def test_capacity_result_replaces_old_selection_for_price_followup(chat, shop):
    chat.say("Tell me about Pocket Go")
    chat.say("20000mah ekak ona", intent="start_order", quantity=1)
    reply = chat.say("how much?", intent="product_question")
    assert reply["product"]["id"] == "Pocket Max"
    assert "3,900" in reply["message"] and not chat.cart


def test_fastest_of_shown_pair_uses_current_output_without_ai(chat, shop, monkeypatch):
    shop[4].update(name="Xiaomi 20,000mAh 18W Fast Charging", description="Input 30W. Output 18W.")
    shop[5].update(name="ASPOR A336 20,000mAh 22.5W", description="USB-C PD.")
    shop[3]["description"] = "65W fast charging."
    chat.session["lastShownProductIds"] = ["Pocket Plus", "Pocket Max"]
    monkeypatch.setattr(service, "storefront_intent", lambda *_: pytest.fail("Paid classification"))
    reply = chat.say("me deken fastma charge venne mokenda")
    assert [p["id"] for p in reply["products"]] == ["Pocket Max"]
    assert "18W" in reply["message"] and "22.5W" in reply["message"]
    assert "65W" not in reply["message"] and not chat.cart
    shop[4].update(name="Xiaomi", description="Input 30W.")
    reply = chat.say("me deken fastma charge venne mokenda")
    assert "30W" not in reply["message"] and not reply["products"]


def test_cheaper_after_recommendation_uses_previous_list(chat, shop, monkeypatch):
    chat.session["lastShownProductIds"] = ["Echo Mini", "Echo Pro"]
    reply = chat.say("me deken mokakda hodama features athin")
    assert reply["products"][0]["id"] == "Echo Pro"
    assert "ANC" in reply["message"]
    monkeypatch.setattr(service, "storefront_intent", lambda *_: pytest.fail("Paid classification"))
    cheaper = chat.say("mita vada ganan adu ekak")
    assert [p["id"] for p in cheaper["products"]] == ["Echo Mini"]
    assert "2,400" in cheaper["message"] and not chat.cart


def test_ai_history_budget_and_privacy(chat, shop, monkeypatch):
    chat.session["recentTurns"] = [
        {"role": "customer", "text": str(i) + "x" * 390, "aiHistoryVersion": 1} for i in range(12)
    ] + [{"role": "customer", "text": "phone 0711234567", "aiHistoryVersion": 1}]
    seen = []
    monkeypatch.setattr(service, "storefront_intent", lambda *args: seen.extend(args[3]) or {})
    chat.say("show earbuds")
    assert 0 < sum(len(t["text"]) for t in seen) <= 1200
    assert seen[-1]["text"].startswith("11") and len(chat.session["recentTurns"]) == 13


def test_ai_gets_previous_options_from_live_catalogue_once(chat, shop, monkeypatch):
    from flask import Flask, g
    from test_chat_conversation import REAL_STOREFRONT_INTENT

    chat.session.update(lastShownProductIds=["Echo Pro"], selectedProductId="Echo Pro",
                        previousShownProductIds=["Echo Mini", "Echo Pro", "removed"])
    shop[2]["name"] = "Renamed Mini"
    prompts = []
    monkeypatch.setattr(service, "storefront_intent", REAL_STOREFRONT_INTENT)
    monkeypatch.setattr(ai_service, "request_ai_text", lambda prompt, **kw: prompts.append(prompt) or
                        '{"intent":"product_question","language":"en"}')
    with Flask(__name__).test_request_context():
        g.whatsapp_pilot = chat.session.get("channel") in service.META_CHAT_CHANNELS
        chat.say("Does it have touch controls?")
    assert '"selected": "Echo Pro"' in prompts[0]
    assert '"previousOptions": ["Renamed Mini"]' in prompts[0]
    assert '"shown":' not in prompts[0] and 'PRODUCTS JUST SHOWN TO CUSTOMER: ["Echo Pro"]' in prompts[0]


def test_power_tie_does_not_invent_winner(chat, shop):
    shop[4]["description"] = "22.5W output."
    chat.session["lastShownProductIds"] = ["Pocket Plus", "Pocket Max"]
    reply = chat.say("which of these charges faster?")
    assert len(reply["products"]) == 2 and "22.5W" in reply["message"]


@pytest.mark.parametrize(("weight", "fee"), [(420, "450.00"), (1001, "550.00"), (2150, "650.00")])
def test_delivery_ends_with_one_viewed_product_quote(chat, shop, monkeypatch, weight, fee):
    from app.services.courier_service import calculate_delivery_fee

    item = shop[5]
    item["weightGrams"] = 250
    item["variants"][0]["weightGrams"] = weight
    courier = {"name": "Koombiyo", "firstKgPriceMinor": 45000, "extraKgPriceMinor": 10000,
               "averageDeliveryDays": 3}
    monkeypatch.setattr(service, "recommend_couriers", lambda db, biz, grams, district: [
        {"courier": courier, "deliveryFeeMinor": calculate_delivery_fee(courier, grams, district), "score": 1}
    ])
    chat.say("Tell me about Pocket Max")
    reply = chat.say("colombo valata delivery kiyada")
    last = reply["message"].splitlines()[-1]
    assert "Pocket Max" in last and f"{weight} g" not in reply["message"] and f"LKR {fee}" in last
    assert "Colombo" in last and "ekak" in last
    assert "Koombiyo" in reply["message"] and "3" in reply["message"]
    assert not chat.cart and chat.state == "browsing"


def test_delivery_keeps_single_recommendation_across_district_prompt(chat, shop):
    shop[5]["weightGrams"] = 460
    chat.say("20000mah ekak ona")
    chat.say("delivery fee?")
    reply = chat.say("Colombo")
    assert "Pocket Max" in reply["message"] and "460 g" not in reply["message"]
    assert not chat.cart


def test_delivery_skips_ambiguous_weights_and_keeps_cart_total(chat, shop):
    shop[5]["variants"].append({"id": "heavy", "availableStock": 2, "weightGrams": 1800})
    shop[5]["weightGrams"] = 400
    chat.say("Tell me about Pocket Max")
    assert "Pocket Max" not in chat.say("delivery fee to Colombo?")["message"]
    shop[5]["variants"].pop()
    chat.session["cart"] = [{"variantId": "Pocket Max-v", "quantity": 3}]
    assert "Pocket Max" not in chat.say("delivery fee to Colombo?")["message"]


def test_semantic_goals_are_read_only_and_scoped(chat, shop, monkeypatch):
    from test_chat_conversation import REAL_STOREFRONT_INTENT
    monkeypatch.setattr(service, "storefront_intent", REAL_STOREFRONT_INTENT)
    result = {"intent": "product_question", "productScope": "shown", "shoppingGoal": "fastest_charge"}
    monkeypatch.setattr(ai_service, "request_ai_text", lambda *a, **k: json.dumps(result))
    chat.session.update(lastShownProductIds=["Pocket Plus", "Pocket Max"])
    assert chat.say("Which will top my phone up sooner?")["products"][0]["id"] == "Pocket Max"
    result["shoppingGoal"] = "cheaper"
    assert chat.say("A little less pricey please")["products"][0]["id"] == "Pocket Plus"
    result.update(shoppingGoal="", requiredFeatures=["anc", "anc", "made up", {}])
    chat.session.update(lastShownProductIds=["Echo Lite", "Echo Pro"])
    assert [p["id"] for p in chat.say("Block the rumble please")["products"]] == ["Echo Pro"]
    assert chat.state == "browsing" and not chat.cart


def test_bus_use_prioritizes_confirmed_anc(chat, shop):
    chat.say("show earbuds")
    reply = chat.say("bus eke yanakota use karanna")
    assert "ANC" in reply["message"] and [p["id"] for p in reply["products"]] == ["Echo Pro"]
    assert not chat.cart


def test_checkout_product_interruptions_do_not_become_contact_details(chat, shop, monkeypatch):
    cart = [{"variantId": "Echo Pro-v", "quantity": 1}]
    chat.session.update(cart=cart, state="collecting-address", customerDraft={"name": "Test customer"})
    monkeypatch.setattr(service, "generate_product_answer", lambda *a: pytest.fail("private checkout"))
    for q, fact in [("Does this have ANC?", "Active noise cancellation"), ("playback eka kochchara?", "8 hours with ANC off"),
                    ("Does it support GPS?", "listing")]:
        reply = chat.say(q)
        assert fact in reply["message"] and chat.state == "collecting-address"
        assert chat.session["customerDraft"] == {"name": "Test customer"} and chat.cart == cart
    chat.say("hari order eka continue karamu")
    assert chat.state == "collecting-address" and chat.session["customerDraft"] == {"name": "Test customer"}
    chat.say("12 Lake Road")
    assert chat.state == "collecting-district"


def test_previous_colour_and_pair_are_read_only(chat, shop):
    shop[0]["colourName"] = "Black"
    chat.session.update(lastShownProductIds=["Echo Pro"], previousShownProductIds=["Echo Pro", "Echo Lite"])
    assert chat.say("kalin pennapu black eka")["product"]["id"] == "Echo Lite"
    assert {p["id"] for p in chat.say("mekai ara ekai athara venasa")["products"]} == {"Echo Pro", "Echo Lite"}
    assert not chat.cart


def test_remove_budget_before_recommending(chat, shop):
    chat.say("earbuds below 2000")
    reply = chat.say("ganan ganak na hodama eka denna")
    assert [p["id"] for p in reply["products"]] == ["Echo Pro"]
    assert not chat.cart


def test_usage_and_knowledge_gaps_are_bounded_and_exclude_private_text(chat, shop, monkeypatch):
    from flask import Flask
    from test_chat_conversation import REAL_STOREFRONT_INTENT
    import httpx

    app = Flask(__name__)
    app.config.update(AI_PROVIDER="groq", AI_API_KEY="fake", AI_MODEL="pilot", AI_TIMEOUT_SECONDS=3,
                      SHOPPING_RATES='{"groq/pilot":[1,2]}')
    monkeypatch.setattr(service, "storefront_intent", REAL_STOREFRONT_INTENT)
    def model(*args, **kwargs):
        return httpx.Response(200, request=httpx.Request("POST", "https://example.test"), json={
            "choices": [{"message": {"content": '{"intent":"product_question","language":"en"}'}}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 5}})
    monkeypatch.setattr(ai_service.httpx, "post", model)
    chat.session.update(listingGaps=["old"] * 20, shoppingMetrics={"latencyMs": [10] * 30})
    with app.test_request_context():
        chat.say("Does Echo Lite have GPS? private-test")
    metrics = chat.session["shoppingMetrics"]
    assert metrics["tokens"] == 35 and metrics["microUSD"] == 40 and len(metrics["latencyMs"]) == 30
    assert chat.session["listingGaps"][-1] == "Echo Lite · gps" and len(chat.session["listingGaps"]) == 20
    assert "private-test" not in str(metrics) + str(chat.session["listingGaps"])


def test_cheapest_anc_and_model_followup_after_unrelated_cards(chat, shop):
    shop[0]["name"] = "Lenovo GM2 pro"
    shop[1].update(name="Anker Soundcore R60i NC", description="Adaptive ANC up to 52 dB.")
    shop[2].update(name="Anker Soundcore P30i", description="Active noise cancellation (ANC).")
    chat.session.update(lastShownProductIds=["Echo Lite"], lastCategoryShown="Earbuds")
    reply = chat.say("mata ganan aduma anc thiyena ekak ewanna", intent="recommend_product",
                     productScope="shown", requiredFeatures=["anc"], language="si")
    assert [p["id"] for p in reply["products"]] == ["Echo Mini"], reply["message"]
    assert "ANC" in reply["message"] and "2,400" in reply["message"]
    reply = chat.say("r60i eke anc nadda", intent="product_question", productScope="shown", language="si")
    assert reply["action"] == "product-answer", reply["message"]
    assert reply["product"]["id"] == "Echo Pro" and "52 dB" in reply["message"]
    assert not reply.get("offerSeller") and not chat.cart


@pytest.fixture
def banks(shop):
    shop[3].update(name="Xiaomi 20,000mAh", description="20000mAh. 18W.")
    shop[4].update(name="ASPOR A337 30,000mAh 22.5W Fast Charging Power Bank", description="30,000 mAh. 22.5W output.")
    shop[5].update(name="ASPOR A336 20,000mAh 22.5W Fast Charging Power Bank")
    return shop[3:6]


def test_capacity_comparison_remembers_two_individually_viewed_models(chat, banks):
    for item in banks[1:]:
        chat.say("Tell me about " + item["name"])
    chat.session["lastShownProductIds"] = ["Pocket Max"]
    reply = chat.say("mata 30000 ekei 20000 ekei comparison ekak ewanna puluwanda",
                     intent="compare_products", productScope="shown", language="si")
    assert [p["id"] for p in reply["products"]] == ["Pocket Plus", "Pocket Max"], reply["message"]
    assert "A337" in reply["message"] and "A336" in reply["message"]
    assert not chat.cart


def test_capacity_comparison_continues_after_brand_clarification(chat, banks):
    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    chat.session.update(lastShownProductIds=["Pocket Max"], lastCategoryShown="PowerBanks")
    reply = chat.say("mata 30000 ekei 20000 ekei comparison ekak ewanna puluwanda",
                     intent="compare_products", productScope="shown", language="si")
    assert {p["id"] for p in reply["products"]} == {"Pocket Plus", "Pocket Go"}
    reply = chat.say("Aspor 30000mah one", intent="start_order", quantity=1)
    assert [p["id"] for p in reply["products"]] == ["Pocket Plus", "Pocket Max"]
    assert "A337" in reply["message"] and "A336" in reply["message"]
    assert not chat.cart and chat.state == "browsing"


def test_model_denial_beats_unrelated_positive_card(chat, shop):
    shop[0].update(name="Anker Soundcore R60i NC", description="ANC: No. ENC for calls.")
    chat.session.update(lastShownProductIds=["Echo Pro"])
    reply = chat.say("r60i eke anc nadda", intent="product_question", productScope="shown", language="si")
    assert reply["product"]["id"] == "Echo Lite"
    assert "ANC na." in reply["message"], reply["message"]


def test_capacity_comparison_uses_previous_cards_and_skips_missing_models(chat, banks):
    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    chat.session.update(lastShownProductIds=["Pocket Max"], previousShownProductIds=["Pocket Plus", "Pocket Max"])
    reply = chat.say("compare 30000 and 20000", intent="compare_products")
    assert [p["id"] for p in reply["products"]] == ["Pocket Plus", "Pocket Max"]
    reply = chat.say("compare 40000mah and 20000mah", intent="compare_products")
    assert "40,000 mAh" in reply["message"] and not reply.get("products")
    assert not chat.session.get("pendingCapacityComparison") and not chat.cart


def test_capacity_comparison_remembers_single_search_result(chat, banks):
    banks[0].update(name="Xiaomi 10000mAh", description="10,000 mAh.")
    chat.session.update(lastCategoryShown="PowerBanks")
    for capacity, expected in [(30000, "Pocket Plus"), (20000, "Pocket Max")]:
        reply = chat.say(f"{capacity}mah ekak ona")
        assert [p["id"] for p in reply["products"]] == [expected]
    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    reply = chat.say("mata 30000 ekei 20000 ekei comparison ekak ewanna puluwanda")
    assert [p["id"] for p in reply["products"]] == ["Pocket Plus", "Pocket Max"]
    assert "22.5W" in reply["message"] and not chat.cart


def test_cheapest_anc_keeps_feature_on_price_followups(chat, shop):
    chat.session.update(lastShownProductIds=["Echo Lite"], lastCategoryShown="Earbuds")
    reply = chat.say("mata ganan aduma anc thiyena ekak ewanna")
    assert [p["id"] for p in reply["products"]] == ["Echo Pro"]
    cheaper = chat.say("mita vada ganan adu ekak")
    assert "ANC" in cheaper["message"] and not cheaper.get("products")
    assert not chat.say("3000 wenakan balanna").get("products")
    assert [p["id"] for p in chat.say("5000 wenakan balanna")["products"]] == ["Echo Pro"]
    assert len(chat.say("show power banks")["products"]) == 3
    assert not chat.cart


def test_more_after_cheapest_anc_respects_price_and_feature(chat, shop):
    shop[2]["description"] = "ANC for music."
    reply = chat.say("cheapest earbuds with ANC below Rs 4000")
    assert [p["id"] for p in reply["products"]] == ["Echo Mini"]
    assert not chat.say("show more").get("products")
    assert not chat.cart


def tap_product(chat, item):
    meta = chat.session.get("channel") in {"whatsapp", "messenger"}
    payload = {"message": "show selected product"} if meta else {
        "message": "Tell me about " + item["name"], "overviewProductId": item["id"],
    }
    return service.answer_public_message(
        FakeBusinessDatabase(chat.bank), "session-1", "token", payload,
        whatsapp_product_id=item["id"] if meta else None, whatsapp_button=meta,
    )


def test_tapping_comparison_choice_completes_pair_once(chat, banks):
    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    chat.session.update(lastShownProductIds=["Pocket Max"], lastCategoryShown="PowerBanks")
    chat.say("compare 30000 and 20000")
    reply = tap_product(chat, banks[1])
    assert [p["id"] for p in reply["products"]] == ["Pocket Plus", "Pocket Max"]
    assert "A337" in reply["message"] and "A336" in reply["message"]
    assert not chat.session.get("pendingCapacityComparison") and not chat.cart
    assert tap_product(chat, banks[1])["action"] == "show-product"


@pytest.mark.parametrize("reason", ["expired", "different-model", "capacity-changed"])
def test_comparison_tap_rechecks_choice_and_catalogue(chat, banks, reason):
    from datetime import datetime, timedelta, timezone

    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    chat.session.update(lastShownProductIds=["Pocket Max"], lastCategoryShown="PowerBanks")
    prompt = chat.say("compare 30000 and 20000")
    assert prompt["action"] == "choose-comparison"
    if reason == "expired":
        chat.session["pendingCapacityComparison"]["expiresAt"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    if reason == "capacity-changed":
        banks[1].update(name="ASPOR A337 10000mAh", description="10000mAh.")
    reply = tap_product(chat, banks[2] if reason == "different-model" else banks[1])
    if reason == "capacity-changed":
        assert "30,000 mAh" in reply["message"] and not reply["products"]
    else:
        assert reply["action"] == "show-product"
    assert not chat.cart and not chat.session.get("pendingCapacityComparison")


@pytest.mark.parametrize("choice", ["2", "2nd", "second one", "deweni eka", "දෙවෙනි එක", "இரண்டாவது"])
def test_comparison_position_uses_offered_order(chat, banks, shop, choice, monkeypatch):
    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    chat.session.update(lastShownProductIds=["Pocket Max"], lastCategoryShown="PowerBanks")
    prompt = chat.say("compare 30000 and 20000")
    assert [p["id"] for p in prompt["products"]] == ["Pocket Go", "Pocket Plus"]
    shop.reverse()
    monkeypatch.setattr(service, "storefront_intent", lambda *args: pytest.fail("local choice"))
    reply = chat.say(choice)
    assert [p["id"] for p in reply["products"]] == ["Pocket Plus", "Pocket Max"]
    assert not chat.cart and not chat.session.get("pendingCapacityComparison")


def test_comparison_retry_after_invalid_position(chat, banks):
    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    chat.session.update(lastShownProductIds=["Pocket Max"], lastCategoryShown="PowerBanks")
    chat.say("compare 30000 and 20000")
    assert chat.say("3")["action"] == "choose-comparison"
    reply = chat.say("1")
    assert [p["id"] for p in reply["products"]] == ["Pocket Go", "Pocket Max"]
    assert not chat.cart


def test_comparison_does_not_reuse_listing_for_other_capacity(chat, banks):
    banks[1]["description"] += " Also available as a 20,000mAh model."
    chat.session.update(lastShownProductIds=["Pocket Plus"], lastCategoryShown="PowerBanks")
    reply = chat.say("compare 30000 and 20000")
    assert reply["action"] == "choose-comparison"
    assert {p["id"] for p in reply["products"]} == {"Pocket Go", "Pocket Max"}


def test_explicit_purchase_interrupts_pending_comparison(chat, banks):
    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    chat.session.update(lastShownProductIds=["Pocket Max"], lastCategoryShown="PowerBanks")
    chat.say("compare 30000 and 20000")
    reply = chat.say("I want to order " + banks[1]["name"], intent="start_order")
    assert reply["action"] == "collect-item-quantity", reply["message"]
    assert not chat.session.get("pendingCapacityComparison")


def test_comparison_removed_option_never_shifts_to_another_model(chat, banks, shop):
    banks[0].update(name="Xiaomi 30000mAh", description="30,000 mAh.")
    chat.session.update(lastShownProductIds=["Pocket Max"], lastCategoryShown="PowerBanks")
    assert "1–2" in chat.say("compare 30000 and 20000")["message"]
    shop.remove(banks[0])
    reply = chat.say("1")
    assert not reply["products"] and not chat.cart
    assert not chat.session.get("pendingCapacityComparison")
