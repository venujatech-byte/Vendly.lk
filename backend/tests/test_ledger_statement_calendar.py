"""Verify seller ledger and its actual spreadsheet use Colombo calendar boundaries."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import Mock

from openpyxl import load_workbook
import pytest

from app import create_app
from firestore_memory import MemoryFirestore
from scripts.replay_lk_storefront import offline_sockets


SHOP = "businesses/ledger-day-fixture"
API = f"/api/v1/{SHOP}/analytics"
AUTH = {"Authorization": "Bearer synthetic-seller-only"}
DAY_START = datetime(2026, 11, 30, 18, 30, tzinfo=timezone.utc)
DAY_END = DAY_START + timedelta(days=1)
MONTH_END = datetime(2026, 12, 31, 18, 30, tzinfo=timezone.utc)
MICROSECOND = timedelta(microseconds=1)


@pytest.fixture
def ledger_seller(monkeypatch):
    store = MemoryFirestore()
    store.put(SHOP, {"name": "Fictional shop", "timezone": "Asia/Colombo"})
    store.put(f"{SHOP}/members/fixture-seller", {"role": "owner", "status": "active"})
    sale_date = DAY_START - timedelta(days=2)
    store.put(f"{SHOP}/orders/real-return", {
        "orderNumber": "FIX-RETURN", "fulfilmentStatus": "returned", "totalAmountMinor": 1001,
        "paymentMethod": "cod", "paymentStatus": "unpaid", "createdAt": sale_date,
        "statusHistory": [{"to": "returned", "changedAt": DAY_START}],
        "updatedAt": DAY_START + timedelta(days=4),
    })
    store.put(f"{SHOP}/orders/legacy-return", {
        "orderNumber": "FIX-UNDATED-RETURN", "fulfilmentStatus": "returned", "totalAmountMinor": 1003,
        "paymentMethod": "cod", "paymentStatus": "unpaid", "createdAt": sale_date,
        "updatedAt": DAY_START + timedelta(hours=2),
    })
    store.put(f"{SHOP}/shopSales/voided", {
        "saleNumber": "FIX-SHOP-VOID", "status": "voided", "paymentMethod": "cash", "totalAmountMinor": 304,
        "createdAt": sale_date, "voidedAt": DAY_END - MICROSECOND,
    })
    for key, moment, amount in (
        ("FIX-CASH-BEFORE", DAY_START - MICROSECOND, 101),
        ("FIX-CASH-START", DAY_START, 102),
        ("FIX-CASH-LAST", DAY_END - MICROSECOND, 103),
        ("FIX-CASH-NEXT-DAY", DAY_END, 104),
        ("FIX-CASH-JAN", MONTH_END, 105),
        ("FIX-CASH-DATE-ONLY", "2026-12-01", 106),
        ("FIX-CASH-INVALID", "2026-12-01 unknown", 107),
        ("FIX-CASH-OFFSET", "2026-12-01T00:12:00+05:30", 108),
    ):
        store.put(f"{SHOP}/ledgerEntries/{key}", {
            "reference": key, "direction": "credit", "amountMinor": amount, "createdAt": moment,
        })
    monkeypatch.setattr("app.initialize_firebase", Mock())
    monkeypatch.setattr("app.core.config.load_dotenv", Mock())
    monkeypatch.setattr("app.core.auth.firebase_auth.verify_id_token", Mock(return_value={"uid": "fixture-seller"}))
    monkeypatch.setattr("app.core.authorization.get_firestore_client", lambda: store.client)
    monkeypatch.setattr("app.api.analytics.get_firestore_client", lambda: store.client)
    network = Mock()
    with offline_sockets(network):
        app = create_app({"TESTING": True, "AI_PROVIDER": "none", "RATELIMIT_STORAGE_URI": "memory://"})
        yield app.test_client(), store
    network.assert_not_called()


def _xlsx(client, **params):
    response = client.get(f"{API}/ledger-export.xlsx", headers=AUTH, query_string=params)
    assert response.status_code == 200
    with BytesIO(response.data) as contents:
        workbook = load_workbook(contents, read_only=True, data_only=True)
        try:
            return list(workbook.active.values)
        finally:
            workbook.close()


def _references(rows):
    return {row[1] for row in rows[1:]}


def test_seller_export_places_actual_midnight_reversal_and_cash_in_colombo_day_and_month(ledger_seller):
    client, store = ledger_seller
    before = deepcopy(store.documents)
    december_day = _xlsx(client, dateFrom="2026-12-01", dateTo="2026-12-01")
    assert _references(december_day) == {
        "FIX-RETURN", "FIX-SHOP-VOID", "FIX-CASH-START", "FIX-CASH-LAST", "FIX-CASH-DATE-ONLY", "FIX-CASH-OFFSET",
    }
    assert december_day[0][8:] == ("Money in (LKR)", "Money out (LKR)", "Running balance (LKR)",
                                   "Statement date (Sri Lanka)")
    by_reference = {row[1]: row for row in december_day[1:]}
    assert by_reference["FIX-RETURN"][9] == 10.01
    assert str(by_reference["FIX-RETURN"][0]).replace("Z", "+00:00") == DAY_START.isoformat()
    assert all(row[-1] == "2026-12-01" for row in december_day[1:])

    november_returns = _xlsx(client, type="returned", dateFrom="2026-11-01", dateTo="2026-11-30")
    assert _references(november_returns) == set()
    december = _xlsx(client, dateFrom="2026-12-01", dateTo="2026-12-31")
    assert _references(december) == _references(december_day) | {"FIX-CASH-NEXT-DAY"}
    assert _references(_xlsx(client, search="FIX-RETURN", type="returned", dateFrom="2026-12-01")) == {"FIX-RETURN"}
    assert store.documents == before and store.commits == 0


def test_projection_does_not_guess_legacy_dates_or_move_amounts_when_selecting_a_statement(ledger_seller):
    client, store = ledger_seller
    before = deepcopy(store.documents)
    report = client.get(f"{API}/ledger", headers=AUTH).get_json()["ledger"]
    assert report["summary"] == {"transactionCount": 14, "creditMinor": 3144, "debitMinor": 2308, "netMinor": 836}
    rows = {row["id"]: row for row in report["entries"]}
    actual = rows["order:real-return:returned"]
    assert (actual["createdAt"], actual["statementDate"], actual["statementTime"], actual["amountMinor"]) == (
        DAY_START.isoformat(), "2026-12-01", "00:00", 1001,
    )
    unknown = rows["order:legacy-return:returned"]
    assert unknown["createdAt"] == (DAY_START + timedelta(hours=2)).isoformat()
    assert unknown["statementDate"] is None and unknown["statementTime"] is None
    date_only = rows["manual:FIX-CASH-DATE-ONLY"]
    assert date_only["statementDate"] == "2026-12-01" and date_only["statementTime"] is None
    assert rows["manual:FIX-CASH-INVALID"]["statementDate"] is None
    all_time = _xlsx(client)
    assert any(row[1] == "FIX-UNDATED-RETURN" and row[9] == 10.03 and row[-1] is None for row in all_time[1:])
    assert any(row[1] == "FIX-CASH-INVALID" and row[8] == 1.07 and row[-1] is None for row in all_time[1:])
    upper_only = _xlsx(client, dateTo="2026-12-01")
    assert "FIX-CASH-BEFORE" in _references(upper_only) and "FIX-CASH-INVALID" not in _references(upper_only)
    assert store.documents == before and store.commits == 0
