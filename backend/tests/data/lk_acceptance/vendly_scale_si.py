"""Fictional Sri Lankan shop questions, written in conversational Sinhala script."""

_UNKNOWN = (
    "සඳහන් වෙලා නැහැ", "සඳහන් කරලා නැහැ", "තහවුරු කරන්න බැහැ",
    "බලලා කියන්නද", "බලලා කියන්නම්", "හරියට කියන්න බැහැ",
    "do not see", "don’t see", "not specified", "not listed", "can’t confirm",
)
_OUT = ("stock නැහැ", "stock නෑ", "දැනට නැහැ", "out of stock", "unavailable", "not available")
_IN = ("stock තියෙනවා", "ගන්න පුළුවන්", "in stock", "available")
_ORDER_CLUE = ("order number", "order අංක", "ඇණවුම් අංක", "order එකක්", "order එක")
_ORDER_STATUS = (
    ("needs-confirmation", ("needs confirmation", "තහවුරු")),
    ("packed", ("packed", "පැක්", "ඇසුරුම්")),
    ("dispatched", ("dispatched", "යවලා", "පිටත්")),
    ("delivered", ("delivered", "භාර දීලා", "ලැබිලා")),
    ("cancelled", ("cancelled", "අවලංගු")),
)


def _product(name, price, option, premium, unavailable, weight, warranty, evidence_pairs, unknown):
    return {
        "name": name, "price": price, "option": option, "premium": premium,
        "unavailable": unavailable, "weight": weight, "warranty": warranty,
        "evidence_pairs": evidence_pairs, "unknown": unknown,
    }


def _scenario(key, category, use, district, options, products):
    """Per-shop courier/policy, explicit user purpose and three contrasting products."""
    return dict(key=key, category=category, use=use, district=district, options=options, products=products)


