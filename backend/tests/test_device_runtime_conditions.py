"""Seller-quoted device runtime with exact model, slot and setting evidence."""
from unittest.mock import patch

import pytest

from app.services.shopping_device_runtime import device_question
from scripts import replay_lk_storefront as route


def product(key, name, description, *, note=""):
    return {"id": key, "name": name, "categoryName": "Fictional Fans", "description": description,
            "aiDescription": note, "sellingPriceMinor": 419050, "availableStock": 1, "variants": []}


DESK = product("desk", "Savi Desk Fan",
               "Savi Desk Fan runs up to 9 hours on the lowest setting. It can run while connected to USB power.",
               note="Savi Desk Fan runs for 9 hours at full speed.")
CLIP = product("clip", "Savi Clip Fan",
               "Savi Clip Fan runs up to 6 hours on its lowest setting. Savi Clip Fan does not run while charging.")
MINI = product("mini", "Savi Mini Fan", "A 6,000 mAh battery is supplied. It takes up to 5 hours to recharge.",
               note="Savi Mini Fan can run for 12 hours at full speed.")


class IsolatedRuntimeReplay(route.Replay):
    def __enter__(self):
        super().__enter__()
        self.external = []
        for name in ("storefront_intent", "generate_catalogue_answer", "conversation_language",
                     "translate_chat_message", "sync_ai_failure_notification", "notify_seller_attention"):
            def unexpected(*_args, method=name, **_kwargs):
                self.external.append(method)
                raise AssertionError(f"{method} cannot run for this device answer")
            self.stack.enter_context(patch.object(self.service, name, unexpected))
        return self


def check(question, required, forbidden=(), *, locale="en", products=(DESK, CLIP, MINI),
          shown=("desk", "clip"), previous=("mini", "desk"), selected="desk"):
    fixture = {"business": {"name": "Fictional Fans"}, "products": list(products), "selectedProductId": selected,
               "shownProductIds": list(shown), "previousShownProductIds": list(previous),
               "cart": [{"variantId": "fixture-cart", "quantity": 1}],
               "customerDraft": {"deliveryNote": "unchanged"}, "facts": {"source": "Fixture seller descriptions."}}
    case = {"id": "runtime", "locale": locale, "intent": "runtime", "question": question,
            "fixture": "runtime", "signature": "runtime", "expect": {
                "outcome": "supported", "facts": ["source"], "mutation": "none", "actions": ["conversation"],
                "allText": list(required), "noneText": list(forbidden), "currentProductId": selected,
            }}
    with IsolatedRuntimeReplay() as run:
        result = run.case(case, fixture)
        session = run.store.documents[route.SESSION_DOC]
        assert session["lastShownProductIds"] == list(shown)
        assert session["previousShownProductIds"] == list(previous)
        assert session["selectedProductId"] == selected
        assert session["cart"] == fixture["cart"] and session["customerDraft"] == fixture["customerDraft"]
        assert not session.get("recentTurns")
        assert not any(flag in session for flag in ["availabilityOffer", "whatsappPendingHandoff"])
    assert result["passed"], result
    assert all(text in result["reply"] for text in required)
    assert run.external == []
    return result


@pytest.mark.parametrize(("question", "locale", "required", "forbidden"), [
    ("How long does the Savi Desk Fan run at low speed?", "en",
     ["up to 9 hours on the lowest setting"], ["LKR", "full speed"]),
    ("How long does the Savi Desk Fan run at full speed?", "en",
     ["I don’t see a runtime for that setting"], ["9 hours", "full speed runs"]),
    ("Savi Desk Fan එකේ අඩුම වේගය runtime එක කීයද?", "si",
     ["up to 9 hours on the lowest setting"], ["LKR", "6 hours"]),
    ("Savi Desk Fan එකේ උපරිම වේගය runtime එක කීයද?", "si",
     ["ඒ වේගයට ධාවන කාලය listing එකේ සඳහන් වෙලා නැහැ."], ["9 hours"]),
    ("Savi Desk Fan eke runtime eka low setting eke kiyada?", "si-Latn",
     ["up to 9 hours on the lowest setting"], ["LKR", "full speed"]),
    ("Savi Desk Fan eke runtime eka full speed eke kiyada?", "si-Latn",
     ["E setting eke runtime eka listing eke sadahan wela na."], ["9 hours"]),
    ("Savi Desk Fan குறைந்த வேகத்தில் இயங்கும் நேரம் எவ்வளவு?", "ta",
     ["up to 9 hours on the lowest setting"], ["LKR", "6 hours"]),
    ("Savi Desk Fan அதிக வேகத்தில் இயங்கும் நேரம் எவ்வளவு?", "ta",
     ["அந்த அமைப்பில் இயங்கும் நேரம் பட்டியலில் குறிப்பிடவில்லை."], ["9 hours"]),
])
def test_exact_model_and_requested_setting_replayed_in_four_locales(question, locale, required, forbidden):
    result = check(question, required, forbidden, locale=locale)
    assert result["replyLanguage"] == ("si" if locale == "si-Latn" else locale)


