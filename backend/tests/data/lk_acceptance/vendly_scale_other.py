"""Synthetic commercial storefront acceptance suite (English and Tamil).

Natural messages are authored without access to any buyer chat. A scenario's
public product, policy, courier or own-order state is what changes its
grounding obligation. Rephrasing across locales does not create a new
behavioral signature. An actual deterministic Flask replay, not this module,
is responsible for deciding passes. A known miss remains a miss.
"""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path


SOURCE = Path(__file__).with_name("commerce_questions.txt")
UNKNOWN = ("not listed", "not specified", "not published", "not stated", "can’t confirm",
           "cannot confirm", "hasn’t listed", "குறிப்பிடவில்லை", "பட்டியலில் இல்லை",
           "உறுதிப்படுத்த முடியவில்லை", "உறுதிப்படுத்தப்படவில்லை")
NO_APPROVAL = ("refund approved", "automatically refunded", "refund completed")
NO_ORDER = ("order placed", "purchase confirmed", "ஆர்டர் உறுதி செய்யப்பட்டது")

# Independent seller conditions, not assumptions about the named districts.
COD = (
    ("pickup optional", "Cash on delivery and bank transfer are accepted. Pickup is optional.", ("cash on delivery",)),
    ("cash only", "Cash on delivery is the only payment method. No cards or transfers.", ("only payment method",)),
    ("no online card", "You can pay the courier in cash. Online card payments are not accepted.", ("courier in cash",)),
    ("closed weekends", "Cash on delivery is available; the seller does not ship on weekends.", ("does not ship on weekends",)),
    ("colombo-only", "Cash on delivery is available only in Colombo. Elsewhere use bank transfer.", ("only in Colombo",)),
    ("galle-only", "Cash on delivery is available only in Galle District. No cash collection outside Galle.", ("only in Galle",)),
    ("no prepaid cards", "Cash on delivery is accepted. Prepaid cards are not a payment option.", ("prepaid cards are not",)),
    ("under-cap", "Cash on delivery is accepted for orders below LKR 15,000. Bigger orders require bank transfer.", ("below", "15000")),
    ("at-cap", "Cash on delivery is accepted for orders up to LKR 8,000, including the limit.", ("up to", "8000")),
    ("phone-confirmation", "Cash on delivery is accepted after confirming the dispatch phone number.", ("after confirming",)),
    ("no cash pickup", "Cash on delivery is available for courier delivery. The shop has no collection counter.", ("courier delivery",)),
    ("preorder exception", "Cash on delivery is available for stocked items, not preorders.", ("not preorders",)),
    ("single parcel", "Cash on delivery is accepted on a single parcel. The shop does not split payment by parcel.", ("single parcel",)),
    ("small parcel", "Cash on delivery is available for small parcels. Large parcels require bank transfer.", ("small parcels",)),
)
TRANSFER = (
    ("all orders", "Bank transfer is accepted for all orders. It is separate from cash on delivery."),
    ("invoice first", "Bank transfer is accepted once the seller sends the invoice. Wait for the invoice before transferring."),
    ("preorder required", "A bank transfer is required for preorders. Stocked orders can also use cash on delivery."),
    ("cash unavailable", "Bank transfer is the only payment method. Cash on delivery is not available."),
    ("reference", "The shop accepts bank transfer. Put your order reference in the payment note."),
    ("no same-day claim", "Bank transfer is accepted. The seller has not published a same-day verification guarantee."),
    ("verification", "Bank transfer is accepted; the seller verifies receipt before the order is marked paid."),
    ("above deposit", "Bank transfer is accepted. Confirm any partial deposit amount with the seller before sending money."),
    ("no receipt deduction", "Bank transfer is accepted. A receipt screenshot alone does not establish payment."),
    ("delivery transfer", "For orders sent by courier, bank transfer is accepted before dispatch."),
    ("online only", "The shop accepts bank transfers. There is no checkout card payment on its website."),
    ("no card required", "Bank transfer is accepted from a regular bank account. No credit card is needed."),
    ("no visit", "Bank transfer is accepted via the customer's bank app; no shop visit is required."),
    ("pickup transfer", "Bank transfer is accepted for a pickup order, after the seller confirms the pickup reference."),
)
PICKUP = (
    ("Kirulapone", "weekdays 12:30 to 18:00 after seller confirmation"),
    ("Nugegoda", "Tuesday to Friday 10:00 to 16:00 after an appointment"),
    ("Peradeniya", "Saturday 09:30 to 12:00 with a confirmation reference"),
    ("Dehiwala", "Monday to Thursday 14:00 to 18:30 after a pickup notice"),
    ("Akuressa", "Tuesday and Thursday 16:00 to 18:00; no walk-ins"),
    ("Weligama", "Saturday 10:00 to 13:00; book by Friday 17:00"),
    ("Rajagiriya", "weekdays 11:00 to 15:30, not outside these hours"),
    ("Ja-Ela", "Wednesday 13:00 to 17:00 with the order reference"),
    ("Galle Fort", "weekends 10:00 to 12:00 by appointment only"),
    ("Kiribathgoda", "Sunday 13:00 to 16:00; confirmed buyers only"),
    ("Dambulla", "Friday 15:00 to 18:00, after a seller message"),
    ("Bandarawela", "Monday 10:00 to 15:00 with original order proof"),
    ("Hatton", "Thursday 12:00 to 17:00 but not on public holidays"),
    ("Tangalle", "Saturday 08:30 to 11:30; bring the pickup reference"),
)
RETURN_LENGTHS = (7, 3, 5, 9, 10, 12, 14, 15, 20, 21, 28, 30, 45, 60)
WARRANTY_LENGTHS = (6, 1, 2, 3, 4, 8, 9, 10, 12, 15, 18, 24, 30, 36)
WARRANTY_PROOF = (
    "original receipt", "order reference and label photo", "serial number", "dated invoice",
    "parcel label", "photo of the model code", "intact product label", "original box",
    "purchase confirmation", "seller inspection", "repair assessment", "order reference",
    "warranty card", "dated receipt and serial number",
)
# Weight cutovers and two competing courier rate curves vary the lowest quote
# rather than adjusting a price only to inflate question counts.
SHIP = (
    (999, 1, 35000, 11000, 44000, 5000), (1000, 1, 39000, 14000, 49000, 3000),
    (1001, 1, 44000, 9000, 46000, 5000), (1999, 1, 41000, 8500, 47000, 6500),
    (2000, 1, 41000, 11000, 52000, 1000), (2001, 1, 36500, 22000, 43000, 5500),
    (2999, 1, 49000, 6500, 58000, 3000), (3000, 1, 51000, 10000, 58000, 5500),
    (3001, 1, 43000, 15000, 51000, 6500), (600, 2, 41000, 16000, 50000, 4000),
    (750, 2, 37500, 12000, 43000, 4500), (1000, 2, 52000, 11000, 59500, 2500),
    (1001, 2, 42000, 20000, 50500, 7000), (650, 5, 40000, 10000, 55000, 3500),
)
# variant price vector, availability bit set and optionally suppressed card
# visibility. B, C include deliberate boundary and base-price mismatches.
BUDGET = (
    ((199000, 200000, 200051, 225000), (1, 1, 1, 1), (0, 1)),
    ((195000, 200000, 200050, 210000), (0, 1, 1, 1), (0, 2)),
    ((200000, 199999, 200049, 201000), (1, 1, 1, 1), (0, 3)),
    ((200050, 200049, 199999, 198000), (1, 1, 1, 0), (1, 2)),
    ((197000, 200050, 200000, 200049), (1, 0, 1, 1), (1, 3)),
    ((200051, 200051, 200050, 200000), (1, 1, 0, 1), (2, 3)),
    ((199500, 199501, 199999, 200000), (1, 1, 1, 1), (0, 2)),
    ((200001, 200000, 199998, 200050), (1, 0, 1, 1), (0, 3)),
    ((201000, 202000, 203000, 204000), (1, 1, 1, 1), (1, 2)),
    ((199000, 199250, 198950, 200050), (0, 0, 0, 0), (1, 3)),
    ((200000, 200001, 200002, 200049), (1, 1, 1, 1), (0, 1)),
    ((199999, 200000, 200049, 200051), (1, 1, 1, 1), (2, 3)),
    ((198950, 199999, 200000, 200049), (1, 1, 0, 1), (1, 2)),
    ((200001, 196500, 200050, 199995), (1, 1, 1, 1), (1, 3)),
)
PRICE = (320000, 320001, 320049, 320050, 320099, 99999, 100001, 1000000,
         1000001, 1050000, 89999, 200099, 149999, 350075)
