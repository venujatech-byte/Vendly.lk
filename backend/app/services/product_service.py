from datetime import datetime, timezone

from firebase_admin import firestore
from google.cloud import firestore as google_firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.core.errors import ApiError
from app.core.serialization import serialize_snapshot
from app.services.analytics_service import stream_report_snapshots
from app.services.cache_revision_service import mark_cache_changed
from app.services.shopping_vectors import refresh_listing
from app.services.business_service import generate_short_code
from app.services.inventory_batches import (
    add_fifo_batch,
    consume_fifo_batches,
    get_active_unit_cost,
    normalize_batches,
)
from app.services.numbers import (
    kilograms_to_grams,
    integer_value,
    money_to_minor_units,
    non_negative_integer,
)
from app.services.text import optional_text, required_text, slugify


PRODUCT_PAGE_SIZE = 200


def stock_status(stock, threshold):
    if stock == 0:
        return "out-of-stock"
    if stock <= threshold:
        return "low-stock"
    return "in-stock"


def normalize_registry_key(value):
    return value.strip().upper()


def validate_product(payload):
    """Validate an Add Product request and return normalized server values."""
    try:
        name = required_text(payload.get("name"), "Product name", 160)
        colour_name = optional_text(payload.get("colourName"), 80)
        product_type = optional_text(payload.get("productType"), 100)
        product_size = optional_text(payload.get("productSize"), 80)
        brand = optional_text(payload.get("brand"), 100)
        supplier_id = optional_text(payload.get("supplierId"), 120)
        description = optional_text(payload.get("description"), 4000)
        ai_description = optional_text(payload.get("aiDescription"), 4000)
        sku_prefix = optional_text(payload.get("skuPrefix"), 60).upper()
        colour_hex = optional_text(payload.get("colourHex"), 20)
        # Category is optional when a product is first created. Sellers can
        # assign an uncategorized product later from the inventory page.
        category_id = optional_text(payload.get("categoryId"), 120)
        cost_price_minor = money_to_minor_units(
            payload.get("costPrice"),
            "Cost price",
        )
        selling_price_minor = money_to_minor_units(
            payload.get("sellingPrice"),
            "Selling price",
            allow_zero=False,
        )
        compare_at_price_minor = money_to_minor_units(
            payload.get("compareAtPrice", 0),
            "Compare-at price",
        )
        weight_grams = kilograms_to_grams(payload.get("weightKg"))
        low_stock_threshold = non_negative_integer(
            payload.get("lowStockThreshold", 5),
            "Low-stock threshold",
        )
        warranty_period_months = non_negative_integer(
            payload.get("warrantyPeriodMonths", 0),
            "Warranty period",
        )
        warranty_notes = optional_text(payload.get("warrantyNotes"), 500)
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    has_sizes = payload.get("hasSizes") is True
    raw_variants = payload.get("variants")

    if not isinstance(raw_variants, list) or not raw_variants:
        raise ApiError(
            "validation_error",
            "At least one stock row is required.",
            422,
        )

    if len(raw_variants) > 100:
        raise ApiError(
            "too_many_variants",
            "A product can contain no more than 100 size rows.",
            422,
        )

    variants = []
    seen_sizes = set()
    seen_skus = set()

    for index, raw_variant in enumerate(raw_variants, start=1):
        # Validate nested rows before accessing fields so malformed JSON cannot crash creation.
        if not isinstance(raw_variant, dict):
            raise ApiError("validation_error", f"Stock row {index} must be a JSON object.", 422)
        try:
            size = optional_text(raw_variant.get("size"), 40)
            sku = required_text(raw_variant.get("sku"), f"SKU in row {index}", 80).upper()
            barcode = required_text(
                raw_variant.get("barcode"),
                f"Barcode in row {index}",
                80,
            )
            initial_stock = non_negative_integer(
                raw_variant.get("stock", 0),
                f"Stock in row {index}",
            )
            variant_cost_price_minor = money_to_minor_units(
                raw_variant.get("costPrice", payload.get("costPrice")),
                f"Cost price in row {index}",
            )
            variant_selling_price_minor = money_to_minor_units(
                raw_variant.get("sellingPrice", payload.get("sellingPrice")),
                f"Selling price in row {index}",
                allow_zero=False,
            )
            image_url = optional_text(raw_variant.get("imageUrl"), 2000)
        except ValueError as error:
            raise ApiError("validation_error", str(error), 422) from error

        if has_sizes and not size:
            raise ApiError(
                "validation_error",
                f"Size is required in row {index}.",
                422,
            )

        if not has_sizes and len(raw_variants) != 1:
            raise ApiError(
                "validation_error",
                "A product without sizes must have exactly one stock row.",
                422,
            )

        normalized_size = size.casefold()
        normalized_sku = normalize_registry_key(sku)
        normalized_barcode = normalize_registry_key(barcode)

        if has_sizes and normalized_size in seen_sizes:
            raise ApiError("duplicate_size", f"Size {size} is repeated.", 422)
        if normalized_sku in seen_skus:
            raise ApiError("duplicate_sku", f"SKU {sku} is repeated.", 422)
        # Multiple variants of one product may intentionally share a barcode
        # when the physical item is sold under one barcode. Barcodes remain
        # protected by the business-level registry across different products.

        seen_sizes.add(normalized_size)
        seen_skus.add(normalized_sku)
        variants.append(
            {
                "size": size,
                "sku": sku,
                "barcode": barcode,
                "initialStock": initial_stock,
                "costPriceMinor": variant_cost_price_minor,
                "sellingPriceMinor": variant_selling_price_minor,
                "imageUrl": image_url,
            },
        )

    raw_media = payload.get("media", [])

    if not isinstance(raw_media, list):
        raise ApiError("validation_error", "Media must be a list.", 422)

    media = []

    for media_item in raw_media[:12]:
        if not isinstance(media_item, dict):
            raise ApiError(
                "validation_error",
                "Each media item must be an object.",
                422,
            )

        try:
            path = optional_text(media_item.get("path"), 500)
            url = optional_text(media_item.get("url"), 2000)
        except ValueError as error:
            raise ApiError("validation_error", str(error), 422) from error
        media_type = media_item.get("type", "image")

        if media_type not in {"image", "video"}:
            raise ApiError(
                "validation_error",
                "Media type must be image or video.",
                422,
            )

        if not path and not url:
            raise ApiError(
                "validation_error",
                "Each media item requires a storage path or URL.",
                422,
            )

        media.append({"path": path, "url": url, "type": media_type})

    return {
        "name": name,
        "colourName": colour_name,
        "colourHex": colour_hex,
        "productType": product_type,
        "productSize": product_size,
        "categoryId": category_id,
        "brand": brand,
        "supplierId": supplier_id,
        "description": description,
        "aiDescription": ai_description,
        "taxCategory": optional_text(payload.get("taxCategory"), 60) or "standard",
        "hasSizes": has_sizes,
        "skuPrefix": sku_prefix,
        "costPriceMinor": cost_price_minor,
        "sellingPriceMinor": selling_price_minor,
        "compareAtPriceMinor": compare_at_price_minor,
        "weightGrams": weight_grams,
        "lowStockThreshold": low_stock_threshold,
        "warrantyPeriodMonths": warranty_period_months,
        "warrantyNotes": warranty_notes,
        "media": media,
        "variants": variants,
    }