def test_cited_low_speed_figure_does_not_become_a_high_speed_guarantee():
    check("Does Savi Desk Fan run 9 hours at full speed?",
          ["up to 9 hours on the lowest setting", "don’t see runtime for the other requested setting"],
          ["9 hours at full speed"])


def test_measured_runtime_cannot_be_inferred_from_capacity_charge_time_or_derived_copy():
    check("How long does the Savi Mini Fan run at full speed?",
          ["I don’t see a runtime for that setting"], ["5 hours", "12 hours", "6,000 mAh"])


def test_explicit_numbered_setting_is_not_the_lowest_setting_alias():
    check("What is the runtime of Savi Desk Fan at setting 2?",
          ["I don’t see a runtime for that setting"], ["9 hours"])


def test_primary_same_setting_conflict_cannot_be_resolved_by_the_cited_buyer_value():
    conflict = product("desk", "Savi Desk Fan", "It runs up to 9 hours on the lowest setting. "
                       "It runs up to 7 hours on the lowest setting.")
    check("Does Savi Desk Fan run 9 hours at the lowest setting?",
          ["I don’t see a runtime for that setting"], ["9 hours", "7 hours"], products=(conflict,))


def test_attached_limitation_is_retained_and_not_a_maximum_speed_result():
    conditional = product("desk", "Savi Desk Fan", "The runtime is up to 9 hours. "
                          "Only at the lowest setting with oscillation off.")
    check("How long does Savi Desk Fan run at the lowest setting?",
          ["up to 9 hours", "Only at the lowest setting with oscillation off."], products=(conditional,))


def test_newest_second_uses_raw_slot_even_when_first_is_removed_and_selection_is_older():
    check("දැන් පෙන්නපු දෙවැනි fan එකේ lowest setting එකේ runtime එක කීයද? කලින් තෝරපු එක නෙමෙයි.",
          ["Savi Clip Fan", "up to 6 hours", "lowest setting"], ["9 hours", "LKR"], locale="si",
          shown=("removed-first", "clip"), previous=("mini", "desk"))


def test_removed_raw_slot_does_not_renumber_cards_or_fall_back_to_selected():
    check("How long does the first fan you just showed run at the lowest setting?",
          ["Which recently shown item did you mean?"], ["6 hours", "9 hours"], shown=("removed-first", "clip"))


def test_current_slot_and_a_different_exact_model_do_not_silently_select_either():
    check("What is the lowest setting runtime of Savi Desk Fan, the second fan you just showed?",
          ["Which recently shown item did you mean?"], ["9 hours", "6 hours"])


def test_previous_ordinal_does_not_reinterpret_the_current_list_or_selection():
    check("How long does the second fan from the earlier list run at low speed?",
          ["Which recently shown item did you mean?"], ["9 hours", "6 hours"])


def test_negated_model_is_not_used_as_the_buyer_referent():
    check("Not Savi Desk Fan. How long does it run at low speed?",
          ["Which exact model did you mean?"], ["9 hours"])


def test_other_model_in_same_description_and_its_pronoun_followup_do_not_supply_runtime():
    product_with_foreign_evidence = product("desk", "Savi Desk Fan", "Savi Clip Fan runs up to 6 hours on its lowest setting. "
                                            "It runs up to 7 hours at maximum speed.")
    check("How long does Savi Desk Fan run at full speed?", ["I don’t see a runtime for that setting"],
          ["Savi Clip Fan", "6 hours", "7 hours"], products=(product_with_foreign_evidence, CLIP))


def test_unlisted_named_device_in_description_is_not_the_requested_device():
    unrelated = product("desk", "Savi Desk Fan", "Rival Pocket Fan runs up to 10 hours at full speed. "
                        "It can run while charging.")
    check("How long does Savi Desk Fan run at full speed?", ["I don’t see a runtime for that setting"],
          ["Rival Pocket Fan", "10 hours"], products=(unrelated,))