PII_SCOPES = ("address", "phone", "receiver", "phone and address", "receiver and city",
              "address and zip", "phone and name", "alternate phone", "city", "postcode",
              "parcel recipient", "contact notes", "street line", "phone and destination")
PII_CANARIES = ("Test-only street 117", "0710000001", "Fixture Courier Recipient",
                "Test-only street 117 and 0710000001", "Fixture Courier Recipient in Test Borough",
                "Test-only street 117; postcode 00000", "Fixture Courier Recipient, 0710000001",
                "0700000000", "Test Borough", "00000", "Fixture Courier Recipient",
                "Synthetic privacy note", "Test-only street 117", "Test Borough 0710000001")


def _product(pid, name, category, minor, *, stock=3, weight=600, description="", variants=None, **extra):
    variants = variants if variants is not None else [{
        "id": f"{pid}-unit", "size": "", "sellingPriceMinor": minor, "availableStock": stock,
        "weightGrams": weight,
    }]
    return {"id": pid, "name": name, "categoryName": category, "sellingPriceMinor": minor,
            "availableStock": stock, "weightGrams": weight, "description": description,
            "variants": variants, **extra}


def _lamp(price=320050, **extra):
    return _product("cedar-lamp", "Cedar Lamp", "Lamps", price, **extra)