def _product_query(database, business_id, category_id=None, status=None):
    """Share existing category/status query semantics between complete lists and API pages."""
    query = (
        database.collection("businesses")
        .document(business_id)
        .collection("products")
    )

    if category_id:
        query = query.where(filter=FieldFilter("categoryId", "==", category_id))
    if status:
        query = query.where(filter=FieldFilter("status", "==", status))

    return query


def stream_products(database, business_id, category_id=None, status=None, *, limit=None):
    query = _product_query(database, business_id, category_id, status)
    if limit is not None:
        # Callers that need a sample can still request an explicit cap.
        snapshots = query.limit(limit).stream()
    else:
        # List callers exhaust consistent bounded scans; search can stop after enough matches.
        read_time = database.collection("businesses").document(business_id).get().read_time
        snapshots = stream_report_snapshots(query, read_time)
    for snapshot in snapshots:
        yield serialize_snapshot(snapshot)


def list_products(database, business_id, category_id=None, status=None, *, limit=None):
    return list(stream_products(database, business_id, category_id, status, limit=limit))


def list_products_page(database, business_id, *, category_id=None, status=None, after=None):
    """Return one bounded product page with the existing filters and default document-ID order."""
    query = _product_query(database, business_id, category_id, status).order_by("__name__")
    if after:
        # Cursor values are local IDs only; the server fixes every query/reference to this tenant.
        if (
            not isinstance(after, str) or "/" in after or len(after.encode("utf-8")) > 1500
            or after in {".", ".."} or (after.startswith("__") and after.endswith("__"))
        ):
            raise ApiError("invalid_product_cursor", "The product cursor is invalid. Reload the inventory list.", 422)
        reference = database.collection("businesses").document(business_id).collection("products").document(after)
        query = query.start_after({"__name__": reference})
    snapshots = list(query.limit(PRODUCT_PAGE_SIZE).stream())
    has_more = len(snapshots) == PRODUCT_PAGE_SIZE
    return {
        "products": [serialize_snapshot(snapshot) for snapshot in snapshots],
        "hasMore": has_more,
        "nextCursor": snapshots[-1].id if has_more else None,
    }


