"""Preview index updates for a single configured shop. --apply embeds public listing data."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.core.firebase import get_firestore_client
from app.services.product_service import list_products
from app.services.shopping_vectors import index_listings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("business_id")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    app = create_app()
    if "/" in args.business_id or not args.business_id or args.business_id != app.config["SHOPPING_VECTOR_SHOP"]:
        parser.error("Choose the configured SHOPPING_VECTOR_SHOP")
    with app.app_context():
        db = get_firestore_client()
        business = db.collection("businesses").document(args.business_id)
        if (business.get().to_dict() or {}).get("status") != "active":
            parser.error("Shop must be active")
        products = list_products(db, args.business_id, status="active")
        print(index_listings(business.collection("shoppingVectors"), products, apply=args.apply))


if __name__ == "__main__":
    main()
