from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request, send_file

from app.core.auth import require_firebase_user
from app.core.authorization import require_business_member
from app.core.firebase import get_firestore_client
from app.core.requests import get_json_object
from app.services.analytics_service import (
    delete_ledger_entry,
    get_analytics_version,
    get_analytics_cache_revision,
    get_business_analytics,
    get_business_ledger,
    record_ledger_entry,
    update_monthly_revenue_target,
)
from app.services.cod_reconciliation_service import (
    get_cod_reconciliation,
    update_bulk_cod_settlements,
    update_cod_settlement,
)
from app.services.ledger_calendar import ledger_statement_fields, ledger_statement_window
from app.services.spreadsheet_service import export_ledger_workbook


analytics_blueprint = Blueprint("analytics", __name__, url_prefix="/api/v1")

@analytics_blueprint.get("/businesses/<business_id>/analytics/version")
@require_firebase_user
@require_business_member(permission="analytics:read")
def analytics_version(business_id):
    # Opted-in web clients track shared writers while existing clients retain their numeric version response.
    if request.args.get("includeRevision") == "1":
        response = jsonify(get_analytics_cache_revision(get_firestore_client(), business_id))
        response.headers["Cache-Control"] = "no-store"
        return response
    return jsonify({"analyticsVersion": get_analytics_version(get_firestore_client(), business_id)})


@analytics_blueprint.get("/businesses/<business_id>/analytics/overview")
@require_firebase_user
@require_business_member(permission="analytics:read")
def analytics_overview(business_id):
    return jsonify(
        {"analytics": get_business_analytics(get_firestore_client(), business_id),
         "analyticsVersion": get_analytics_version(get_firestore_client(), business_id)},
    )


@analytics_blueprint.patch("/businesses/<business_id>/analytics/monthly-target")
@require_firebase_user
@require_business_member("owner", "admin")
def analytics_monthly_target(business_id):
    target = update_monthly_revenue_target(
        get_firestore_client(),
        business_id,
        get_json_object(),
    )
    return jsonify({"monthlyTargetMinor": target})


@analytics_blueprint.get("/businesses/<business_id>/analytics/ledger")
@require_firebase_user
@require_business_member(permission="analytics:read")
def analytics_ledger(business_id):
    return jsonify(
        {"ledger": get_business_ledger(get_firestore_client(), business_id)},
    )


# Restrict manual financial entries to owners and admins, even when other staff can read reports.
@analytics_blueprint.post("/businesses/<business_id>/analytics/ledger/entries")
@require_firebase_user
@require_business_member("owner", "admin", permission="analytics:read")
def analytics_add_ledger_entry(business_id):
    # Validate the request shape before financial fields reach the ledger service.
    payload = get_json_object()
    user_id = g.current_user.get("uid") if hasattr(g, "current_user") and g.current_user else None
    entry = record_ledger_entry(get_firestore_client(), business_id, payload, user_id=user_id)
    return jsonify({"entry": entry}), 201


# Deleting financial records requires the same authority as creating them.
@analytics_blueprint.delete("/businesses/<business_id>/analytics/ledger/entries/<entry_id>")
@require_firebase_user
@require_business_member("owner", "admin", permission="analytics:read")
def analytics_delete_ledger_entry(business_id, entry_id):
    result = delete_ledger_entry(get_firestore_client(), business_id, entry_id)
    return jsonify(result)


@analytics_blueprint.get("/businesses/<business_id>/analytics/cod-reconciliation")
@require_firebase_user
@require_business_member(permission="analytics:read")
def analytics_cod_reconciliation(business_id):
    return jsonify({
        "reconciliation": get_cod_reconciliation(get_firestore_client(), business_id),
    })


@analytics_blueprint.patch("/businesses/<business_id>/analytics/cod-reconciliation/<order_id>")
@require_firebase_user
@require_business_member(permission="orders:*")
def analytics_update_cod_reconciliation(business_id, order_id):
    return jsonify({
        "reconciliation": update_cod_settlement(
            get_firestore_client(),
            business_id,
            order_id,
            get_json_object(),
            g.current_user["uid"],
        ),
    })


@analytics_blueprint.post("/businesses/<business_id>/analytics/cod-reconciliation/bulk")
@require_firebase_user
@require_business_member(permission="orders:*")
def analytics_bulk_update_cod_reconciliation(business_id):
    return jsonify({
        "reconciliation": update_bulk_cod_settlements(
            get_firestore_client(),
            business_id,
            get_json_object(),
            g.current_user["uid"],
        ),
    })



@analytics_blueprint.get("/businesses/<business_id>/analytics/ledger-export.xlsx")
@require_firebase_user
@require_business_member(permission="analytics:read")
def analytics_ledger_export(business_id):
    ledger = get_business_ledger(get_firestore_client(), business_id)
    search = request.args.get("search", "").strip().casefold()
    transaction_type = request.args.get("type", "").strip()
    matches_statement_day = ledger_statement_window(
        request.args.get("dateFrom", "").strip(), request.args.get("dateTo", "").strip(),
    )

    entries = []
    for entry in ledger.get("entries", []):
        searchable = " ".join(
            str(entry.get(field, ""))
            for field in (
                "reference",
                "customerName",
                "description",
                "label",
                "paymentMethod",
                "status",
            )
        ).casefold()
        if search and search not in searchable:
            continue
        if transaction_type and transaction_type != "all" and entry.get("transactionType") != transaction_type:
            continue
        if not matches_statement_day(entry.get("statementDate")):
            continue
        entries.append(entry)

    workbook = export_ledger_workbook(entries)
    date_stamp = ledger_statement_fields(datetime.now(timezone.utc))["statementDate"]
    return send_file(
        workbook,
        as_attachment=True,
        download_name=f"vendly-transaction-ledger-{date_stamp}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