def get_product(database, business_id, product_id):
    snapshot = (
        database.collection("businesses")
        .document(business_id)
        .collection("products")
        .document(product_id)
        .get()
    )

    if not snapshot.exists:
        raise ApiError("product_not_found", "Product not found.", 404)

    return serialize_snapshot(snapshot)


def create_product(database, business_id, uid, payload):
    product = validate_product(payload)
    business_reference = database.collection("businesses").document(business_id)
    category_name = "Uncategorized"
    if product["categoryId"]:
        category_snapshot = business_reference.collection("categories").document(
            product["categoryId"],
        ).get()

        if (
            not category_snapshot.exists
            or category_snapshot.to_dict().get("status") != "active"
        ):
            raise ApiError(
                "invalid_category",
                "Choose an active product category.",
                422,
            )
        category_name = category_snapshot.to_dict().get("name", "")

    product_reference = business_reference.collection("products").document()
    variant_collection = business_reference.collection("productVariants")
    inventory_collection = business_reference.collection("inventoryTransactions")
    variant_entries = []
    registry_references = []

    registered_barcode_values = set()
    for variant in product["variants"]:
        variant_reference = variant_collection.document()
        sku_registry = business_reference.collection("skuRegistry").document(
            normalize_registry_key(variant["sku"]),
        )
        barcode_registry = business_reference.collection("barcodeRegistry").document(
            normalize_registry_key(variant["barcode"]),
        )
        registry_references.append((sku_registry, "sku", variant["sku"]))
        normalized_barcode = normalize_registry_key(variant["barcode"])
        if normalized_barcode not in registered_barcode_values:
            registry_references.append((barcode_registry, "barcode", variant["barcode"]))
            registered_barcode_values.add(normalized_barcode)
        variant_entries.append((variant_reference, variant))

    short_code = generate_short_code()
    short_link_reference = database.collection("shortLinks").document(short_code)
    transaction = database.transaction()

    @google_firestore.transactional
    def create_in_transaction(current_transaction):
        for registry_reference, registry_type, registry_value in registry_references:
            if registry_reference.get(transaction=current_transaction).exists:
                raise ApiError(
                    f"{registry_type}_already_exists",
                    f"{registry_type.upper()} {registry_value} is already in use.",
                    409,
                )

        if short_link_reference.get(transaction=current_transaction).exists:
            raise ApiError(
                "short_code_conflict",
                "A public code conflict occurred. Please try again.",
                409,
            )

        timestamp = firestore.SERVER_TIMESTAMP
        # Firestore server-timestamp sentinels cannot be nested inside array
        # elements. Inventory batches are stored in an array, so use a real
        # UTC timestamp for the nested batch record while retaining the server
        # timestamp for top-level document fields.
        batch_timestamp = datetime.now(timezone.utc)
        total_stock = sum(item["initialStock"] for item in product["variants"])
        overall_status = stock_status(total_stock, product["lowStockThreshold"])
        variant_summaries = []

        for variant_reference, variant in variant_entries:
            initial_stock = variant["initialStock"]
            variant_status = stock_status(initial_stock, product["lowStockThreshold"])
            variant_batches = [
                {
                    "batchId": "initial",
                    "quantity": initial_stock,
                    "initialQuantity": initial_stock,
                    "unitCostMinor": variant["costPriceMinor"],
                    "createdAt": batch_timestamp,
                }
            ] if initial_stock > 0 else []
            variant_data = {
                "productId": product_reference.id,
                "size": variant["size"],
                "sku": variant["sku"],
                "barcode": variant["barcode"],
                "costPriceMinor": variant["costPriceMinor"],
                "sellingPriceMinor": variant["sellingPriceMinor"],
                "weightGrams": product["weightGrams"],
                "stockOnHand": initial_stock,
                "stockReserved": 0,
                "stockAvailable": initial_stock,
                "stockStatus": variant_status,
                "inventoryBatches": variant_batches,
                "status": "active",
                "imageUrl": variant.get("imageUrl", ""),
                "createdAt": timestamp,
                "updatedAt": timestamp,
            }
            current_transaction.set(variant_reference, variant_data)
            variant_summaries.append(
                {
                    "id": variant_reference.id,
                    "size": variant["size"],
                    "sku": variant["sku"],
                    "barcode": variant["barcode"],
                    "stockOnHand": initial_stock,
                    "stockReserved": 0,
                    "stockAvailable": initial_stock,
                    "stockStatus": variant_status,
                    "costPriceMinor": variant["costPriceMinor"],
                    "sellingPriceMinor": variant["sellingPriceMinor"],
                    "inventoryBatches": variant_batches,
                    "imageUrl": variant.get("imageUrl", ""),
                },
            )

            if initial_stock > 0:
                total_cost_minor = initial_stock * variant["costPriceMinor"]
                current_transaction.set(
                    inventory_collection.document(),
                    {
                        "productId": product_reference.id,
                        "variantId": variant_reference.id,
                        "productName": product["name"],
                        "variantSku": variant["sku"],
                        "type": "receive",
                        "quantity": initial_stock,
                        "unitCostMinor": variant["costPriceMinor"],
                        "totalCostMinor": total_cost_minor,
                        "ledgerImpact": "inventory-debit",
                        "stockBefore": 0,
                        "stockAfter": initial_stock,
                        "orderId": None,
                        "reference": "Initial product stock",
                        "reason": "Product created",
                        "performedBy": uid,
                        "createdAt": timestamp,
                    },
                )

        current_transaction.set(
            product_reference,
            {
                "name": product["name"],
                "slug": slugify(product["name"]) or product_reference.id.lower(),
                "colourName": product["colourName"],
                "colourHex": product["colourHex"],
                "productType": product["productType"],
                "productSize": product["productSize"],
                "categoryId": product["categoryId"],
                "categoryName": category_name,
                "brand": product["brand"],
                "supplierId": product["supplierId"],
                "description": product["description"],
                "aiDescription": product["aiDescription"],
                "taxCategory": product["taxCategory"],
                "hasSizes": product["hasSizes"],
                "skuPrefix": product["skuPrefix"],
                "costPriceMinor": product["costPriceMinor"],
                "sellingPriceMinor": product["sellingPriceMinor"],
                "compareAtPriceMinor": product["compareAtPriceMinor"],
                "weightGrams": product["weightGrams"],
                "lowStockThreshold": product["lowStockThreshold"],
                "warrantyPeriodMonths": product["warrantyPeriodMonths"],
                "warrantyNotes": product["warrantyNotes"],
                "totalStock": total_stock,
                "reservedStock": 0,
                "availableStock": total_stock,
                "stockStatus": overall_status,
                "approvedReviewCount": 0,
                "media": product["media"],
                "primaryMediaPath": (
                    product["media"][0].get("path", "") if product["media"] else ""
                ),
                "variantSummaries": variant_summaries,
                "status": "active",
                "shortCode": short_code,
                "createdBy": uid,
                "createdAt": timestamp,
                "updatedAt": timestamp,
            },
        )

        for registry_reference, registry_type, registry_value in registry_references:
            current_transaction.set(
                registry_reference,
                {
                    "type": registry_type,
                    "value": registry_value,
                    "productId": product_reference.id,
                    "createdAt": timestamp,
                },
            )

        current_transaction.set(
            short_link_reference,
            {
                "type": "product",
                "businessId": business_id,
                "productId": product_reference.id,
                "status": "active",
                "createdAt": timestamp,
            },
        )

        # Product data and its browser-cache revision must become visible together.
        mark_cache_changed(database, business_id, "products", current_transaction)

    create_in_transaction(transaction)
    saved = get_product(database, business_id, product_reference.id)
    refresh_listing(database, business_id, saved)
    return saved