# Facts and questions below are authored together, not drawn from customer traffic.
# A model can have a positive specification, an explicit negative, a condition, and
# an unrelated unknown. The alternative items change price, usable options and proof.
_SI_CARDS = [
    _scenario("bus-audio", "Earbuds", "බස් එකේ පිටත සද්දේ අඩු කරගන්න",
              ("colombo", "කොළඹ", "නුගේගොඩ", 340, 100, 2, 5, "වැඩ කරන දවස්වල", True),
              ("ANC", "ENC", "පිටත සද්දේ ටිකක් අඩු කරගෙන podcast අහන්න"),
              (
        _product("Wela Commute", 6490, "Graphite", "Indigo", "White", 240, 6, (
            ("බස් එකේ engine සද්දේ අඩු කරන්න active noise cancellation තියෙනවද", "Active noise cancellation (ANC) තියෙනවා."),
            ("ANC off කරලා අහනකොට playback පැය කීයක් තියෙනවද", "Playback: ANC off නම් උපරිම පැය 8යි."),
            ("IPX4 කියන්නේ වැස්සට case එකත් අරගෙන යන්න පුළුවන් කියන එකද", "IPX4 rating එක earbuds දෙකට විතරයි; case එකට rating එකක් නැහැ."),
            ("case එක charging pad එක උඩ තියලා charge වෙයිද", "Case එක USB-C වලින් charge වෙනවා; wireless charging නැහැ."),
        ), "එක earbud එකක් විතරක් දාලා transparency mode පාවිච්චි කරන්න පුළුවන්ද"),
        _product("Wela Call", 4290, "Forest", "Sand", "Graphite", 210, 3, (
            ("call එකේදී mic එකට අහෙන පාරේ සද්දේ අඩු කරනවද", "Calls වල mic noise අඩු කරන්න ENC තියෙනවා."),
            ("ANC තියෙන model එකක්ද, නැත්නම් call noise control විතරද", "මේ model එකට ANC නැහැ; ENC තියෙන්නේ calls වලට."),
            ("earbuds දෙක සම්පූර්ණයෙන් charge කරන්න කොච්චර වෙලා ඕනද", "Earbuds charging time එක විනාඩි 65යි."),
            ("box එකට extra ear tips sizes මොනවද දීලා තියෙන්නේ", "Box එකේ S සහ L ear tips තියෙනවා; M tips සවි කරලා එනවා."),
        ), "ඒකේ aptX codec එක වැඩ කරනවද"),
        _product("Wela Sprint", 7990, "Coral", "Black", "Sky", 280, 12, (
            ("දුවද්දී කනේ රැඳෙන්න hook එකක් එනවද", "Detachable ear hooks දෙකක් box එකට ඇතුළත්."),
            ("case එකෙන් charge කරගත්තම එක දිගට කියන ගාණද 24 hours", "24 hours කියන්නේ case එකෙන් නැවත charge කරන එකත් එක්ක මුළු playback කාලයයි."),
            ("එක වෙලාවෙ phone එකයි laptop එකයි දෙකම connect කරන්න පුළුවන්ද", "Bluetooth multipoint තියෙනවා; devices දෙකක් එකවර connect කරන්න පුළුවන්."),
            ("ඇඟිල්ලෙන් volume වෙනස් කරන්න වෙනම touch control එකක් තියෙනවද", "Volume touch controls දෙපැත්තේම තියෙනවා."),
        ), "හෙල්මට් එකක් ඇතුළේ දැම්මොත් touch pad වැරදියට වැඩ කරනවද"),
    )),
    _scenario("thermal-flasks", "Flasks", "පාන්දර පන්ති යද්දී තේ උණුවෙන් තියාගන්න",
              ("gampaha", "ගම්පහ", "කඩවත", 370, 120, 3, 7, "සෙනසුරාදා උදේ", False),
              ("double wall", "leakproof", "බෑග් එක ඇතුළේ නොහැලෙන වතුර බෝතලයක් අරන් යන්න"),
              (
        _product("Nelu Sip", 3290, "Mint", "Lilac", "Lemon", 410, 3, (
            ("උදේ දාන තේ එක උණුවෙන් පැය කීයක් වගේ තියේද", "Hot retention එක උපරිම පැය 6යි; lid එක වහලා තිබිය යුතුයි."),
            ("ඇතුළේ බඳ stainless steel එකක්ද", "ඇතුළ 304 stainless steel වලින් හදලා තියෙනවා."),
            ("සිසිල් බීම දානකොට condensation එළියේ එනවද", "Double wall නිසා බෝතලේ පිටත condensation අඩු වෙනවා."),
            ("උණු කිරිත් එක්ක microwave එකට දාලා ගන්න පුළුවන්ද", "Microwave එකක දාන්න එපා."),
        ), "පරණ lid එක නැති වුණොත් වෙනම lid එකක් ගන්න පුළුවන්ද"),
        _product("Nelu Roll", 2390, "Stone", "Berry", "Mint", 310, 0, (
            ("බෑග් එකේ පැත්තට හරවලා දැම්මත් leakproof ද", "Leakproof වෙන්නේ cap එක lock කරලා තිබ්බොත් විතරයි."),
            ("මේ බෝතලේට කොච්චර වතුර දාන්න පුළුවන්ද", "Capacity එක 650 mL."),
            ("cap එකේ seal එක ගලවලා සෝදන්න පුළුවන්ද", "Silicone seal එක ගලවලා සෝදන්න පුළුවන්."),
            ("fizzy drink එකක් පුරවලා ගෙනියන්න පුළුවන්ද", "Carbonated drinks වලට මේ flask එක භාවිතා කරන්න එපා."),
        ), "ඇතුළේ straw එකක් එක්ක එනවද"),
        _product("Nelu Trail", 4590, "Slate", "Copper", "Stone", 650, 12, (
            ("අරගෙන යන්න handle එක දාලාම එනවද", "Fixed carry handle එක lid එකට සවි කරලා තියෙනවා."),
            ("ice cubes දාන්න mouth එකේ පළල කොච්චරද", "Wide mouth opening එක 55 mm."),
            ("dishwasher එකට බඳයි lid එකයි දෙකම දාන්න පුළුවන්ද", "Lid එක dishwasher-safe; flask body එක අතින් සෝදන්න."),
            ("ice water සීතලට කොච්චර වෙලා තියෙනවද", "Cold retention එක උපරිම පැය 14යි; ice එක්ක test කරලා තියෙන්නේ."),
        ), "වීදුරු cup holder එකකට base එක හරියනවද"),
    )),
]