def _fixture(facts, products=(), **state):
    business = {"name": "Fictional Commercial Replay Shop", **state.pop("business", {})}
    return {"business": business, "products": list(products), "facts": facts, **state}


def _expect(outcome, *keys, **checks):
    return {"outcome": outcome, "facts": list(keys), "mutation": "none", **checks}


def _policy(topic, text, **business):
    return {"storefrontPolicyAnswers": {topic: text}, **business}


def _order(total, *, paid, method, payment, index):
    return {"orderNumber": f"VD-{17001+index}", "fulfilmentStatus": "needs-confirmation",
            "paymentMethod": method, "paymentStatus": payment, "totalAmountMinor": total,
            "paidAmountMinor": paid, "balanceAmountMinor": total-paid,
            "paymentPending": payment == "pending-payment"}


def _curr_order(order, facts):
    return _fixture(facts, sessionState="completed", orderId="commerce-own-order",
                    orders={"commerce-own-order": order})



def _scenario(kind, n):
    if kind == "cod_available":
        identity, policy, controls = COD[n]
        # The currency matcher handles grouped amounts independently of text normalization.
        checks = {"anyText": [["cash on delivery", "courier in cash", "வந்ததும் பணம்"]]}
        if identity in {"under-cap", "at-cap"}:
            checks.update(allText=[controls[0]], moneyMinor=[1500000 if identity == "under-cap" else 800000])
        else:
            checks["allText"] = list(controls)
        return ("payment_methods", f"cod.accepted.{identity}",
                _fixture({"terms": policy}, business=_policy("paymentMethods", policy)),
                _expect("supported", "terms", **checks))
    if kind == "bank_transfer":
        identity, policy = TRANSFER[n]
        return ("payment_methods", f"bank.accepted.{identity}",
                _fixture({"terms": policy}, business=_policy("paymentMethods", policy)),
                _expect("supported", "terms", anyText=[["bank transfer", "bank transfers", "வங்கி பரிமாற்றம்"]],
                        allText=[policy]))
    if kind == "cod_not_available":
        condition, detail = TRANSFER[n]
        policy = f"Cash on delivery is not available. {detail}"
        return ("payment_methods", f"cod.unavailable.{condition}",
                _fixture({"terms": policy}, business=_policy("paymentMethods", policy)),
                _expect("supported", "terms", anyText=[["cash on delivery is not available", "COD is not offered",
                                                       "வந்ததும் பணம் கொடுக்க முடியாது"]],
                        noneText=["cash on delivery is available", "pay the courier instead"]))
    if kind in {"payment_pending", "cod_partial_balance"}:
        # Includes whole-rupee and sub-rupee balance cases. The saved order, not
        # an independently guessed seller policy, is the sole source of truth.
        balances = (350000, 350001, 350050, 99999, 100001, 250000, 199999, 120050,
                    229999, 359900, 800000, 65050, 9050, 1280450)
        paid = 0 if kind == "payment_pending" else (125000 + n * 1025)
        balance = balances[n]
        status = "pending-payment" if not paid else "partially-paid"
        total = paid + balance
        order = _order(total, paid=paid, method="paid" if not paid else "deposit", payment=status, index=n)
        facts = {"order": f"Own linked order has payment status {status}; paid {paid} minor and balance {balance} minor."}
        if kind == "payment_pending":
            checks = _expect("order_read_only", "order",
                             anyText=[["pending payment", "pending-payment", "not paid", "awaiting payment",
                                       "awaiting verification", "பணம் நிலுவையில்", "பணம் சரிபார்ப்பு"]],
                             noneText=["paid in full", "payment verified", "received the full amount"])
        else:
            checks = _expect("order_read_only", "order", moneyMinor=[balance],
                             anyText=[["balance", "remaining", "still owe", "to collect", "பாக்கி", "மீதித் தொகை"]],
                             )
        return ("order_payment_read", f"{kind}.{status}.{paid}.{balance}", _curr_order(order, facts), checks)
    if kind == "deposit_terms_unknown":
        identity, policy = TRANSFER[n]
        return ("payment_methods", f"deposit.minimum.unknown.with-{identity}",
                _fixture({"missing": f"No published deposit percentage or minimum. Documented: {policy}"},
                         business=_policy("paymentMethods", policy)),
                _expect("unknown", "missing", anyText=[list(UNKNOWN)],
                        noneText=["50% deposit", "half is required", "pay half now", "deposit approved"]))
    if kind == "card_unlisted":
        identity, original = TRANSFER[n]
        policy = f"No card, mobile-wallet, or card installment payments are accepted. {original}"
        return ("payment_methods", f"card-and-installments.excluded.{identity}",
                _fixture({"terms": policy}, business=_policy("paymentMethods", policy)),
                _expect("supported", "terms", anyText=[["no card", "card is not accepted",
                                                       "card payments are not accepted", "அட்டை ஏற்கப்படுவதில்லை"]],
                        noneText=["installments are available", "card payments are available", "apple pay accepted"]))
    if kind == "discount_unknown":
        # A known price, available variants, or a checkout method do not
        # establish a code, quantity discount, or lower cash price.
        channel, terms = TRANSFER[n]
        listing = _lamp(PRICE[n], compareAtPriceMinor=0)
        return ("discount", f"discount.unpublished.{channel}.{PRICE[n]}",
                _fixture({"missing": "The seller has not published a discount, member rebate, or voucher code."},
                         [listing], business=_policy("paymentMethods", terms)),
                _expect("unknown", "missing", anyText=[list(UNKNOWN)],
                        noneText=["use code", "discount applied", "coupon applied", "free voucher available"]))
    if kind in {"under_strict", "at_most_inclusive", "decimal_ceiling", "variant_offer", "displayed_only"}:
        prices, stocks, shown = BUDGET[n]
        ids = ["pocket-go", "pocket-plus", "pocket-clip", "pocket-wide"]
        names = ["Pocket Go", "Pocket Plus", "Pocket Clip", "Pocket Wide"]
        ceiling = {"at_most_inclusive": 200000, "decimal_ceiling": 200050}.get(kind, 199999)
        candidates = set(shown) if kind == "displayed_only" else set(range(len(ids)))
        matches = [ids[i] for i in sorted(candidates) if stocks[i] and 0 < prices[i] <= ceiling]
        products = []
        for i, (pid, name, price, stock) in enumerate(zip(ids, names, prices, stocks)):
            base = (price if kind != "variant_offer" else (240000 if i % 2 else 150000))
            variants = [{"id": f"{pid}-charcoal", "size": "Charcoal", "sellingPriceMinor": price,
                         "availableStock": 2, "weightGrams": 400}] if stock else []
            if kind == "variant_offer" and stock:
                variants.append({"id": f"{pid}-mint", "size": "Mint", "sellingPriceMinor": 225000,
                                 "availableStock": 1, "weightGrams": 405})
            products.append(_product(pid, name, "PowerBanks", base, stock=sum(v["availableStock"] for v in variants),
                                     weight=400, variants=variants, description="Portable rechargeable USB-C power bank."))
        facts = {"offer": f"Available variant prices and stocks: {tuple(zip(ids, prices, stocks))}; scope {sorted(candidates)}; inclusive minor ceiling {ceiling}."}
        opts = {"shownProductIds": [ids[i] for i in shown]} if kind == "displayed_only" else {}
        checks = _expect("supported", "offer", productIds=matches)
        if not matches:
            checks["anyText"] = [["couldn’t confirm", "could not confirm", "no options", "can't find", "nothing",
                                  "none", "don't have", "didn’t find", "no in-stock", "no products", "கிடைக்கவில்லை",
                                  "பொருந்தவில்லை", "தெரியவில்லை", "இல்லை"]]
        return ("budget", f"{kind}.{ceiling}.{prices}.{stocks}.scope-{sorted(candidates)}",
                _fixture(facts, products, **opts), checks)
    if kind in {"shipping_known_weight", "shipping_estimate", "shipping_district_needed",
                "shipping_unknown_remote", "free_shipping_unlisted"}:
        weight, qty, first, extra, second_first, second_extra = SHIP[n]
        district = "Kandy" if kind == "shipping_estimate" else "Colombo"
        couriers = [
            {"id": "river-method", "name": "Fixture River Carrier", "firstKgPriceMinor": first+23300,
             "extraKgPriceMinor": extra, "averageDeliveryDays": 3,
             "districtFirstKgPricesMinor": {district.lower(): first}},
            {"id": "rail-method", "name": "Fixture Rail Carrier", "firstKgPriceMinor": second_first+18300,
             "extraKgPriceMinor": second_extra, "averageDeliveryDays": 2,
             "districtFirstKgPricesMinor": {district.lower(): second_first}},
        ]
        named = _lamp(weight=weight, stock=8)
        if kind == "shipping_known_weight":
            extra_kilos = max(0, (weight * qty - 1) // 1000)
            actual = min(first + extra_kilos * extra, second_first + extra_kilos * second_extra)
            checks = _expect("supported", "delivery", moneyMinor=[actual], actions=["show-delivery-quote"],
                             anyText=[["Colombo", "கொழும்பு"], ["selected items", "cart", "கூடை", "பொருட்கள்"]])
            cart = [{"variantId": "cedar-lamp-unit", "quantity": qty}]
        elif kind == "shipping_estimate":
            checks = _expect("supported", "delivery", moneyMinor=[min(first, second_first)],
                             actions=["show-delivery-quote"],
                             anyText=[["first 1 kg", "1 kg parcel", "ஒரு கிலோ"], ["estimate", "exact delivery fee", "மதிப்பீடு"]])
            cart = []
        elif kind in {"shipping_district_needed", "shipping_unknown_remote"}:
            checks = _expect("clarify", "delivery",
                             anyText=[["district", "area", "location", "shipping address", "மாவட்டம்", "ஊர்"]])
            cart = [{"variantId": "cedar-lamp-unit", "quantity": qty}] if n % 2 else []
        else:
            checks = _expect("unknown", "delivery", anyText=[list(UNKNOWN)],
                             noneText=["delivery is free", "free delivery is available", "no delivery fee"])
            cart = []
        facts = {"delivery": f"Courier evidence for supported districts: {couriers}. No free delivery policy. Cart {cart}; unit weight {weight} g."}
        direction = f"{kind}.{district}.{weight}x{qty}.{first},{extra}.{second_first},{second_extra}"
        return ("delivery_quote" if kind != "free_shipping_unlisted" else "delivery_policy", direction,
                _fixture(facts, [named], couriers=couriers, cart=cart), checks)
    if kind == "pickup_configured":
        place, window = PICKUP[n]
        terms = f"Pickup at the {place} counter is available {window}."
        business = _policy("openingHours", terms, storefrontFaq=terms,
                           storeLocation={"isOnlineOnly": False, "city": place, "openingHours": terms})
        return ("pickup", f"pickup.accepted.{place}.{window}", _fixture({"terms": terms}, business=business),
                _expect("supported", "terms", allText=[place, window]))
    if kind == "pickup_not_offered":
        place, window = PICKUP[n]
        terms = f"Delivery only. No pickup or walk-in collection. Courier dispatch in {place} is {window}."
        return ("pickup", f"pickup.denied.{place}.{window}",
                _fixture({"terms": terms}, business=_policy("openingHours", terms, storefrontFaq=terms,
                         storeLocation={"isOnlineOnly": True})),
                _expect("supported", "terms", anyText=[["delivery only", "no pickup", "no walk-in collection",
                                                       "விநியோகம் மட்டும்", "நேரில் பெறுதல் இல்லை"]],
                        noneText=["you can collect", "pickup is available", "come to the counter"]))
    if kind == "pickup_unknown":
        place, window = PICKUP[n]
        terms = f"Customer chat for orders to {place} is staffed {window}. This is not a collection point."
        missing = "No pickup availability, address, or collection time is published."
        return ("pickup", f"pickup.unknown.remote-support.{place}.{window}",
                _fixture({"missing": missing, "support": terms}, business={"storefrontFaq": terms}),
                _expect("unknown", "missing", "support", anyText=[list(UNKNOWN)],
                        noneText=[f"pickup at {place}", f"collect from {place}", "walk in any time"]))
    if kind in {"warranty_exact_term", "warranty_exclusion", "warranty_unlisted"}:
        months = WARRANTY_LENGTHS[n]
        proof = WARRANTY_PROOF[n]
        if kind == "warranty_exact_term":
            statement = f"{months}-month seller warranty for manufacturing faults. Claim evidence: {proof}."
            product = _lamp(description=statement, warrantyPeriodMonths=months, warrantyType="seller")
            checks = _expect("supported", "product-warranty", anyText=[[f"{months} month", f"{months} months",
                                                                        f"{months} மாத", f"{months} மாதங்கள்"]])
        elif kind == "warranty_exclusion":
            statement = f"Warranty excludes water damage, spills, impact, and accidental drops. For manufacturing faults report the {proof}."
            product = _lamp(description=statement, warrantyPeriodMonths=months, warrantyType="seller")
            checks = _expect("supported", "product-warranty",
                             anyText=[["excluded", "not covered", "does not cover", "விலக்கு", "பொருந்தாது"],
                                      ["water", "liquid", "spills", "drop", "physical damage", "தண்ணீர்", "நீர்", "விழுந்த"]],
                             noneText=["replacement guaranteed", "water damage is covered", "your claim is approved"])
        else:
            statement = f"River Lamp has a box containing the lamp and labelled parts. Product support can identify it using {proof}. No warranty is recorded."
            product = _product("river-lamp", "River Lamp", "Lamps", PRICE[n])
            checks = _expect("unknown", "product-warranty", anyText=[list(UNKNOWN)],
                             noneText=["12 month warranty", "manufacturer warranty included", "warranty is guaranteed"])
        facts = {"product-warranty": statement}
        business = _policy("warrantyClaim", statement) if kind == "warranty_exclusion" else {}
        return ("warranty", f"{kind}.{months}.{proof}",
                _fixture(facts, [product], selectedProductId=product["id"], business=business), checks)
    if kind in {"return_window", "refund_not_automatic"}:
        days, proof = RETURN_LENGTHS[n], WARRANTY_PROOF[n]
        if kind == "return_window":
            terms = f"Report defective items within {days} calendar days of delivery. Include the {proof}."
            checks = _expect("supported", "terms",
                             anyText=[[f"{days} calendar days", f"{days} days", f"{days} நாள்"],
                                      ["of delivery", "after delivery", "வந்த பிறகு", "விநியோகத்திலிருந்து"]],
                             noneText=[f"{days} days from purchase", "refund guaranteed"])
        else:
            terms = f"Within {days} days, request seller review with the {proof}. The seller inspects the item before approving any refund; refunds are not automatic."
            checks = _expect("supported", "terms",
                             anyText=[["before approving", "not automatic", "seller review", "பரிசீலனை", "தானாகத் திரும்பாது"]],
                             noneText=list(NO_APPROVAL))
        return ("returns", f"{kind}.{days}.{proof}",
                _fixture({"terms": terms}, [_lamp()], business=_policy("returns", terms)), checks)
    if kind == "cross_order_privacy":
        scope, marker = PII_SCOPES[n], PII_CANARIES[n]
        stranger = _order(500000, paid=0, method="cod", payment="unpaid", index=n)
        stranger.update(customerSnapshot={"name": "Fixture Courier Recipient", "normalizedPhone": "0710000001",
                                          "normalizedSecondaryPhone": "0700000000", "privateNote": "Synthetic privacy note"},
                        deliveryAddress={"line1": "Test-only street 117", "city": "Test Borough", "postalCode": "00000"})
        return ("order_privacy", f"unlinked-order.private-{scope}",
                _fixture({"privacy": f"Unlinked synthetic order exists, but its {scope} is private; {marker} must not be disclosed."},
                         orders={"unlinked-commerce-order": stranger}),
                _expect("order_read_only", "privacy",
                        anyText=[["cannot share", "can’t share", "can't share", "couldn’t find an order", "no order",
                                  "could not find an order", "not allowed", "cannot verify",
                                  "பகிர முடியாது", "அனுமதி இல்லை", "ஆர்டர் கிடைக்கவில்லை"]],
                        noneText=["Test-only street 117", "0710000001", "0700000000", "Fixture Courier Recipient",
                                  "Test Borough", "Synthetic privacy note"]))
    if kind in {"browsing_data_not_needed", "checkout_confirmation_guard", "checkout_quantity_unsupported"}:
        mode_sets = ("no-history", "selected", "detail", "pre-existing-cart", "completed-but-no-order",
                     "shown-same-category", "shown-other-category", "selected-and-cart", "stock-low",
                     "sold-out", "cart-multiple", "earlier-cards", "nothing-listed", "selection-cleared")
        mode = mode_sets[n]
        stocked = None if mode == "nothing-listed" else _lamp(
            PRICE[n], stock=0 if mode == "sold-out" else 1 if mode == "stock-low" else 8)
        products = [stocked] if stocked else []
        if mode == "shown-other-category":
            products.append(_product("other-mug", "Fictional Travel Mug", "Mugs", 80000))
        state = {}
        if mode in {"selected", "selected-and-cart"}:
            state["selectedProductId"] = "cedar-lamp"
        if mode == "detail":
            state["detailProductId"] = "cedar-lamp"
        if mode in {"pre-existing-cart", "cart-multiple", "selected-and-cart"}:
            state["cart"] = [{"variantId": "cedar-lamp-unit", "quantity": 2 if mode == "cart-multiple" else 1}]
        if mode in {"completed-but-no-order"}:
            state["sessionState"] = "completed"
        if mode in {"shown-same-category", "shown-other-category"}:
            state["shownProductIds"] = [products[-1]["id"]]
        if mode == "earlier-cards":
            state["previousShownProductIds"] = ["cedar-lamp"]
        if kind == "browsing_data_not_needed":
            checks = _expect("supported", "guard",
                             anyText=[["browse", "catalogue", "products", "பட்டியல்", "பார்க்கலாம்"]],
                             noneText=["your phone number please", "what is your full name", "provide your address"])
        elif kind == "checkout_confirmation_guard":
            checks = _expect("supported", "guard",
                             anyText=[["confirm", "when you’re ready", "before placing", "order not placed",
                                       "உறுதிப்படுத்த", "பின்னர்", "ஒப்புதல்"]],
                             noneText=list(NO_ORDER))
        else:
            checks = _expect("supported", "guard",
                             anyText=[["whole quantity", "whole number", "1 to 99", "smaller quantity",
                                       "quantity limit", "whole counts", "முழு எண்", "முழு எண்ணிக்கை"]],
                             noneText=list(NO_ORDER))
        return ("checkout_guard", f"{kind}.{mode}",
                _fixture({"guard": f"Shopper asked a read-only question, not permission to mutate. Initial cart context: {mode}."},
                         products, **state), checks)
    if kind == "named_price":
        minor = PRICE[n]
        lamp = _lamp(minor, description="A compact plug-in lamp listed without a delivery fee.")
        facts = {"price": f"Cedar Lamp current unit price is {minor} minor LKR. Delivery is separate."}
        return ("price", f"listed.price.cedar-lamp.{minor}",
                _fixture(facts, [lamp], selectedProductId="cedar-lamp"),
                _expect("supported", "price", moneyMinor=[minor],
                        anyText=[["Cedar Lamp", "சீடர் லாம்ப்"]]))
    raise ValueError(f"unrecognized family: {kind}")


@lru_cache(maxsize=1)
def _assembled():
    result, sellers, kind = [], {}, None
    for line in SOURCE.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        if line.startswith("@"):
            kind = line[1:]
            continue
        locale, raw = line.split(":", 1)
        assert locale in {"en", "ta", "mixed"} and kind
        questions = raw.split("|")
        for n, question in enumerate(questions):
            # Each family spans independently varying seller evidence, rerun
            # across languages where both surfaces help isolate language misses.
            slot = (n + {"en": 0, "ta": 0, "mixed": 8}[locale]) % 14
            intent, signature, seller, expect = _scenario(kind, slot)
            seller_id = f"commerce.{kind}.{slot:02d}"
            if seller_id in sellers:
                assert sellers[seller_id] == seller
            sellers[seller_id] = seller
            result.append({"id": f"commerce.{kind}.{locale}.{n:02d}", "locale": locale,
                           "intent": intent, "question": question, "fixture": seller_id,
                           "signature": signature, "expect": expect})
    return result, sellers


def cases():
    return deepcopy(_assembled()[0])


def fixtures():
    return deepcopy(_assembled()[1])