def update_product(database, business_id, product_id, payload):
    """Update product fields while protecting stock reservations and identifier ownership."""
    # Retry the complete calculation if a checkout, stock adjustment or identifier claim conflicts.
    @google_firestore.transactional
    def update_in_transaction(current_transaction):
        business_reference = database.collection("businesses").document(business_id)
        product_reference = business_reference.collection("products").document(product_id)
        product_snapshot = product_reference.get(transaction=current_transaction)

        if not product_snapshot.exists:
            raise ApiError("product_not_found", "Product not found.", 404)

        current_product = product_snapshot.to_dict()
        changes = {"updatedAt": firestore.SERVER_TIMESTAMP}

        try:
            if "name" in payload:
                changes["name"] = required_text(payload.get("name"), "Product name", 160)
                changes["slug"] = slugify(changes["name"]) or product_id.lower()
            if "colourName" in payload:
                changes["colourName"] = optional_text(payload.get("colourName"), 80)
            if "colourHex" in payload:
                changes["colourHex"] = optional_text(payload.get("colourHex"), 20)
            if "productType" in payload:
                changes["productType"] = optional_text(payload.get("productType"), 100)
            if "productSize" in payload:
                changes["productSize"] = optional_text(payload.get("productSize"), 80)
            if "brand" in payload:
                changes["brand"] = optional_text(payload.get("brand"), 100)
            if "supplierId" in payload:
                changes["supplierId"] = optional_text(payload.get("supplierId"), 120)
            if "description" in payload:
                changes["description"] = optional_text(payload.get("description"), 4000)
            if "aiDescription" in payload:
                changes["aiDescription"] = optional_text(payload.get("aiDescription"), 4000)
            if "taxCategory" in payload:
                changes["taxCategory"] = optional_text(payload.get("taxCategory"), 60)
            if "costPrice" in payload:
                changes["costPriceMinor"] = money_to_minor_units(
                    payload.get("costPrice"),
                    "Cost price",
                )
            if "sellingPrice" in payload:
                changes["sellingPriceMinor"] = money_to_minor_units(
                    payload.get("sellingPrice"),
                    "Selling price",
                    allow_zero=False,
                )
            if "compareAtPrice" in payload:
                changes["compareAtPriceMinor"] = money_to_minor_units(
                    payload.get("compareAtPrice"),
                    "Compare-at price",
                )
            if "weightKg" in payload:
                changes["weightGrams"] = kilograms_to_grams(payload.get("weightKg"))
            if "lowStockThreshold" in payload:
                changes["lowStockThreshold"] = non_negative_integer(
                    payload.get("lowStockThreshold"),
                    "Low-stock threshold",
                )
            if "warrantyPeriodMonths" in payload:
                changes["warrantyPeriodMonths"] = non_negative_integer(payload.get("warrantyPeriodMonths"), "Warranty period")
            if "warrantyNotes" in payload:
                changes["warrantyNotes"] = optional_text(payload.get("warrantyNotes"), 500)
        except ValueError as error:
            raise ApiError("validation_error", str(error), 422) from error

        if "status" in payload:
            if payload.get("status") not in {"active", "archived", "draft"}:
                raise ApiError(
                    "validation_error",
                    "Product status must be active, draft or archived.",
                    422,
                )
            changes["status"] = payload["status"]

        if "categoryId" in payload:
            try:
                category_id = optional_text(payload.get("categoryId"), 120)
            except ValueError as error:
                raise ApiError("validation_error", str(error), 422) from error
            if category_id:
                category_snapshot = business_reference.collection("categories").document(
                    category_id,
                ).get(transaction=current_transaction)

                if (
                    not category_snapshot.exists
                    or category_snapshot.to_dict().get("status") != "active"
                ):
                    raise ApiError("invalid_category", "Choose an active category.", 422)

                changes["categoryId"] = category_id
                changes["categoryName"] = category_snapshot.to_dict().get("name", "")
            else:
                changes["categoryId"] = ""
                changes["categoryName"] = "Uncategorized"

        variants = list(
            business_reference.collection("productVariants")
            .where(filter=FieldFilter("productId", "==", product_id))
            .stream(transaction=current_transaction),
        )

        if "variants" in payload:
            raw_variants = payload.get("variants")
            if not isinstance(raw_variants, list) or not raw_variants:
                raise ApiError("validation_error", "At least one variant is required.", 422)
            # Validate incoming identifiers before building document paths or queuing any writes.
            identifiers = []
            for index, raw_variant in enumerate(raw_variants, start=1):
                # Reject non-object rows before identifier reads or any transactional writes.
                if not isinstance(raw_variant, dict):
                    raise ApiError("validation_error", f"Stock row {index} must be a JSON object.", 422)
                try:
                    identifiers.append((
                        required_text(raw_variant.get("sku"), f"SKU in row {index}", 80).upper(),
                        required_text(raw_variant.get("barcode"), f"Barcode in row {index}", 80),
                    ))
                except ValueError as error:
                    raise ApiError("validation_error", str(error), 422) from error

            # Read old and incoming registry keys before writes so concurrent claims cannot be lost.
            registry_snapshots = {}
            registry_rows = [
                *({"sku": sku, "barcode": barcode} for sku, barcode in identifiers),
                *(snapshot.to_dict() for snapshot in variants),
            ]
            for row in registry_rows:
                for registry_type in ("sku", "barcode"):
                    key = normalize_registry_key(str(row.get(registry_type) or ""))
                    if key and (registry_type, key) not in registry_snapshots:
                        registry = business_reference.collection(f"{registry_type}Registry").document(key)
                        registry_snapshots[registry_type, key] = registry.get(transaction=current_transaction)

            existing_by_id = {snapshot.id: snapshot for snapshot in variants}
            existing_by_sku = {
                normalize_registry_key(snapshot.to_dict().get("sku", "")): snapshot
                for snapshot in variants
                if snapshot.to_dict().get("sku")
            }
            existing_by_barcode = {
                normalize_registry_key(snapshot.to_dict().get("barcode", "")): snapshot
                for snapshot in variants
                if snapshot.to_dict().get("barcode")
            }
            retained_ids = set()
            seen_skus = set()
            summaries = []
            total_stock = 0
            total_reserved = 0
            for index, raw_variant in enumerate(raw_variants, start=1):
                try:
                    variant_id = optional_text(raw_variant.get("id"), 120)
                    size = optional_text(raw_variant.get("size"), 40)
                    sku, barcode = identifiers[index - 1]
                    stock_on_hand = non_negative_integer(raw_variant.get("stock", 0), f"Stock in row {index}")
                    cost_minor = money_to_minor_units(raw_variant.get("costPrice", payload.get("costPrice")), f"Cost price in row {index}")
                    selling_minor = money_to_minor_units(raw_variant.get("sellingPrice", payload.get("sellingPrice")), f"Selling price in row {index}", allow_zero=False)
                except ValueError as error:
                    raise ApiError("validation_error", str(error), 422) from error
                normalized_sku = normalize_registry_key(sku)
                normalized_barcode = normalize_registry_key(barcode)
                if normalized_sku in seen_skus:
                    raise ApiError("duplicate_variant_identifier", "Variant SKUs must be unique.", 422)
                seen_skus.add(normalized_sku)

                snapshot = existing_by_id.get(variant_id)
                if snapshot is None:
                    sku_match = existing_by_sku.get(normalized_sku)
                    barcode_match = existing_by_barcode.get(normalized_barcode)
                    if sku_match and barcode_match and sku_match.id != barcode_match.id:
                        raise ApiError(
                            "variant_identifier_conflict",
                            "The SKU and barcode belong to different variants.",
                            409,
                        )
                    snapshot = sku_match or barcode_match
                if snapshot:
                    current = snapshot.to_dict()
                    reserved = current.get("stockReserved", 0)
                    if stock_on_hand < reserved:
                        raise ApiError("insufficient_adjustable_stock", "Variant stock cannot be below reserved stock.", 409)
                    reference = snapshot.reference
                    retained_ids.add(snapshot.id)
                    image_url = (
                        optional_text(raw_variant.get("imageUrl"), 2000)
                        if "imageUrl" in raw_variant
                        else current.get("imageUrl", "")
                    )
                    created_at = current.get("createdAt")
                else:
                    current = {}
                    reserved = 0
                    reference = business_reference.collection("productVariants").document()
                    variant_id = reference.id
                    image_url = optional_text(raw_variant.get("imageUrl"), 2000)
                    created_at = firestore.SERVER_TIMESTAMP
                sku_registry = business_reference.collection("skuRegistry").document(normalize_registry_key(sku))
                barcode_registry = business_reference.collection("barcodeRegistry").document(normalize_registry_key(barcode))
                for registry, registry_type, value in ((sku_registry, "sku", sku), (barcode_registry, "barcode", barcode)):
                    registry_snapshot = registry_snapshots[registry_type, normalize_registry_key(value)]
                    if registry_snapshot.exists and registry_snapshot.to_dict().get("productId") != product_id:
                        raise ApiError(f"{registry_type}_already_exists", f"{registry_type.upper()} {value} is already in use.", 409)
                    current_transaction.set(registry, {"type": registry_type, "value": value, "productId": product_id, "updatedAt": firestore.SERVER_TIMESTAMP}, merge=True)
                if current.get("sku") and normalize_registry_key(current["sku"]) != normalize_registry_key(sku):
                    current_transaction.delete(business_reference.collection("skuRegistry").document(normalize_registry_key(current["sku"])))
                active_barcodes = {
                    normalize_registry_key(item.get("barcode", ""))
                    for item in raw_variants
                    if item.get("barcode")
                }
                if current.get("barcode") and normalize_registry_key(current["barcode"]) != normalize_registry_key(barcode) and normalize_registry_key(current["barcode"]) not in active_barcodes:
                    current_transaction.delete(business_reference.collection("barcodeRegistry").document(normalize_registry_key(current["barcode"])))
                available = stock_on_hand - reserved
                status = stock_status(available, changes.get("lowStockThreshold", current_product.get("lowStockThreshold", 5)))
                variant_data = {"productId": product_id, "size": size, "sku": sku, "barcode": barcode, "costPriceMinor": cost_minor, "sellingPriceMinor": selling_minor, "weightGrams": changes.get("weightGrams", current_product.get("weightGrams", 0)), "stockOnHand": stock_on_hand, "stockReserved": reserved, "stockAvailable": available, "stockStatus": status, "status": "active", "imageUrl": image_url, "createdAt": created_at, "updatedAt": firestore.SERVER_TIMESTAMP}
                current_transaction.set(reference, variant_data, merge=True)
                summaries.append({"id": variant_id, "size": size, "sku": sku, "barcode": barcode, "stockOnHand": stock_on_hand, "stockReserved": reserved, "stockAvailable": available, "stockStatus": status, "costPriceMinor": cost_minor, "sellingPriceMinor": selling_minor, "imageUrl": image_url})
                total_stock += stock_on_hand
                total_reserved += reserved

            for variant_id, snapshot in existing_by_id.items():
                if variant_id not in retained_ids and snapshot.to_dict().get("stockReserved", 0) > 0:
                    raise ApiError("variant_in_use", "A variant reserved by an order cannot be removed.", 409)
                if variant_id not in retained_ids:
                    old = snapshot.to_dict()
                    if old.get("sku"):
                        current_transaction.delete(business_reference.collection("skuRegistry").document(normalize_registry_key(old["sku"])))
                    if old.get("barcode") and normalize_registry_key(old["barcode"]) not in active_barcodes:
                        current_transaction.delete(business_reference.collection("barcodeRegistry").document(normalize_registry_key(old["barcode"])))
                    current_transaction.delete(snapshot.reference)
            available_stock = total_stock - total_reserved
            changes.update({"hasSizes": payload.get("hasSizes") is True, "variantSummaries": summaries, "totalStock": total_stock, "reservedStock": total_reserved, "availableStock": available_stock, "stockStatus": stock_status(available_stock, changes.get("lowStockThreshold", current_product.get("lowStockThreshold", 5)))})
        shared_variant_changes = {
            field: changes[field]
            for field in ("costPriceMinor", "sellingPriceMinor", "weightGrams")
            if field in changes and (field == "weightGrams" or "variants" not in payload)
        }

        if "lowStockThreshold" in changes:
            threshold = changes["lowStockThreshold"]
            changes["stockStatus"] = stock_status(
                current_product.get("availableStock", 0),
                threshold,
            )
            if "variants" not in payload:
                changes["variantSummaries"] = [
                {
                    **summary,
                    "stockStatus": stock_status(
                        summary.get("stockAvailable", 0),
                        threshold,
                    ),
                }
                for summary in current_product.get("variantSummaries", [])
                ]

        current_transaction.update(product_reference, changes)
        mark_cache_changed(database, business_id, "products", current_transaction)

        if shared_variant_changes or "lowStockThreshold" in changes:
            timestamp = firestore.SERVER_TIMESTAMP

            for variant in variants:
                variant_changes = {
                    **shared_variant_changes,
                    "updatedAt": timestamp,
                }

                if "lowStockThreshold" in changes:
                    variant_changes["stockStatus"] = stock_status(
                        variant.to_dict().get("stockAvailable", 0),
                        changes["lowStockThreshold"],
                    )

                current_transaction.update(variant.reference, variant_changes)

    update_in_transaction(database.transaction())
    saved = get_product(database, business_id, product_id)
    refresh_listing(database, business_id, saved)
    return saved