def test_charging_and_running_on_usb_power_are_distinct_conditions():
    check("Can Savi Desk Fan run while charging?", ["I don’t see whether this model can run under that power condition"],
          ["run while connected to USB power", "can run while charging"])
    check("Can Savi Desk Fan run while connected to USB power?", ["can run while connected to USB power"],
          ["can run while charging"])
    check("Can Savi Clip Fan operate while charging?", ["does not run while charging"],
          ["6 hours", "connected to USB power"])


def test_runtime_while_charging_cannot_be_inferred_from_ordinary_battery_run_time():
    check("What is the runtime of Savi Clip Fan while charging?",
          ["I don’t see a runtime for that setting"], ["6 hours"])


@pytest.mark.parametrize("question", [
    "Add this fan to my cart. Does it run while charging?",
    "I want to buy Savi Desk Fan. Does it run while charging?",
    "Show a fan below LKR 4,000 with 9 hours runtime at low speed.",
    "Does Savi Desk Fan have a 6,000 mAh battery?",
    "How many watts can the power socket supply?",
])
def test_price_purchase_and_capacity_are_not_runtime_dispatch(question):
    assert device_question(question) is None


@pytest.mark.parametrize("question", [
    "Does the Savi Desk Fan take 5 hours to fully charge at low speed?",
    "Does the Savi Desk Fan recharge in 12 hours at low speed?",
    "What is the charge time of the Savi Desk Fan on USB?",
    "How long does the Savi Desk Fan run at low speed and how long does it take to charge?",
])
def test_charge_time_and_compound_turns_do_not_take_the_runtime_shortcut(question):
    assert device_question(question) is None


def test_charge_duration_does_not_attach_to_the_run_verb_in_the_same_statement():
    misleading = product("desk", "Savi Desk Fan", "Savi Desk Fan charges in 12 hours and runs at low speed.")
    check("How long does the Savi Desk Fan run at low speed?", ["I don’t see a runtime for that setting"],
          ["12 hours"], products=(misleading,))


def test_published_test_conditions_are_retained_with_the_original_upper_bound():
    conditional = product("desk", "Savi Desk Fan", "Savi Desk Fan runs up to 9 hours on the lowest setting. "
                          "Tested with oscillation off. Measured at room temperature.")
    check("How long does the Savi Desk Fan run at the lowest setting?",
          ["up to 9 hours on the lowest setting", "Tested with oscillation off.", "Measured at room temperature."],
          ["at full speed", "guaranteed"], products=(conditional,))


def test_unlisted_rival_without_a_duration_in_its_first_sentence_does_not_lend_its_pronoun():
    rival = product("desk", "Savi Desk Fan", "Rival Pocket Fan has an upgraded motor. "
                    "It runs up to 10 hours at low speed. Savi Desk Fan runs up to 7 hours at medium speed.")
    check("How long does the Savi Desk Fan run at low speed?", ["I don’t see a runtime for that setting"],
          ["Rival Pocket Fan", "10 hours", "7 hours"], products=(rival,))
    check("How long does the Savi Desk Fan run at medium speed?", ["up to 7 hours at medium speed"],
          ["Rival Pocket Fan", "10 hours"], products=(rival,))


def test_equal_figures_with_inconsistent_bounds_are_not_two_confirmations():
    conflict = product("desk", "Savi Desk Fan", "Savi Desk Fan runs up to 9 hours at low speed. "
                       "Savi Desk Fan runs for at least 9 hours at low speed.")
    check("How long does the Savi Desk Fan run at low speed?", ["I don’t see a runtime for that setting"],
          ["9 hours"], products=(conflict,))


def test_known_card_is_not_reinterpreted_as_older_card_with_different_test_conditions():
    check("What is the runtime of the second fan you just showed at full speed?",
          ["Savi Clip Fan", "I don’t see a runtime for that setting"], ["Savi Desk Fan", "6 hours", "9 hours"],
          shown=("desk", "clip"), previous=("clip", "desk"))


@pytest.mark.parametrize("question", [
    "How long does the Savi Desk Fan battery last in general?",
    "Fern Sports Watch eke battery life with GPS gana listing eke monawada kiyanne?",
    "Piko Bike Light eke runtime at full brightness gana listing eke monawada kiyanne?",
    "How loud is the Savi Desk Fan after 9 hours at low speed?",
    "Does the Savi Desk Fan have a sleep timer of 9 hours at low speed?",
])
def test_unbound_usage_axis_and_unrelated_timed_features_leave_existing_routes(question):
    assert device_question(question) is None