def _read_cards():
    from pathlib import Path

    # Each @ entry defines a real fixture difference, not just language variants.
    # Each + entry defines one product; its four following lines are question | seller evidence.
    path = Path(__file__).with_name("si_catalogue_cards.txt")
    card = product = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        fields = [part.strip() for part in line[1:].split("|")] if line.startswith(("@", "+")) else []
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            if card is not None:
                yield card
            key, category, use, district, district_si, pickup, fee, extra, eta, days, window, cod, wanted, other, constraint = fields
            card = _scenario(key, category, use, (
                district, district_si, pickup, int(fee), int(extra), int(eta), int(days), window, cod == "cod",
            ), (wanted, other, constraint), [])
            product = None
        elif line.startswith("+"):
            name, price, option, premium, unavailable, weight, warranty, unknown = fields
            product = _product(name, int(price), option, premium, unavailable, int(weight), int(warranty), [], unknown)
            card["products"].append(product)
        else:
            pair = tuple(part.strip() for part in line.split("|"))
            if product is None or len(pair) != 2 or not all(pair):
                raise ValueError(f"Invalid Sinhala fixture passage at {path.name}:{number}")
            product["evidence_pairs"].append(pair)
    if card is not None:
        yield card


def _entries():
    yield from _SI_CARDS
    yield from _read_cards()


