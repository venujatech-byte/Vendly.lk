import pytest

from app.core.errors import ApiError
from app.services.public_chat_service import answer_public_message, normalize_chat_cart
from test_chat_conversation import FakeBusinessDatabase, chat


@pytest.mark.parametrize("value", [1.5, "2.5", True])
def test_draft_cart_rejects_fractional_or_non_numeric_quantities(value):
    with pytest.raises(ApiError, match="whole number") as error:
        normalize_chat_cart([{"variantId": "v-buds", "quantity": value}])
    assert error.value.status_code == 422


def test_combined_draft_variants_keep_exact_counts_instead_of_clipping():
    with pytest.raises(ApiError, match="cannot exceed 999"):
        normalize_chat_cart([{"variantId": "v-buds", "quantity": value} for value in (900, 100)])
    assert normalize_chat_cart([{"variantId": "v-buds", "quantity": value} for value in (900, 99)]) == [
        {"variantId": "v-buds", "quantity": 999},
    ]


def test_invalid_supplied_draft_leaves_the_existing_chat_cart_unchanged(chat):
    original = [{"variantId": "v-buds", "quantity": 2}]
    chat.session["cart"] = original
    with pytest.raises(ApiError, match="whole number"):
        answer_public_message(FakeBusinessDatabase(chat.bank), "session-1", "token", {
            "message": "Order these", "cart": [{"variantId": "v-buds", "quantity": 1.5}],
        })
    assert chat.cart == original