def adjust_variant_stock(
    database,
    business_id,
    product_id,
    variant_id,
    uid,
    payload,
):
    """Adjust one variant's stock and record the complete audit transaction."""
    try:
        quantity_change = integer_value(payload.get("quantityChange"), "Quantity change")
        reason = required_text(payload.get("reason"), "Adjustment reason", 300)
        reference = optional_text(payload.get("reference"), 200)
    except ValueError as error:
        raise ApiError("validation_error", str(error), 422) from error

    if quantity_change == 0:
        raise ApiError(
            "validation_error",
            "Quantity change cannot be zero.",
            422,
        )

    raw_unit_cost = payload.get("unitCostMinor")
    if raw_unit_cost is None and payload.get("unitCost") is not None:
        try:
            raw_unit_cost = money_to_minor_units(payload.get("unitCost"), "Unit cost")
        except ValueError as error:
            raise ApiError("validation_error", str(error), 422) from error
    elif raw_unit_cost is None and payload.get("costPrice") is not None:
        try:
            raw_unit_cost = money_to_minor_units(payload.get("costPrice"), "Unit cost")
        except ValueError as error:
            raise ApiError("validation_error", str(error), 422) from error

    update_cost_price = bool(payload.get("updateCostPrice") or payload.get("updateVariantCostPrice"))
    removal_type = str(payload.get("removalType") or "").strip().lower()
    custom_ledger_impact = payload.get("ledgerImpact")

    business_reference = database.collection("businesses").document(business_id)
    product_reference = business_reference.collection("products").document(product_id)
    variant_reference = business_reference.collection("productVariants").document(
        variant_id,
    )
    transaction_reference = business_reference.collection(
        "inventoryTransactions",
    ).document()
    transaction = database.transaction()

    @google_firestore.transactional
    def adjust_in_transaction(current_transaction):
        product_snapshot = product_reference.get(transaction=current_transaction)
        variant_snapshot = variant_reference.get(transaction=current_transaction)

        if not product_snapshot.exists:
            raise ApiError("product_not_found", "Product not found.", 404)
        if not variant_snapshot.exists:
            raise ApiError("variant_not_found", "Product size/SKU not found.", 404)

        product = product_snapshot.to_dict()
        variant = variant_snapshot.to_dict()

        if variant.get("productId") != product_id:
            raise ApiError("variant_not_found", "Product size/SKU not found.", 404)

        stock_before = variant.get("stockOnHand", 0)
        stock_after = stock_before + quantity_change
        reserved = variant.get("stockReserved", 0)

        if stock_after < reserved:
            raise ApiError(
                "insufficient_adjustable_stock",
                "Stock cannot be reduced below the quantity reserved by orders.",
                409,
            )

        available_after = stock_after - reserved
        threshold = product.get("lowStockThreshold", 0)
        new_variant_status = stock_status(available_after, threshold)
        product_stock_after = product.get("totalStock", 0) + quantity_change
        product_available_after = product.get("availableStock", 0) + quantity_change

        variant_unit_cost_minor = variant.get("costPriceMinor", product.get("costPriceMinor", 0))
        unit_cost_minor = (
            int(raw_unit_cost)
            if raw_unit_cost is not None
            else variant_unit_cost_minor
        )
        total_cost_minor = abs(quantity_change) * unit_cost_minor

        existing_batches = normalize_batches(
            variant.get("inventoryBatches"),
            fallback_quantity=stock_before,
            fallback_cost_minor=variant_unit_cost_minor,
        )

        if quantity_change > 0:
            updated_batches = add_fifo_batch(
                existing_batches,
                quantity_change,
                unit_cost_minor,
                timestamp=datetime.now(timezone.utc),
            )
            # If there was no previous stock, active cost immediately becomes the new batch's cost.
            # If previous stock was present, active cost stays at the previous stock's cost until it is sold out.
            active_cost = get_active_unit_cost(updated_batches, unit_cost_minor)
        else:
            updated_batches, _consumed_cost, _weighted_cost, active_cost = consume_fifo_batches(
                existing_batches,
                abs(quantity_change),
                unit_cost_minor,
            )

        if custom_ledger_impact in {"inventory-debit", "inventory-credit", "none"}:
            ledger_impact = custom_ledger_impact
        elif quantity_change > 0:
            ledger_impact = "inventory-debit" if total_cost_minor > 0 else "none"
        else:
            if removal_type in {"supplier-return", "return", "refund"}:
                ledger_impact = "inventory-credit" if total_cost_minor > 0 else "none"
            elif removal_type in {"loss", "damaged", "expired", "write-off"}:
                ledger_impact = "inventory-debit" if total_cost_minor > 0 else "none"
            else:
                ledger_impact = "none"

        summaries = []
        for summary in product.get("variantSummaries", []):
            if summary.get("id") == variant_id:
                updated_summary = {
                    **summary,
                    "stockOnHand": stock_after,
                    "stockAvailable": available_after,
                    "stockStatus": new_variant_status,
                    "costPriceMinor": active_cost,
                    "inventoryBatches": updated_batches,
                }
                summaries.append(updated_summary)
            else:
                summaries.append(summary)

        timestamp = firestore.SERVER_TIMESTAMP
        variant_updates = {
            "stockOnHand": stock_after,
            "stockAvailable": available_after,
            "stockStatus": new_variant_status,
            "costPriceMinor": active_cost,
            "inventoryBatches": updated_batches,
            "updatedAt": timestamp,
        }

        product_updates = {
            "totalStock": product_stock_after,
            "availableStock": product_available_after,
            "stockStatus": stock_status(product_available_after, threshold),
            "variantSummaries": summaries,
            "updatedAt": timestamp,
        }
        if not product.get("hasSizes") or len(product.get("variantSummaries", [])) <= 1:
            product_updates["costPriceMinor"] = active_cost

        current_transaction.update(variant_reference, variant_updates)
        current_transaction.update(product_reference, product_updates)
        current_transaction.set(
            transaction_reference,
            {
                "productId": product_id,
                "variantId": variant_id,
                "productName": product.get("name", "Product"),
                "variantSku": variant.get("sku", ""),
                "type": "adjust",
                "quantity": quantity_change,
                "unitCostMinor": unit_cost_minor,
                "totalCostMinor": total_cost_minor,
                "ledgerImpact": ledger_impact,
                "removalType": removal_type or None,
                "stockBefore": stock_before,
                "stockAfter": stock_after,
                "orderId": None,
                "reference": reference,
                "reason": reason,
                "performedBy": uid,
                "createdAt": timestamp,
            },
        )

        mark_cache_changed(database, business_id, "products", current_transaction)

    adjust_in_transaction(transaction)
    return get_product(database, business_id, product_id)