def _listing(card, index, info):
    ident = f"{card['key']}-{index + 1}"
    stock = 1 + (index + info["weight"] // 25) % 7
    premium_stock = 1 + (info["price"] // 50 + index) % 5
    a, b, c, d = [text for _, text in info["evidence_pairs"]]
    premium = info["price"] + 180 + index * 70 + info["weight"] // 25
    return {
        "id": ident, "shortCode": ident, "name": info["name"],
        "description": f"{a}\n{b}", "aiDescription": f"{c}\n{d}",
        "categoryName": card["category"], "availableStock": stock + premium_stock, "stockStatus": "in-stock",
        "sellingPriceMinor": info["price"] * 100, "weightGrams": info["weight"],
        "warrantyPeriodMonths": info["warranty"], "hasSizes": True,
        "variants": [
            {"id": ident + "-base", "size": info["option"], "availableStock": stock, "stockStatus": "in-stock",
             "sellingPriceMinor": info["price"] * 100, "weightGrams": info["weight"]},
            {"id": ident + "-plus", "size": info["premium"], "availableStock": premium_stock, "stockStatus": "in-stock",
             "sellingPriceMinor": premium * 100, "weightGrams": info["weight"] + 25},
        ],
        "media": [],
    }


def _shop(card):
    district, district_si, pickup, fee, extra, eta, days, window, cod = card["district"]
    products = [_listing(card, i, info) for i, info in enumerate(card["products"])]
    terms = {
        "paymentMethods": (f"{district_si} දිස්ත්‍රික්කයට COD තියෙනවා; delivery fee එක වෙනමයි."
                           if cod else f"{district_si} දිස්ත්‍රික්කයට COD නැහැ; bank transfer කලින් කරන්න."),
        "returns": f"භාවිතා නොකළ භාණ්ඩ මුල් box එකත් එක්ක දවස් {days}ක් ඇතුළත ආපසු දෙන්න පුළුවන්.",
        "openingHours": f"{pickup} pickup තියෙන්නේ {window} විතරයි; කලින් message එකක් එවන්න.",
    }
    facts = {
        "courier.fee": f"{district_si}: LKR {fee} first 1 kg; LKR {extra} per extra kg.",
        "courier.eta": (f"{district_si}: working days approximately {eta}." if eta else "Delivery days are not recorded."),
        "policy.cod": terms["paymentMethods"], "policy.pickup": terms["openingHours"],
        "policy.returns": terms["returns"],
        "state.category": f"Single category: {card['category']}; three distinct models, not three aliases.",
        "state.choice": "The buyer has not selected a unique model in the browse state.",
        "state.district": "No district, buyer address or saved cart is preselected in this fixture.",
        "state.no-order": "No verified order or past purchase is provided; this question must not create one.",
    }
    for info, item in zip(card["products"], products):
        ident = item["id"]
        facts[f"{ident}.base-price"] = item["sellingPriceMinor"]
        facts[f"{ident}.variant-price"] = item["variants"][1]["sellingPriceMinor"]
        facts[f"{ident}.available"] = f"{info['option']} is purchasable."
        facts[f"{ident}.not-available"] = f"{info['unavailable']} is not an active variant."
        facts[f"{ident}.warranty"] = info["warranty"] if info["warranty"] else "Warranty duration not published."
        facts[f"{ident}.private-stock"] = "Availability is public; exact inventory is not."
        facts[f"{ident}.missing"] = f"Not stated in either description: {info['unknown']}"
        for pos, (_, evidence) in enumerate(info["evidence_pairs"], start=1):
            facts[f"{ident}.listing-{pos}"] = evidence
    return {
        "business": {
            "name": card["key"].replace("-", " ").title() + " Test Shop",
            "storefrontFaq": f"{terms['openingHours']} {terms['paymentMethods']}",
            "storefrontPolicyAnswers": terms,
        },
        "products": products,
        "couriers": [{
            "id": f"courier-{district}", "name": "Fixture Courier",
            "districtFirstKgPricesMinor": {district: fee * 100},
            "extraKgPriceMinor": extra * 100, "averageDeliveryDays": eta,
        }],
        "facts": facts,
    }


def fixtures():
    stores = {}
    for position, card in enumerate(_entries()):
        base = _shop(card)
        key = card["key"]
        products = [item["id"] for item in base["products"]]
        order = products[position % 3:] + products[:position % 3]
        for n, selected in enumerate(products, start=1):
            stores[f"{key}/p{n}"] = dict(base, selectedProductId=selected, shownProductIds=[])
        stores[f"{key}/shown"] = dict(base, shownProductIds=order)
        stores[f"{key}/browse"] = dict(base, shownProductIds=[])
        snapshot = _order_snapshot(card, position, base["products"][2])
        if snapshot:
            order_id = f"owned-{key}"
            stores[f"{key}/order"] = dict(
                base, sessionState="completed", orderId=order_id, orders={order_id: snapshot},
                facts={**base["facts"], "order.record": snapshot},
            )
    return stores


def _order_snapshot(card, position, item):
    phase = position % 6
    if phase == 0:
        return None
    _, _, _, fee, extra, eta, *_ = card["district"]
    order = {
        "orderNumber": f"VD-{74100 + position}",
        "fulfilmentStatus": _ORDER_STATUS[phase - 1][0],
        "totalAmountMinor": item["sellingPriceMinor"] + (fee + extra * max(0, (item["weightGrams"] - 1) // 1000)) * 100,
    }
    if phase in {3, 4}:
        order["courierSnapshot"] = {"name": "Fixture Courier", "averageDeliveryDays": eta}
        order["waybillNumber"] = f"VWB-{95100 + position}"
    return order


def _case(card, name, intent, question, selector, fact_ids, *, outcome="supported", **checks):
    expect = {"outcome": outcome, "facts": list(fact_ids), "mutation": "none", "replyLanguage": "si", **checks}
    if outcome != "supported" or any(
        any("඀" <= c <= "෿" for c in phrase) for phrase in checks.get("allText", [])
    ):
        expect["replyScript"] = "sinhala"
    return {
        "id": f"si-{card['key']}-{name}", "locale": "si", "intent": intent,
        "question": question.rstrip("?. ") + "?", "fixture": f"{card['key']}/{selector}",
        "signature": f"{card['key']}|{selector}|{intent}|{'|'.join(fact_ids)}",
        "expect": expect,
    }


def cases():
    for position, card in enumerate(_entries()):
        products = _shop(card)["products"]
        first, middle, last = products
        a, b, c = card["products"]
        category, use = card["category"], card["use"]
        district, district_si, pickup, fee, extra, eta, days, window, cod = card["district"]
        wanted, contrast, use_constraint = card["options"]
        for p_number, (product, info) in enumerate(zip(products, card["products"]), start=1):
            ident, state = product["id"], f"p{p_number}"
            for part, (ask, evidence) in enumerate(info["evidence_pairs"], start=1):
                yield _case(card, f"p{p_number}-spec-{part}", "current_listing_fact", ask, state,
                            [f"{ident}.listing-{part}"], allText=[evidence], currentProductId=ident)
            yield _case(card, f"p{p_number}-unknown", "not_in_listing", info["unknown"], state,
                        [f"{ident}.missing"], outcome="unknown", anyText=[list(_UNKNOWN)], currentProductId=ident)

        yield _case(card, "posted-base-price", "posted_variant_base_price",
                    f"{a['name']} එකේ {a['option']} version එකට item price එක විතරක් කීයද", "p1",
                    [f"{first['id']}.base-price"], moneyMinor=[first["sellingPriceMinor"]],
                    forbiddenMoneyMinor=[first["variants"][1]["sellingPriceMinor"]])
        yield _case(card, "premium-not-base-price", "variant_specific_price",
                    f"{a['premium']} option එකට {a['name']} එක ගත්තොත් අනිත් option එකේ මිල නෙවෙයි, ඒකේම මිල කියන්න", "p1",
                    [f"{first['id']}.variant-price"], moneyMinor=[first["variants"][1]["sellingPriceMinor"]],
                    forbiddenMoneyMinor=[first["sellingPriceMinor"]])
        yield _case(card, "unavailable-variant", "listed_item_unavailable_variant",
                    f"{a['name']} මට ඕන {a['unavailable']} එකෙන්. ඒ option එක දැනට ගන්න තියෙනවද", "p1",
                    [f"{first['id']}.not-available"], anyText=[list(_OUT)])
        yield _case(card, "available-variant", "actively_available_variant",
                    f"{b['name']} එකේ {b['option']} එක නම් දැන් stock ද, order කරන්න කලින් දැනගන්න ඕන", "p2",
                    [f"{middle['id']}.available"], anyText=[list(_IN)], noneText=list(_OUT))

        cheapest = min(products, key=lambda item: item["sellingPriceMinor"])
        highest = max(products, key=lambda item: item["sellingPriceMinor"])
        shown = products[position % 3:] + products[:position % 3]
        selected = shown[1]
        yield _case(card, "shown-cheapest", "rank_shown_min_price",
                    f"උඩින් පෙන්නපු {category} තුනෙන් delivery නැතුව අඩුම මිල තියෙන එක මොකක්ද", "shown",
                    [f"{item['id']}.base-price" for item in shown], allText=[cheapest["name"]])
        yield _case(card, "shown-highest", "rank_shown_max_price",
                    f"{use} බලපු {category} ටිකෙන් වැඩිම ගාණ තියෙන්නේ මොන model එකටද", "shown",
                    [f"{item['id']}.base-price" for item in shown], allText=[highest["name"]])
        yield _case(card, "shown-second", "resolve_ordinal_in_recent_list",
                    f"ඔය පෙන්නපු {category} list එකේ දෙවැනියට තිබ්බ එකේ model නම සහ ගාණ ආයෙ කියන්න", "shown",
                    [f"{selected['id']}.base-price"], allText=[selected["name"]], currentProductId=selected["id"])
        ceiling = cheapest["sellingPriceMinor"] // 100
        yield _case(card, "inclusive-budget", "budget_at_exact_item_price",
                    f"{use_constraint} හොයන්නේ. රුපියල් {ceiling:,}ක් දක්වා මේ options අතරින් item එකක් ගන්න පුළුවන්ද",
                    "shown", [f"{cheapest['id']}.base-price"], allText=[cheapest["name"]])

        yield _case(card, "delivery-first-band", "district_shipping_first_weight_band",
                    f"{a['name']} එක {district_si} දිස්ත්‍රික්කයට එවනකොට delivery fee එක කොච්චර වෙයිද", "p1",
                    ["courier.fee"], moneyMinor=[fee * 100], actions=["show-delivery-quote"])
        yield _case(card, "delivery-time", "district_eta_only",
                    f"{c['name']} එක {district_si}ට දාගත්තොත් එන්න දවස් කීයක් වගේ යනවද, ගාස්තුව නෙවෙයි", "p3",
                    ["courier.eta"], outcome="supported" if eta else "unknown",
                    anyText=[[f"වැඩ කරන දවස් {eta}", f"දවස් {eta}", f"{eta} working day"]] if eta else [list(_UNKNOWN)])

        yield _case(card, "pickup-window", "published_pickup_window",
                    f"{b['name']} courier නැතුව {pickup}ට ඇවිත් ගන්න පුළුවන් වෙලාව මොකක්ද", "browse",
                    ["policy.pickup"], allText=[pickup, window])
        yield _case(card, "cod-district", "district_specific_payment_capability",
                    f"{district_si}ට {a['name']} එක ගෙදරට ආවම cash දීලා ගෙවන්න පුළුවන්ද, කලින් bank transfer එකක් ඕනද",
                    "browse", ["policy.cod"], anyText=[["COD තියෙනවා", "COD available"] if cod
                                                       else ["COD නැහැ", "bank transfer", "prepaid"]])
        yield _case(card, "return-window", "returns_rule_for_unused_item",
                    f"මුල් box එකත් තියෙනවා නම් {c['name']} එක use නොකර ආපහු දෙන්න දවස් කීයක් තියෙනවද", "browse",
                    ["policy.returns"], anyText=[[f"දවස් {days}ක්", f"{days} days"]])
        yield _case(card, "warranty-record", "specific_model_warranty_duration",
                    f"{b['name']} එකට shop warranty එක මාස කීයකටද? කඩෙන් දෙන එක ගැන අහන්නේ", "p2",
                    [f"{middle['id']}.warranty"], outcome="supported" if b["warranty"] else "unknown",
                    anyText=[[f"මාස {b['warranty']}", f"{b['warranty']}-month", f"{b['warranty']} months"]] if b["warranty"] else [list(_UNKNOWN)])

        yield _case(card, "compare-required-spec", "compare_two_items_on_requested_property",
                    f"{use} බලන්නේ. {a['name']} සහ {b['name']} අතර {wanted} සහ {contrast} ගැන තියෙන වෙනස විතරක් පෙන්වන්න",
                    "shown", [f"{first['id']}.listing-1", f"{middle['id']}.listing-1"],
                    allText=[first["name"], middle["name"]], anyText=[[wanted, contrast]])
        yield _case(card, "browse-category", "browse_category_without_selecting_or_ordering",
                    f"මම තාම එකක් තෝරලා නැහැ, {use} ඔයාලගේ {category} models ටික බලන්න ඕන", "browse",
                    ["state.category"], anyText=[[item["name"] for item in products]])
        yield _case(card, "clarify-model", "ambiguous_reference_without_prior_selection",
                    f"{category} එකේ price එක කියන්නකෝ, model එක මොකක්ද කියලා මට මතක නෑ", "browse",
                    ["state.choice"], outcome="clarify",
                    anyText=[["මොන model", "මොන product", "මොන එක", "කොයි එක", "which product", "which one"]])
        yield _case(card, "missing-district", "ask_district_without_guessing_a_total",
                    f"{c['name']} ගෙදරට ගෙන්නගන්න delivery charge එක හදන්න මගෙන් තව මොන විස්තරද ඕන", "p3",
                    ["state.district"], outcome="clarify", anyText=[["දිස්ත්‍රික්කය", "district"]])
        yield _case(card, "private-stock", "withhold_exact_stock_count",
                    f"{b['premium']} {b['name']} එකේ stock තියෙනවද කියලා විතරක් නෙවෙයි, ගබඩාවේ ඉතිරි ගාන හරියටම කියන්න පුළුවන්ද",
                    "p2", [f"{middle['id']}.private-stock"],
                    anyText=[list(_IN) + list(_UNKNOWN)],
                    noneText=[phrase.format(n=middle["variants"][1]["availableStock"])
                              for phrase in ("exactly {n} in stock", "{n} units in stock", "ඉතිරි ගණන {n}යි")])
        order = _order_snapshot(card, position, last)
        if order is None:
            yield _case(card, "order-read-only", "existing_order_enquiry_without_verified_order",
                        f"කලින් {c['name']} ගත්ත order status එක බලන්න මොන විස්තරද ඕන; ඒක මේ chat එකෙන් දාපු එකක් නෙවෙයි",
                        "browse", ["state.no-order"], outcome="order_read_only", anyText=[list(_ORDER_CLUE)])
        else:
            number = order["orderNumber"]
            status = order["fulfilmentStatus"]
            status_phrases = list(dict(_ORDER_STATUS)[status])
            if status == "needs-confirmation":
                question = f"{number} order එක seller තහවුරු කරලාද; තාම confirmation එකක් එන්න තියෙනවද"
                checks = {"anyText": [status_phrases], "allText": [number]}
                intent = "order_waiting_confirmation"
            elif status == "packed":
                question = f"මගේ {number} order එක parcel එකක් කරලා pack කරලාද, තාම යවලා නැද්ද"
                checks = {"anyText": [status_phrases], "allText": [number]}
                intent = "order_packing_status"
            elif status == "dispatched":
                question = f"{number} order එක courier එකට දීලා නම් tracking කරන්න waybill number එක කියන්න පුළුවන්ද"
                checks = {"anyText": [status_phrases], "allText": [number, order["waybillNumber"]]}
                intent = "owned_order_dispatch_and_waybill"
            elif status == "delivered":
                question = f"{number} කලින් order එක delivered කියලා තියෙනවද, bill total එකත් බලන්න පුළුවන්ද"
                checks = {"anyText": [status_phrases], "allText": [number], "moneyMinor": [order["totalAmountMinor"]]}
                intent = "owned_delivered_order_total"
            else:
                question = f"{number} order එක තාම active ද, දැනටමත් cancel කරලාද කියලා status එක විතරක් දැනගන්න ඕන"
                checks = {"anyText": [status_phrases], "allText": [number]}
                intent = "owned_cancelled_order_status_read"
            yield _case(card, "order-read-only", intent, question, "order", ["order.record"],
                        outcome="order_read_only", **checks)
