"""Name the fact the customer requested, not an unrelated measurement."""
from unittest.mock import Mock

import pytest

from app import create_app
from app.services import public_chat_service as service
from test_chat_conversation import FakeBusinessDatabase, catalogue, chat


@pytest.fixture
def listing(chat, monkeypatch):
    product = catalogue()[0]
    product.update(name="Mihi Grain Paper", description="Cold-pressed watercolour paper. Paper weight: 300 gsm.")
    chat.session["selectedProductId"] = product["id"]
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.api.public.get_firestore_client", lambda: FakeBusinessDatabase({}))
    monkeypatch.setattr(service, "session_catalog", lambda *_: {"business": {"name": "Fixture"}, "products": [product]})
    app = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"})
    client = app.test_client()

    def ask(question):
        response = client.post(
            "/api/v1/public/chat/sessions/session-1/messages",
            headers={"X-Chat-Session-Token": "fixture-token"},
            json={"message": question, "cart": []},
        )
        assert response.status_code == 200
        return response.get_json()

    return ask, product, chat


@pytest.mark.parametrize("prompt,expected", [
    ("Is the cotton percentage on the listing?", "The listing doesn’t say what percentage is cotton."),
    ("කඩදාසිය cotton percentage එක 100% ද කියලා සඳහන් ද?", "Cotton ප්‍රතිශතය listing එකේ සඳහන් කරලා නැහැ."),
    ("Paper eke cotton percentage eka kiyada?", "Cotton percentage eka listing eke sadahan karala na."),
    ("பருத்தி எத்தனை சதவீதம்?", "பருத்தி எத்தனை சதவீதம் என்று பட்டியலில் குறிப்பிடவில்லை."),
])
def test_paper_weight_does_not_answer_unknown_cotton_percentage(listing, prompt, expected):
    ask, _, chat = listing
    answer = ask(prompt)
    assert answer["action"] == "product-answer" and answer["message"] == expected
    assert "300 gsm" not in answer["message"] and not chat.cart


def test_published_composition_keeps_the_exact_seller_fact(listing):
    ask, product, chat = listing
    product["description"] += " Cotton content: 25% cotton. The balance is cellulose."
    product["aiDescription"] = "Cotton content: 100% cotton."
    reply = ask("What percentage of cotton is it?")
    assert "25% cotton" in reply["message"] and "300 gsm" not in reply["message"] and not chat.cart
    assert "100% cotton" not in reply["message"]


def test_the_box_list_does_not_invent_an_unlisted_charger(listing):
    ask, product, chat = listing
    product["description"] = "In the box: writing pad, cable and quick guide. Power adapter sold separately."
    reply = ask("Does it come with a charger?")
    assert "cable and quick guide" in reply["message"]
    assert "can’t confirm whether the charger" in reply["message"]
    assert reply["action"] == "product-answer" and not chat.cart


def test_published_box_contents_remain_exact(listing):
    ask, product, _ = listing
    product["description"] = "In the box: paper pack and quick guide (cable not included)."
    reply = ask("What’s in the box?")
    assert reply["message"] == product["description"]


def test_charger_brand_uncertainty_is_not_a_purchase_request(listing):
    ask, product, chat = listing
    product.update(name="P-41R", description="Charges by USB-C. 12 W maximum input.")
    reply = ask("P-41R එකට එකම brand එකේ wall charger එකක් ගන්න ඕන කියලා කියලා තියෙනවද?")
    assert reply["action"] == "product-answer" and "charger brand" in reply["message"]
    assert reply["state"] == "browsing" and not chat.cart and not chat.session.get("orderId")


def test_connector_question_preserves_product_requirement_without_claiming_fit(listing):
    ask, product, chat = listing
    product.update(name="Type-C Cable", description="USB-C at both ends. Video requires a compatible host.")
    reply = ask("මට වෙනත් port හැඩයක් තියෙන laptop එකක්. Type-C Cable එක ගැළපෙනවද කියලා කියන්න මොන දෙකෙළවරද පළවෙනියට හඳුනාගන්න ඕන?")
    assert reply["action"] == "product-answer" and "USB-C at both ends" in reply["message"]
    assert "ගැළපෙනවද කියලා තහවුරු කරන්න බැහැ" in reply["message"]
    assert reply["state"] == "browsing" and not chat.cart


def test_positive_cart_command_is_not_reclassified_as_technical_help():
    from app.services.shopping_specific_facts import is_pre_purchase_technical_question
    assert not is_pre_purchase_technical_question("Please add the USB-C charger to my cart. Is it compatible?")
    assert not is_pre_purchase_technical_question("I want to order AA Batteries?")
    assert not is_pre_purchase_technical_question("Please order an Ice Pack for me?")


def test_included_accessory_question_never_overrides_explicit_cart_or_warranty():
    from app.services.shopping_specific_facts import requested_specific_fact
    assert not requested_specific_fact("Please add the device to my cart. Is the lock included in the price?")
    assert not requested_specific_fact("Warranty question: Is the battery included in the price?")
    assert requested_specific_fact("Does the cooler come with an ice pack included in the price?") == ("box", "ice pack")


@pytest.mark.parametrize("question,description,grounded", [
    ("පිටිපස්සේ light එකට battery එක වෙනම ගන්න ඕනද?", "The rear light battery is sold separately.", "battery"),
    ("single queen එක unpack කළාම iron කරගන්න ඕනද crease-proof ද?", "Queen cotton blend in Sage.", None),
    ("Cane Lunch Cooler එකේ ice pack එකත් මිලට ඇතුළත්ද, වෙනම ගන්න ඕනද?",
     "In the box: cooler and divider. Ice pack sold separately.", "Ice pack sold separately"),
])
def test_accessory_or_condition_questions_do_not_start_purchase(listing, question, description, grounded):
    ask, product, chat = listing
    if "Cooler" in question:
        product["name"] = "Cane Lunch Cooler"
    product["description"] = description
    reply = ask(question)
    assert reply["state"] == "browsing" and not chat.cart and not chat.session.get("pendingVariantId")
    if grounded:
        assert grounded in reply["message"]



def test_published_tip_sizes_do_not_prove_the_box_contents(listing):
    ask, product, chat = listing
    product["description"] = "Silicone ear tips come in small, medium and large."
    reply = ask("Which ear tips come in the box?")
    assert "Silicone ear tips come in small, medium and large." in reply["message"]
    assert "can’t confirm" in reply["message"]
    assert reply["state"] == "browsing" and not chat.cart


def test_explicitly_supplied_laces_are_evidence_not_assumptions(listing):
    ask, product, chat = listing
    product["description"] = "A spare pair of laces is supplied."
    reply = ask("Do extra laces come with it?")
    assert reply["message"] == "A spare pair of laces is supplied."
    assert reply["state"] == "browsing" and not chat.cart
