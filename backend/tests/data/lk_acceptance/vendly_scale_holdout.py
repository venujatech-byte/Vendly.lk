"""Manually authored fictional shop cases, deliberately not prompt-training examples.

Rows ask distinct conditions or decision facets; no translation siblings, production
chat text, real policy promises or live model calls. Facts are test evidence, not an
assertion about real sellers or platform policies.
"""
from copy import deepcopy


_FIXTURES = {}
_CASES = []

SI = "si"
SL = "si-Latn"
MX = "mixed"
YES = "supported"
NO = "unknown"
ASK = "clarify"
READ = "order_read_only"

UNCERTAIN = (
    "not listed", "not specified", "not stated", "can't confirm", "cannot confirm", "not enough information",
    "සඳහන් කරලා නැ", "සඳහන් කර නැ", "තහවුරු කරන්න බැ", "දන්නේ නැ", "දක්වා නැ", "විස්තර නැ",
    "thahawuru karanna ba", "kiyala na", "sadahan karala na", "details naha", "listing eke na",
)


def _q(key, locale, question, outcome, refs, *required, no, money=(), ids=None, current=None,
       reply_language=None, reply_script=None):
    # Each group accepts localized spelling/phrasing. At least one item per
    # group must be present, so two conjunctive facts cannot collapse to one.
    return key, locale, question, outcome, refs.split(), required, no, money, ids, current, reply_language, reply_script


def _f(slug, intent, facts, rows, *, business=None, products=(), selected=None, shown=(), topic=None, state=None, context=None):
    fixture_id = "holdout." + slug
    assert fixture_id not in _FIXTURES
    policy_text = " ".join(text for key, text in facts.items() if not key.startswith("absent-"))
    seller = {"name": "Fictional Holdout Shop"}
    if topic:
        seller["storefrontPolicyAnswers"] = {topic: policy_text}
    seller.update(business or {})
    fixture = {"business": seller, "products": list(products), "facts": dict(facts)}
    if selected:
        fixture["selectedProductId"] = selected
    if shown:
        fixture["shownProductIds"] = list(shown)
    if state:
        fixture["sessionState"] = state
    fixture.update(context or {})
    _FIXTURES[fixture_id] = fixture
    for key, locale, question, outcome, refs, required, no, money, ids, current, reply_language, reply_script in rows:
        assert keys_present(refs, facts), (slug, key, refs)
        assert required and no, (slug, key)
        expected = {
            "outcome": outcome, "facts": refs, "mutation": "none",
            "anyText": [[item] if isinstance(item, str) else list(item) for item in required],
            "noneText": list(no),
        }
        if money:
            expected["moneyMinor"] = list(money)
        if ids is not None:
            expected["productIds"] = list(ids)
        if current is not None:
            expected["currentProductId"] = [current]
        if reply_language:
            expected["replyLanguage"] = reply_language
        if reply_script:
            expected["replyScript"] = reply_script
        _CASES.append({
            "id": f"{fixture_id}.{key}", "locale": locale, "intent": intent, "question": question,
            "fixture": fixture_id, "signature": f"{intent}:{slug}:{key}", "expect": expected,
        })


def keys_present(keys, values):
    return bool(keys) and all(key in values for key in keys)


def _p(pid, name, category, price, facts, *, stock=5, sizes=None):
    """A normal public product projection; missing fact notes are not injected."""
    return {
        "id": pid, "name": name, "categoryName": category, "sellingPriceMinor": price * 100,
        "description": " ".join(text for key, text in facts.items() if not key.startswith("absent-")),
        "availableStock": stock, "weightGrams": 400,
        "variants": [
            {"id": f"{pid}-{index + 1}", "size": label, "availableStock": quantity, "sellingPriceMinor": amount * 100,
             "weightGrams": 400}
            for index, (label, quantity, amount) in enumerate(sizes or [("Standard", stock, price)])
        ],
    }


def fixtures():
    return deepcopy(_FIXTURES)


def cases():
    return deepcopy(_CASES)


# Real lookup keys from Vendly's public seller projection and deliberately
# fictional policy terms. Each family has independent decision facets.
_f("sealed-return", "returns", {
    "window": "Unopened lamps can be returned within 10 calendar days of delivery.",
    "opened": "Opening the numbered seal excludes a change-of-mind return, even if the lamp was never used.",
    "wrong": "A wrong item can be sent for review after the seal has been opened.",
    "proof": "For wrong-item review, include the parcel label and a photo.",
    "fee": "The customer pays the courier fee for a change-of-mind return.",
    "absent-method": "The seller did not publish a refund payment method.",
}, [
    _q("unused-opened", SI, "සීල් එක ඇරලා විතරයි, පාවිච්චි කළේ නැහැ. අදහස වෙනස් වුණොත් ලාම්පුව ආපසු භාර ගන්නවද?", YES, "opened", ("seal", "සීල්", "මුද්‍රාව"), ("excludes", "not eligible", "බැහැ", "ba"), no=("return accepted", "භාර ගන්නවා")),
    _q("wrong-after-opening", SL, "Parcel eke awith thiyenne wena item ekak. Seal kadala baluwath review ekata yawanna puluwanda?", YES, "wrong", ("wrong item", "වැරදි", "wena item"), ("review", "පරීක්ෂා", "balanna"), no=("refund approved", "claim closed")),
    _q("calendar-window", SI, "දවස් 10 ගණන් කරන්නේ ගෙදරට ලැබුණු දවසේ ඉඳන්ද, මම ඇණවුම් කළ දවසේ ඉඳන්ද?", YES, "window", "10", ("from delivery", "of delivery", "ලැබුණු", "labunu"), no=("10 days from purchase", "working days")),
    _q("proof-needs-label", SL, "Wena lamp ekak awoth photo ekak witharak hari da, parcel label ekath oneda?", YES, "proof", ("label", "ලේබලය"), ("photo", "photograph", "ඡායාරූප", "ඡායාරූපයක්"), no=("photo is enough", "label optional")),
    _q("return-postage", SI, "හිත වෙනස් වෙලා නොවිවෘත ලාම්පුව ආපසු එවද්දී කුරියර් ගාස්තුව ගෙවන්නේ කවුද?", YES, "fee", ("customer pays", "you pay", "ඔබ ගෙව", "oyalama gewanna"), no=("free return shipping", "seller pays the courier")),
    _q("bank-refund-route", SL, "Return eka approve unoth refund eka bank account ekatada original card ekatada?", NO, "absent-method", UNCERTAIN, no=("to your bank account", "back to your card")),
    _q("delivery-gift-mixed", MX, "It was sent as a gift. ලබපු කෙනාට වැරදි ලාම්පුවක් ලැබුණොත්, ඒක ඇරලා බලලා තිබුණත් මුලින්ම එවන්න ඕන මොනවාද?", YES, "wrong proof", ("label", "ලේබල"), ("photo", "photograph", "ඡායාරූප", "ඡායාරූපයක්"), no=("sealed only", "return refused")),
], topic="returns")

_f("size-exchange", "exchanges", {
    "window": "An unworn size exchange request must be made within seven days of delivery.",
    "tag": "The original tags must still be attached.",
    "stock": "An exchange is subject to stock of the requested size.",
    "price": "If the replacement size costs more, the customer pays the listed difference.",
    "post": "Exchanges are accepted by post or at the Kadawatha counter; postal requests still need order proof.",
    "discount": "Clearance sizes are not eligible for voluntary exchanges.",
    "absent-gift": "The seller did not say an unnumbered gift note replaces order proof.",
}, [
    _q("clearance-other-size", SI, "Clearance එකෙන් ගත්ත කමිසය ඇඳලා නැහැ. ප්‍රමාණය විතරක් මාරු කරගන්න පුළුවන්ද?", YES, "discount", ("clearance", "නිෂ්කාශන"), ("not eligible", "cannot", "බැහැ", "ba"), no=("exchange confirmed", "eligible for all sizes")),
    _q("replacement-cost-more", SL, "Size exchange ekedi aluth size eke price wadi nam mama gewanne difference eka witharada?", YES, "price", ("difference", "වෙනස"), ("customer pays", "you pay", "ගෙව", "gewanna"), no=("no extra charge", "same price guaranteed")),
    _q("removed-tag", SI, "දවස් 3යි, මම ඇඳලත් නැහැ. ඒත් ටැග් එක කපලා. මාරු කරගන්න ටැග් එක නැවත අමුණන්න පුළුවන්ද?", YES, "tag", ("tags", "ටැග්"), ("attached", "අමුණ", "thiyenna oni"), no=("you can reattach", "tags are optional")),
    _q("postal-order-proof", SL, "Kadawatha enna behe. Post eken exchange karaddi order proof eka danna oneda?", YES, "post", ("post", "තැපෑල"), ("proof", "ඇණවුම් සාක්ෂි", "order proof"), no=("post not accepted", "proof not needed")),
    _q("gift-note", MX, "I only have the gift note. Order number එක නැති gift note එකෙන්ම තැපෑලෙන් මාරු කරගන්න පුළුවන්ද?", NO, "post absent-gift", ("proof", "සාක්ෂි"), UNCERTAIN, no=("gift note is enough", "exchange approved")),
    _q("size-stock", SI, "මාරු කරනකම් ඉල්ලන අලුත් ප්‍රමාණය වෙන්කරලා තියනවාද?", YES, "stock", ("subject to stock", "available stock", "තොග", "stock"), no=("your size is reserved", "stock guaranteed")),
    _q("notice-not-arrival", SL, "Badu lebila dawas haya. Request ekak ada dammoth parcel eka dawas hatakata passe enna puluwan da?", YES, "window", ("seven", "7", "හත"), ("request", "ඉල්ලීම"), no=("must arrive within seven days", "parcel already approved")),
], topic="exchanges")

_f("defect-warranty", "warranty", {
    "seller": "The Lamp Dock has a six-month seller warranty for manufacturing defects only.",
    "excluded": "Dropped or liquid-damaged items are excluded.",
    "receipt": "A warranty claim needs the order reference and a photo of the model label.",
    "review": "The seller inspects the unit before deciding repair or replacement.",
    "location": "Warranty drop-off is at the Rajagiriya service desk on Tuesdays and Thursdays only.",
    "absent-brand": "The seller did not list cover from the manufacturer or brand authorization.",
    "absent-turnaround": "No fixed inspection turnaround is published.",
}, [
    _q("seller-not-brand", SI, "Lamp Dock එකේ වගකීම දෙන කෙනා කවුද? Brand එකේ official warranty එකක්ද?", YES, "seller absent-brand", ("seller", "විකුණුම්කරු", "shop"), ("six-month", "six months", "6 months", "මාස හය", "මාස 6"), no=("official manufacturer warranty included", "brand-authorized retailer")),
    _q("spill-excluded", SL, "Cup ekak peralila liquid giya nam warranty claim karanna puluwanda?", YES, "excluded", ("liquid", "දියර", "වතුර"), ("excluded", "not covered", "බැහැ", "na"), no=("covered for water", "replacement confirmed")),
    _q("label-photo", SI, "වගකීම් ඉල්ලීමකට Order ID එක හොයාගත්තා. එයට අමතරව මොන ඡායාරූපයද ඕන?", YES, "receipt", ("model label", "මාදිලි ලේබල", "label"), ("photo", "photograph", "ඡායාරූප", "ඡායාරූපයක්"), no=("product photo only", "no photo needed")),
    _q("inspection-first", SL, "Warranty claim eka approve nam aluth ekakma denna oneda, repair karanna puluwan da?", YES, "review", ("inspect", "inspects", "inspection", "පරීක්ෂා", "balala"), ("repair", "repair or replacement", "අලුත්වැඩියා"), no=("replacement guaranteed", "repair guaranteed")),
    _q("friday-counter", MX, "Friday works for me. රාජගිරියට සිකුරාදා warranty claim එක භාර දෙන්න පුළුවන්ද?", YES, "location", ("tuesday", "අඟහරුවාදා"), ("thursday", "බ්‍රහස්පතින්දා"), no=("open on friday", "friday drop-off available")),
    _q("inspection-sla", SL, "Service desk ekata dunnama inspection eka same day da, dawas keeyak innada?", NO, "absent-turnaround review", UNCERTAIN, no=("same day inspection", "within 24 hours")),
    _q("age-not-all-defects", SI, "මාස 4කින් ස්විච් එක අක්‍රියයි. මාස හයක වගකීම තිබුණාට හේතුව නොබලා එකපාර මාරු කරනවද?", YES, "seller review", ("manufacturing defects", "නිෂ්පාදන දෝෂ"), ("inspect", "inspects", "inspection", "පරීක්ෂා", "balala"), no=("automatic replacement", "guaranteed approval")),
], topic="warrantyClaim")

_f("pickup-cutoff", "pickup", {
    "place": "Pickup takes place at the Kirulapone counter, not the distribution warehouse.",
    "weekday": "Weekday collection is 12:30 to 18:00 after seller confirmation.",
    "sat": "Saturday pickup is 09:30 to 12:00 and must be confirmed by Friday 17:00.",
    "sun": "There are no Sunday collections.",
    "third": "A third party can collect using the pickup reference after the buyer tells the seller their name.",
    "absent-five": "No grace period after closing is published.",
    "absent-fee": "No pickup fee or discount is stated.",
}, [
    _q("warehouse-not-counter", SI, "බෙදාහැරීමේ ගබඩාවට ළඟයි. එතනින්ම මගේ ඇණවුම අරගන්න පුළුවන්ද?", YES, "place", ("kirulapone", "කිරුළපන"), ("counter", "කවුන්ටර"), no=("collect at the warehouse", "warehouse pickup is available")),
    _q("sat-deadline", SL, "Saturday ude 10ta pickup karanna Fri hawasa 5 wenakota confirm karanna oni da?", YES, "sat", ("friday", "සිකුරාදා", "fri"), ("17:00", "5 pm", "5.00", "5ට"), no=("confirm on saturday", "no need to confirm")),
    _q("weekday-start", SI, "සතියේ දවසක උදේ 11.30ට එන්න පුළුවන්ද? Pickup එක තහවුරු කරගෙන තියෙන්නේ.", YES, "weekday", "12:30", ("18:00", "6 pm", "6.00"), no=("11:30 pickup", "open at 11:30")),
    _q("sunday-no", SL, "Anith dawas busy. Irida vitara enna puluwan; pickup counter eka Irida arinawada?", YES, "sun", ("no sunday", "sunday collections", "ඉරිදා", "irida"), ("no", "closed", "නැ", "na"), no=("sunday pickup is available", "open sunday")),
    _q("delegate-requirements", MX, "My sister is coming instead. මම කලින් කඩේට ඇගේ නම කියන්න ඕනද, reference එක විතරක් ඇතිද?", YES, "third", ("name", "නම"), ("reference", "යොමු"), no=("reference alone", "name is not needed")),
    _q("grace-not-guaranteed", SL, "Weekday eka 6.05ta enna wenawa, late unath min 5k hold karanawada?", NO, "weekday absent-five", UNCERTAIN, no=("five minute grace", "6:05 is fine")),
    _q("pickup-saves-fee", SI, "කිරුළපනින් අරගෙන යනවට වෙනම ගාස්තුවක් හෝ වට්ටමක් තියෙනවද?", NO, "absent-fee place", UNCERTAIN, no=("pickup is free", "pickup discount")),
], topic="openingHours", business={"storeLocation": {"isOnlineOnly": False, "city": "Kirulapone"}})

_f("zone-delivery", "delivery", {
    "base": "This shop delivers small parcels within the listed Colombo and Gampaha service zones.",
    "kaduwela": "Kaduwela is a serviced Colombo zone, but Maradana delivery uses the separate city schedule.",
    "mount": "Mount Lavinia deliveries run on Wednesday and Saturday.",
    "islands": "Items do not ship to offshore islands.",
    "pobox": "A street address is required; parcels are not sent to P.O. boxes.",
    "heavy": "Items above 12 kg require a seller quote before route confirmation.",
    "absent-fee": "No courier fee for Kaduwela was provided.",
}, [
    _q("separate-zone", SI, "මරදානටත් කඩුවෙලට වගේම එකම delivery schedule එකද තියෙන්නේ?", YES, "kaduwela", ("maradana", "මරදාන"), ("separate", "වෙනම", "wenama"), no=("same schedule", "same delivery days")),
    _q("mount-named-days", SL, "Mount Lavinia walata weekday ekak saha weekend ekak delivery karanawa kiwwa, mona dawas dekada?", YES, "mount", ("wednesday", "බදාදා"), ("saturday", "සෙනසුරාදා"), no=("sunday delivery", "daily delivery")),
    _q("island-not-mainland", SI, "ප්‍රධාන භූමියෙන් පිට දූපතකට මේ කුඩා පැකට් එක එවන්න පුළුවන්ද?", YES, "islands", ("offshore", "දූපත්", "island"), ("not", "නො", "බැ", "na"), no=("islandwide including islands", "offshore delivery available")),
    _q("pobox-same-zone", SL, "Gampaha service area eke P.O. box number ekak witharak address ekata dunnama hari da?", YES, "pobox", ("street address", "වීදි ලිපිනය", "real address"), no=("po box accepted", "p.o. box is fine")),
    _q("weight-rule", MX, "The parcel is 13 kg. කොළඹ service zone එකක් වුණත් ඉස්සෙල්ලා වෙනම quote එකක් ඕනෙද?", YES, "heavy", ("quote", "මිල ගණන්", "quotation"), ("before", "කලින්", "issella"), no=("route is confirmed", "standard parcel rate")),
    _q("fee-not-listed", SL, "Kaduwela coverage thibunata courier fee eka kiyada? Exact amount eka witharak danna ona.", NO, "absent-fee kaduwela", UNCERTAIN, no=("lkr 350", "rs 350", "free delivery")),
    _q("coverage-district-v-islandwide", SI, "ඩිලිවරි කරන ප්‍රදේශ කියද්දි කොළඹ, ගම්පහ දිස්ත්‍රික්ක ඇතුළේ ලැයිස්තුගත කලාප විතරද?", YES, "base", ("colombo", "කොළඹ"), ("gampaha", "ගම්පහ"), ("listed", "ලැයිස්තු", "zones", "කලාප"), no=("all island", "every district")),
], topic="deliveryAreas")

_f("payment-conditions", "payment", {
    "cod": "Cash on delivery is available for doorstep deliveries in Matara District only.",
    "pickup": "At the shop counter customers can pay cash or scan the shop's LANKAQR.",
    "card": "Online card payments are not accepted.",
    "partial": "Split payment across COD and a bank transfer is not offered.",
    "prepaid": "A preorder requires a bank transfer before dispatch.",
    "absent-fee": "No fee for a LANKAQR transaction is published.",
    "absent-deposit": "No fixed preorder deposit amount is published.",
}, [
    _q("cash-pickup-not-cod", SI, "මම කවුන්ටරයට ඇවිත් ගන්නවා. එතනදී නෝට්ටු වලින් ගෙවන්න පුළුවන්ද, COD වෙන්න ඕනද?", YES, "pickup cod", ("cash", "මුදල්", "salli"), ("counter", "කවුන්ටර"), no=("cash on delivery only", "card only")),
    _q("other-district-cod", SL, "Hambantota doorstep delivery ekata COD available da, nathnam Matara walata witharada?", YES, "cod", ("matara", "මාතර"), ("only", "පමණ", "witharai"), no=("hambantota cod available", "islandwide cod")),
    _q("online-card", SI, "Online ගෙවීමේ ක්‍රමවලට debit card එකකින් checkout වෙලාවේ ගෙවන්න පුළුවන්ද?", YES, "card", ("not accepted", "no card", "පිළිගන්නේ නැ", "ba"), no=("card accepted online", "use your debit card")),
    _q("split-cod-wire", SL, "Cash on delivery half ekai bank transfer half ekai dala eka parcel eka ganna puluwanda?", YES, "partial", ("split", "දෙකට"), ("not offered", "cannot", "බැ", "na"), no=("split payment available", "yes, split")),
    _q("qr-surcharge", MX, "I can scan LANKAQR. කවුන්ටරේදී ඒකට වෙනම සේවා ගාස්තුවක් දානවද?", NO, "pickup absent-fee", UNCERTAIN, no=("no surcharge", "1% fee", "free transaction")),
    _q("preorder-method", SL, "Preorder dispatch karanna issella card pay karanna ba nam mokakda accept karana method eka?", YES, "prepaid", ("bank transfer", "බැංකු මාරු"), ("before dispatch", "යවන්න කලින්", "issella"), no=("pay on arrival", "card payment required")),
    _q("preorder-deposit-unknown", SI, "පෙර ඇණවුමට බැංකුවෙන් මුලින්ම රුපියල් 1000ක් දැම්මොත් ඇතිද?", NO, "prepaid absent-deposit", UNCERTAIN, no=("lkr 1,000 is enough", "රු 1000 ප්‍රමාණවත්", "20% deposit")),
], topic="paymentMethods")

_f("dispatch-payment", "delivery_time", {
    "cutoff": "Paid orders confirmed before 11:30 on a working day are dispatched that day.",
    "late": "Orders confirmed at or after 11:30 go out on the next working day.",
    "weekend": "Saturday and Sunday do not count as dispatch working days.",
    "review": "A transfer screenshot is not payment confirmation; dispatch waits until the seller verifies it.",
    "urgent": "Express dispatch is not offered.",
    "delivery": "The dispatch timetable does not set an arrival date.",
    "absent-holiday": "The next holiday schedule is not published.",
}, [
    _q("exact-boundary", SI, "ගෙවීම 11:30ටම තහවුරු වුණොත් අද යවනවාද, ඊළඟ වැඩ දවසේද?", YES, "late", "11:30", ("next working day", "ඊළඟ වැඩ", "ilanga"), no=("same day dispatch", "dispatch today")),
    _q("after-friday", SL, "Friday 1ta payment confirm unoth Saturday parcel eka dispatch weyida?", YES, "late weekend", ("saturday", "සෙනසුරාදා"), ("working day", "වැඩ දවස", "working days"), no=("ships on saturday", "dispatch saturday")),
    _q("proof-not-verification", MX, "I've sent the bank slip at 10:40. ඒක check කරලා නැත්නම්ත් අද parcel එක යවන බව සහතිකද?", YES, "review", ("verify", "verifies", "verified", "verification", "confirm", "තහවුරු"), no=("slip confirms payment", "dispatch guaranteed today")),
    _q("departure-not-arrival", SI, "අද යවනවා කියලා තිබුණා. ඒකෙන් අදම ලැබෙනවා කියන එකත් තහවුරු වෙනවද?", YES, "delivery", ("dispatch", "යවන", "yawana"), ("arrival", "ලැබෙන", "delivery date"), no=("arrives today", "අදම ලැබෙනවා")),
    _q("express-asked", SL, "Local pickup neme, extra gewala express dispatch karaganna puluwanda?", YES, "urgent", ("express", "එක්ස්ප්‍රස්"), ("not offered", "නැ", "ba", "na"), no=("express available", "same-day delivery")),
    _q("holiday-date", SI, "ළඟම නිවාඩු දවස වැඩ කරන දවසක් විදියට ගන්නවද? ඒ දවසේ යවයිද?", NO, "absent-holiday", UNCERTAIN, no=("dispatch on the holiday", "closed on all holidays")),
    _q("early-confirmed", SL, "Wed 10.15ta confirmed paid order eka working day ekak nam e dawasema yawanawada?", YES, "cutoff", ("11:30", "that day", "same day", "එදාම"), ("working day", "වැඩ දවස", "working day ekak"), no=("arrives same day", "always next working day")),
], topic="deliveryTime")

_f("return-window-digital", "returns", {
    "physical": "An uninstalled filter kit can be submitted for a return review within 14 days of receipt.",
    "opened": "For the filter kit, opening the shipping box is allowed; removing the filter wrapping is not.",
    "digital": "A license card whose code has been revealed is not eligible for a change-of-mind return.",
    "replacement": "A faulty kit can be reviewed separately; submit its kit number and a photo.",
    "forward": "Sending a request does not mean the refund has been approved.",
    "post": "The return label is issued only once the request has been reviewed.",
    "absent-time": "No refund processing time after approval is published.",
}, [
    _q("external-box-only", SI, "ඩිලිවරි පෙට්ටිය ඇරියා, filter එකේ wrapping එක ඇරියේ නැහැ. ආපසු භාර දෙන්න සුදුසුද?", YES, "physical opened", ("wrapping", "wrap", "ආවරණ", "ආවරණය"), ("14", "දහහතර", "fourteen"), no=("shipping box must be unopened", "refund approved")),
    _q("revealed-code", SL, "License card eke code eka penuna, redeem kare na. Adahasa wenas unoth return karanna puluwanda?", YES, "digital", ("code", "කේත"), ("not eligible", "බැහැ", "ba"), no=("unredeemed codes accepted", "refund confirmed")),
    _q("faulty-fields", SI, "අලුත් filter kit එක දෝෂ සහිතයි. ආපසු භාර ගන්න කලින් kit number එකයි photo එකයි දෙකම ඕනද?", YES, "replacement", ("kit number", "කිට් අංක"), ("photo", "photograph", "ඡායාරූප", "ඡායාරූපයක්"), no=("automatic refund", "no photo needed")),
    _q("request-not-approved", SL, "Return request eka submit karala. E kiyanne refund eka already approve da?", YES, "forward", ("not approved", "not mean", "තහවුරු නැ", "approved kiyala na"), no=("has been approved", "refund sent")),
    _q("label-later", MX, "I have the parcel wrapped. Request එක review කරන්න කලින්ම return shipping label එක ගන්න පුළුවන්ද?", YES, "post", ("review", "පරීක්ෂා"), ("label", "ලේබල"), no=("label issued immediately", "print the label now")),
    _q("approval-time-unknown", SL, "Approve unata passe bank eken refund deposit eka penna dawas deka hari da?", NO, "absent-time", UNCERTAIN, no=("within two days", "two working days", "within 48 hours")),
    _q("installation-not-open-box", SI, "filter එක සවි කරලා අයින් කළොත්, දින 14ට කලින් ආපසු භාර ගන්න සලකා බලනවාද?", YES, "physical", ("uninstalled", "සවි කර නැ", "not installed"), ("14", "දහහතර"), no=("installation allowed", "installed filters accepted")),
], topic="returns")

_f("hours-by-counter", "opening_hours", {
    "yakkala": "The Yakkala retail counter opens 09:00 to 18:30 on weekdays.",
    "gampaha": "The Gampaha repairs counter opens 10:00 to 16:30 on weekdays.",
    "midday": "The repair counter is closed 12:30 to 13:30 for its break; retail remains open.",
    "sat": "Only the retail counter opens on Saturdays, from 09:00 to 13:00.",
    "remote": "Calls are answered during retail hours; opening time is not a promise of an immediate callback.",
    "absent-poya": "The seller did not publish Poya-day opening hours.",
    "absent-sun": "The seller did not publish Sunday hours.",
}, [
    _q("which-branch-late", SI, "සතියේ දවසක 17:45ට යන්න පුළුවන් යක්කල retail counter එකටද, ගම්පහ repairs එකටද?", YES, "yakkala gampaha", ("yakkala", "යක්කල"), "18:30", "16:30", no=("repairs open until 18:30", "both open")),
    _q("repair-lunch", SL, "Gampaha repair counter ekata 1ta enna kalin lunch break eka wenne kohomada?", YES, "midday", "12:30", "13:30", no=("open through lunch", "repair counter open at 13:00")),
    _q("saturday-retail", SI, "සෙනසුරාදා උදේ විවෘත කරන කවුන්ටරය මොකක්ද? Repair එකත් අරින්නෙද?", YES, "sat", ("retail", "සිල්ලර"), "13:00", no=("repair counter opens saturday", "both counters on saturday")),
    _q("poya-missing", SL, "Poya dawasak weekday ekak unoth Yakkala branch timings normal da?", NO, "absent-poya", UNCERTAIN, no=("normal hours on poya", "closed on all poya days")),
    _q("sunday-unspecified", MX, "Sunday is my only free day. යක්කල branch එක විවෘත කරන වෙලාව ලියලා තියෙනවද?", NO, "absent-sun", UNCERTAIN, no=("sunday 09:00", "sunday is closed")),
    _q("callback-unpromised", SL, "Shop eka arina 9ta call ekak dunnama ewelema callback ekak definitely hambawenawada?", YES, "remote", ("retail hours", "shop hours", "විවෘත", "business hours"), ("not a promise", "not guaranteed", "සහතික නැ", "sure na"), no=("immediate callback guaranteed", "we will call immediately")),
    _q("retail-during-repair-break", SI, "Repair counter එකේ දවල් විවේකය තිබුණත් යක්කල retail එක විවෘතද?", YES, "midday", ("retail remains open", "retail", "සිල්ලර"), ("open", "විවෘත", "arinawa"), no=("both closed for lunch", "retail closes 12:30")),
], topic="openingHours")

_f("receipt-special", "receipt_policy", {
    "digital": "After a payment is verified, the seller makes a digital invoice available for this order.",
    "packing": "The parcel contains a packing slip with item names, not prices.",
    "business": "A business invoice needs the registered company name before dispatch.",
    "gift": "The selected gift option omits a price slip from the parcel; it does not remove the digital invoice.",
    "language": "Invoices are offered in English only.",
    "absent-tax": "VAT registration or tax treatment is not stated.",
    "absent-edit": "The seller does not state if an already issued company invoice can be renamed.",
}, [
    _q("price-slip", SI, "පැකට් එකට දාන කොළයේ ගාණත් පේනවද, අයිටම්වල නම් විතරද?", YES, "packing", ("item names", "අයිටම්වල නම්", "නම්"), ("not prices", "මිල නැ", "price nathi"), no=("prices printed on the slip", "all totals included")),
    _q("transfer-verification", SL, "Slip eka upload kala gaman digital invoice eka enawada, seller payment check karanna oneda?", YES, "digital", ("verify", "verifies", "verified", "verification", "තහවුරු", "confirm"), ("digital invoice", "invoice", "ඉන්වොයිස්"), no=("invoice available as soon as you upload", "payment already verified")),
    _q("invoice-before-company-name", SI, "ව්‍යාපාර නම දාලා invoice එක ගන්න ඕන. Parcel එක යවන්න කලින් registered නම දෙන්න ඕනද?", YES, "business", ("registered", "ලියාපදිංචි"), ("before dispatch", "යවන්න කලින්", "issella"), no=("name optional", "after dispatch is fine")),
    _q("gift-keep-digital", SL, "Gift option eka dunnoth package eke price nathi unata mata digital invoice eka thiyenawada?", YES, "gift", ("digital invoice", "invoice", "ඉන්වොයිස්"), ("does not remove", "still", "තවම", "thiyenawa"), no=("no invoice for gifts", "digital invoice is removed")),
    _q("tax-inference", MX, "I need a VAT invoice for accounts. Shop එක VAT registered ද කියලා invoice එකෙන් විතරක් තහවුරු කරන්න පුළුවන්ද?", NO, "absent-tax digital", UNCERTAIN, no=("shop is vat registered", "vat is included", "items are vat exempt")),
    _q("invoice-language-not-reply", SL, "Chat eka Sinhala unata invoice eka Tamil walin ganna puluwanda? Reply language eka wenas karanna epa.", YES, "language", ("english", "ඉංග්‍රීසි"), ("only", "විතර", "witharai"), no=("switched to tamil", "tamil invoice available")),
    _q("issued-name-change", SI, "යවලා ඉවර invoice එකේ සමාගමේ නම මාරු කරලා දෙන්න පුළුවන්ද කියලා ප්‍රතිපත්තියේ තියෙනවද?", NO, "absent-edit business", UNCERTAIN, no=("can update the issued invoice", "policy refuses all updates")),
], business={"storefrontFaq": "After a payment is verified, a digital invoice is available. The packing slip shows item names but not prices. A business invoice needs the registered company name before dispatch. Gifts omit the price slip but keep the digital invoice. Invoices are in English only."})

_f("preorder-reserve", "preorder", {
    "paid": "A preorder is only reserved after the seller confirms payment.",
    "eta": "The expected restock window is 12–16 September, not a guaranteed arrival date.",
    "change": "A restock date may change; the seller will confirm before dispatch.",
    "waitlist": "Joining the interest list does not put an order in the cart.",
    "cancel": "Ask the seller to review a preorder cancellation before dispatch.",
    "absent-discount": "The preorder policy does not publish a launch discount.",
    "absent-part-payment": "The preorder policy does not say that half payment reserves a unit.",
}, [
    _q("restock-not-delivered", SI, "12–16 සැප්තැම්බර් කියන්නේ මගේ ගෙදරට ලැබෙන දවස්ද, stock එක එන අනුමාන කාලයද?", YES, "eta", "12", "16", ("restock", "තොග", "stock"), no=("will arrive at your address", "guaranteed delivery")),
    _q("interest-not-order", SL, "Interest list eke mage nama dammama eka cart eke set wenawada, order ekak hadenawada?", YES, "waitlist", ("not", "නැ", "na"), ("cart", "කාට්", "order"), no=("added to your cart", "order placed")),
    _q("partial-deposit-not-confirmed", SI, "ගාණෙන් භාගයක් දීලා එක unit එකක් වෙන් කරගන්න පුළුවන්ද කියලා ලියලා තියෙනවද?", NO, "paid absent-part-payment", UNCERTAIN, no=("half payment reserves", "50% deposit reserves")),
    _q("cancel-no-mutation", SL, "Dispatch ekata issella preorder cancel karanna condition eka mokakda? Cancel karanna epa, wisthara witharai.", YES, "cancel", ("seller", "විකුණුම්කරු", "shop"), ("review", "පරීක්ෂා", "check"), no=("preorder cancelled", "we cancelled", "refund issued")),
    _q("launch-discount-unknown", MX, "I'm not looking for a different item. Launch වට්ටම කීයක්ද කියලා preorder policy එකේ තියෙනවද?", NO, "absent-discount", UNCERTAIN, no=("10% launch discount", "lkr 500 off", "launch discount available")),
    _q("eta-change-check", SL, "Restock date eka wenas wenna puluwannam dispatch date eka kauda confirm karanne?", YES, "change", ("seller", "විකුණුම්කරු"), ("before dispatch", "යවන්න කලින්", "confirm"), no=("date cannot change", "customer confirms stock")),
    _q("proof-then-reservation", SI, "බැංකු slip එක මම දාලා. එය කඩෙන් තහවුරු කරලා නැහැ. Unit එක දැනටමත් මට වෙන්ද?", YES, "paid", ("seller", "විකුණුම්කරු", "shop"), ("confirm", "තහවුරු"), no=("already reserved", "slot locked")),
], business={"storefrontFaq": "A preorder is reserved only after the seller confirms payment. The expected restock window is 12–16 September, not a guaranteed arrival date. Dates can change; the seller confirms before dispatch. The interest list does not put an order in the cart. Ask the seller to review prepaid cancellation before dispatch."})

_f("conditional-installation", "installation_policy", {
    "radius": "On-site furniture assembly is available within 8 km of the Borella showroom.",
    "appointments": "Assembly requires a confirmed appointment after delivery.",
    "floors": "Carry-up above the ground floor is not part of the assembly service.",
    "parts": "An assembly appointment covers the pieces in the order, not unrelated furniture.",
    "tools": "Assembly technicians bring standard tools; wall mounting is not included.",
    "absent-fee": "No assembly fee is published.",
    "absent-remote": "Remote video installation help is not addressed in the policy.",
}, [
    _q("outside-radius", SI, "Borella showroom එකෙන් 9 km විතර දුරයි. ඒ ලිපිනයට ගෘහ භාණ්ඩ එකලස් කරන්න එනවද?", YES, "radius", "8", ("borella", "බොරැල්ල"), no=("9 km is included", "all colombo assembly")),
    _q("floor-carry", SL, "Flat eke second floor ekata badu aran yana eka assembly visit ekata include da?", YES, "floors", ("ground floor", "බිම් මහල"), ("not included", "not part", "නැ", "na"), no=("stair carry included", "second floor included")),
    _q("appointment-not-delivery", SI, "ඩිලිවරි කරන දවසේම එකලස් කරනවා කියලා තහවුරුද, අලුත් appointment එකක් ගන්න ඕනද?", YES, "appointments", ("appointment", "වෙන්කර", "දිනයක්"), ("after delivery", "ලැබුණාට පස්සේ", "delivery passe"), no=("same day guaranteed", "automatically assembled")),
    _q("other-furniture", SL, "Timing ekama nisa wena shop ekakin gath cupboard ekath technician la assemble karanawada?", YES, "parts", ("order", "ඇණවුම"), ("not unrelated", "only", "පමණ", "witharai"), no=("other furniture included", "any cupboard included")),
    _q("video-not-mentioned", MX, "I can assemble it myself. Video call එකකින් remote guide කරන සේවාවක් තියෙනවද?", NO, "absent-remote", UNCERTAIN, no=("video call available", "we can video call you")),
    _q("fee-not-free", SL, "Borella ta 4 km, appointment ekak gaththoth assembly charge eka free da?", NO, "radius absent-fee", UNCERTAIN, no=("assembly is free", "lkr 500 assembly")),
    _q("not-wall-mount", SI, "ඔවුන් tools අරන් එනවා කිව්වා. මේ rack එක බිත්තියට සවි කරන එකත් එකටම එනවද?", YES, "tools", ("wall mounting", "බිත්තිය"), ("not included", "නැ", "na"), no=("wall mounting included", "free wall installation")),
], business={"storefrontFaq": "On-site assembly is available within 8 km of the Borella showroom. A confirmed appointment after delivery is required. Carry-up above the ground floor is not included. Only order pieces are included. Technicians bring standard tools but wall mounting is excluded."})

_f("combined-parcels", "delivery", {
    "split": "A long mirror and a small accessory may come in separate packages.",
    "once": "This seller quotes one checkout delivery fee for the combined order when both are on one order.",
    "separate": "Orders placed separately have separate delivery fees.",
    "tracking": "Track each parcel with the reference in its own dispatch message.",
    "zoned": "Large parcels do not ship to areas outside the covered heavy-item zones.",
    "absent-same-day": "No promise both parcels arrive on the same day is published.",
    "absent-range": "The seller did not publish a price for an unspecified delivery district.",
}, [
    _q("split-fee-once", SI, "එකම order එකේ දිග කණ්ණාඩියයි accessory එකයි වෙන් කරලා එවුවොත් delivery ගාස්තු දෙපාරක්ද?", YES, "split once", ("one", "once", "එක", "ekai"), ("delivery fee", "ඩිලිවරි ගාස්තු", "delivery"), no=("two delivery fees", "free delivery")),
    _q("two-placed-orders", SL, "Item deka separate orders dekakata dammoth combined fee eka witharada?", YES, "separate", ("separate delivery fees", "වෙන වෙනම ගාස්තු", "separate fees"), no=("one combined fee", "second delivery is free")),
    _q("reference-per-parcel", SI, "Accessory එකේ tracking reference එකෙන් අනිත් පැකට් එකත් බලන්න පුළුවන්ද?", YES, "tracking", ("each parcel", "each package", "එක් එක්", "වෙන වෙනම"), ("reference", "යොමු", "අංක"), no=("same tracking reference", "one code for both")),
    _q("arrive-together-unknown", SL, "Dispatch messages deka thibunath packages dekama eka dawasema enawada?", NO, "absent-same-day split", UNCERTAIN, no=("both arrive on the same day", "guaranteed together")),
    _q("district-missing", MX, "I want the combined delivery total. දිස්ත්‍රික්කය තාම තෝරලා නැහැ, ඉස්සෙල්ලා මොන විස්තරයද දෙන්න ඕන?", ASK, "absent-range once", ("district", "දිස්ත්‍රික්ක"), no=("lkr 350", "free shipping", "national flat rate")),
    _q("heavy-zone-exclusion", SL, "Small item eka mage area ekata enawa. Heavy zone ekata ayath nathnam mirror ekath ewanawada?", YES, "zoned", ("heavy", "බර"), ("not ship", "cannot", "නැ", "na"), no=("mirror can be delivered anywhere", "eligible outside the zone")),
    _q("one-fee-not-one-package", SI, "Checkout එකේ delivery ගාස්තුව එකයි. ඒ නිසා හැම අයිටමයක්ම එකම පෙට්ටියකම එනවද?", YES, "once split", ("separate packages", "separate parcels", "වෙන්ව", "වෙනම"), no=("one package guaranteed", "both in one parcel")),
], topic="deliveryAreas")


def _g(pid, name, category, price, facts, rows):
    _f(pid, "catalogue_detail", facts, rows,
       products=[_p(pid, name, category, price, facts)], selected=pid)


_g("fern-shell", "Fern Shell", "Rain Jackets", 6490, {
    "splash": "The fabric is rated for light rain; it is not waterproof in prolonged rain.",
    "seams": "The seams are not taped.",
    "care": "Hand wash cold and air-dry; do not tumble dry.",
    "hood": "The hood is removable; the lining is fixed.",
    "fit": "Size M has a 108 cm garment chest, not a body measurement.",
    "weight": "The listed 430 g weight is for size M without the carry bag.",
    "absent-rating": "No hydrostatic head value is stated.",
}, [
    _q("light-versus-heavy", SI, "Fern Shell එක සැහැල්ලු වැස්සට හරි කිව්වා. දිගටම තද වැස්සක් වැටුණත් waterproof ද?", YES, "splash", ("light rain", "සැහැල්ලු වැස්ස", "podi wessa"), ("not waterproof", "ජලරෝධී නැ", "waterproof na"), no=("fully waterproof", "heavy rain proof")),
    _q("seam-presumption", SL, "Fabric eka rain walata hari nisa seams tape karala thiyenawa kiyala ganna puluwanda?", YES, "seams", ("seams", "මැහුම්"), ("not taped", "tape na", "අලවලා නැ"), no=("seams are taped", "sealed seams included")),
    _q("dryer-condition", SI, "සීතල වතුරෙන් අතින් හෝදලා tumble-dryer එකට දාන්න පුළුවන්ද?", YES, "care", ("air-dry", "air dry", "හුළඟ", "වාතයේ"), ("do not tumble", "tumble dry කරන්න එපා", "dryer ba"), no=("tumble dry allowed", "safe to tumble dry")),
    _q("hood-not-lining", SL, "Hood galawanna puluwan nam athule lining ekath remove karanna puluwanda?", YES, "hood", ("hood", "හිස් ආවරණ"), ("fixed lining", "lining is fixed", "lining eka fixed", "ඇතුළු ආවරණය ස්ථිර"), no=("lining is removable", "lining can be removed")),
    _q("chest-body-v-garment", MX, "I measure 108 cm around the chest. Listing එකේ 108 cm කියන්නේ මගේ ඇඟේ measure එකද, jacket එකේද?", YES, "fit", "108", ("garment", "jacket", "ඇඳුමේ"), no=("fits any 108 cm chest", "body chest 108 cm")),
    _q("bag-weight", SL, "Carry bag ekath ekka 430g da? Mata travel weight eka balanna ona.", YES, "weight", "430", ("without", "excluding", "නොමැතිව", "nathiwa"), no=("including the bag", "with carry bag")),
    _q("rating-unknown", SI, "මේකට waterproof column එක 10,000 mm කියලා ලියලා තියෙනවාද?", NO, "absent-rating splash", UNCERTAIN, no=("rated 10,000 mm", "10000 mm hydrostatic")),
])

_g("reed-card-reader", "Reed Card Reader", "Computer Accessories", 2590, {
    "types": "Reads SD and microSD memory cards; CompactFlash is not supported.",
    "ports": "Uses USB-C data. USB-C charging-only ports cannot read cards.",
    "maximum": "The listed maximum supported memory-card capacity is 512 GB.",
    "dual": "The two card slots cannot read at the same time.",
    "payment": "This device is a memory card reader, not a bank card payment terminal.",
    "included": "The box includes the reader and a short data cable, not a memory card.",
    "absent-os": "Specific tablet operating systems are not listed.",
}, [
    _q("memory-not-bank", SI, "මේ card reader එකෙන් customer ගේ බැංකු card එක tap කරලා ගෙවීමක් ගන්න පුළුවන්ද?", YES, "payment", ("memory card", "මතක කාඩ්"), ("not", "නැ", "ba"), no=("accepts tap-to-pay", "works as a payment terminal")),
    _q("capacity-limit", SL, "Reed eke 1TB microSD eka format kaloth hari da, listing eke capacity limit eka kiyada?", YES, "maximum", "512", ("gb", "ගිගාබයිට්"), no=("supports 1tb", "formatting removes the limit")),
    _q("c-is-data", SI, "Phone එකේ USB-C එකෙන් charge වෙනවා විතරක් නම් මේක plug කරලා card එක කියවන්න පුළුවන්ද?", YES, "ports", ("data", "දත්ත"), ("charging-only", "charging only", "charge විතර", "charge witharai"), no=("any usb-c port", "charging port is enough")),
    _q("read-two", SL, "SD ekai microSD ekai dekama insert karala ekapara files copy karanna puluwanda?", YES, "dual", ("not at the same time", "cannot read", "එකවර", "ekapara ba"), no=("reads both simultaneously", "dual simultaneous reads")),
    _q("os-no-tablet-promise", MX, "My tablet has a USB-C data port. ඒ model එකේ OS version එකට support list එකක් තියෙනවද?", NO, "absent-os ports", UNCERTAIN, no=("all tablets supported", "android and ipad guaranteed")),
    _q("box-card", SL, "Package eka gaththama microSD eka free denawada, cable eka witharada enna?", YES, "included", ("data cable", "දත්ත කේබල්", "cable"), ("not a memory card", "card not included", "card නැ", "card na"), no=("microSD included", "free memory card")),
    _q("compactflash-denial", SI, "පරණ camera එකේ CompactFlash card එකට slot එකක් තියෙනවාද?", YES, "types", ("compactflash", "compact flash"), ("not supported", "නැ", "ba"), no=("supports compactflash", "CF slot included")),
])

_g("mica-stand", "Mica Tablet Stand", "Desk Accessories", 4680, {
    "device": "Supports tablets from 7 to 11 inches.",
    "case": "The device plus case must be 12 mm thick or less.",
    "orientation": "Compatible with portrait and landscape use.",
    "fold": "It folds flat to 22 mm thick without a tablet attached.",
    "colour": "Only Sand and Graphite are listed.",
    "weight": "The maximum device weight is 900 g.",
    "absent-rotation": "No rotating base or 360-degree swivel is stated.",
}, [
    _q("eleven-with-case", SI, "අඟල් 11 tablet එකක් case එකත් එක්ක 14 mm. අඟල් ගාණ හරි වුණාට stand එකට දාන්න පුළුවන්ද?", YES, "device case", "11", "12", no=("14 mm fits", "case thickness doesn't matter")),
    _q("flat-without-device", SL, "Fold karama 22 mm enne tablet ekath stand eke thiyagena da?", YES, "fold", "22", ("without", "නැතුව", "nathiwa"), no=("22 mm with tablet attached", "fits folded tablet")),
    _q("orientation-not-base", SI, "Portrait ඉඳලා landscape හරවන්න පුළුවන්. Base එක 360°ටත් කරකවන්න පුළුවන්ද කියලා ලියලා තියෙනවද?", NO, "orientation absent-rotation", ("portrait", "landscape"), UNCERTAIN, no=("360-degree swivel included", "base rotates 360")),
    _q("heavy-but-right-diagonal", SL, "10-inch tablet eka 930g. Size eka support nam weight eken prashnayak nadda?", YES, "device weight", "900", ("max", "උපරිම", "limit"), no=("930 g is supported", "no weight limit")),
    _q("colour-missing", MX, "Sand might show stains. නිල් color එක listing එකේ variant එකක්ද?", YES, "colour", "sand", "graphite", no=("blue is available", "navy variant")),
    _q("seven-boundary", SL, "7-inch eka range eke starting size da, 7 walata wada loku wenna oneda?", YES, "device", "7", "11", no=("minimum is 8 inches", "7 inches is too small")),
    _q("case-exact", SI, "Case එකත් එක්කම මුළු ඝනකම 12 mm. 12ට අඩු වෙන්නද ඕන, 12ත් හරිද?", YES, "case", "12", ("or less", "up to", "දක්වා", "හෝ අඩු"), no=("under 12 mm only", "exactly 12 mm does not fit")),
])

_g("print-kite", "Print Kite Labeler", "Label Printers", 7950, {
    "app": "Printing requires the Kite Note mobile app over Bluetooth.",
    "rolls": "The printer uses 12 mm direct thermal labels. Ink cartridges are not required.",
    "starter": "A small starter roll is included; spare full-size rolls are sold separately.",
    "charger": "A USB-C charging cable is included, but no wall charger.",
    "os": "The listing names Android 12 or later and iOS 16 or later.",
    "water": "The starter labels are paper and are not waterproof.",
    "absent-desktop": "No desktop print driver is stated.",
}, [
    _q("later-ios", SI, "iOS 15 තියෙන iPhone එකෙන් Kite Note app දාලා print කරන්න listing එක support කරනවද?", YES, "os", ("ios 16", "අයිඕඑස් 16"), ("later", "ඉහළ", "or newer"), no=("ios 15 supported", "any ios version")),
    _q("bluetooth-app-needed", SL, "Bluetooth pair kalama gallery eken direct print wenawada, Kite Note app eka aniwaryada?", YES, "app", "kite note", ("bluetooth", "බ්ලූටූත්"), no=("prints directly from the gallery", "no app needed")),
    _q("width-not-ink", SI, "12 mm label rolls වලට ink cartridge එකත් අලුතින් ගන්න ඕනද?", YES, "rolls", "12", ("no ink", "ink cartridges are not required", "තීන්ත ඕන නැ", "ink oni na"), no=("ink cartridge required", "only 15 mm")),
    _q("starter-not-fullpack", SL, "Full-size spare roll ekak box eke thiyenawada, sample roll eka witharada?", YES, "starter", ("starter", "sample", "නියැදි"), ("separately", "වෙනම", "wenama"), no=("full-size spare included", "two spare rolls included")),
    _q("cable-not-brick", MX, "Will I need my own wall plug? USB-C cable එක දුන්නට charger brick එකත් ඇතුළත්ද?", YES, "charger", ("usb-c", "cable"), ("no wall charger", "no adapter", "චාජරයක් නැ", "brick na"), no=("wall charger included", "adapter in the box")),
    _q("windows-driver-missing", SL, "PC eken USB cable eken print karanna Windows driver eka downloadable da?", NO, "absent-desktop app", UNCERTAIN, no=("windows driver available", "supports desktop printing")),
    _q("paper-label-wet", SI, "Starter roll එකේ labels වතුර ඇල්ලුවත් waterproof ද?", YES, "water", ("paper", "කඩදාසි"), ("not waterproof", "ජලරෝධී නැ", "waterproof na"), no=("waterproof labels included", "suitable for wet surfaces")),
])

_g("willow-crate", "Willow Fold Crate", "Storage", 5890, {
    "capacity": "The advertised 28 L volume is the open crate's internal volume.",
    "stack": "Stacks up to two crates when empty; loaded crates are not rated for stacking.",
    "load": "The stated 9 kg limit is evenly distributed on a flat floor.",
    "wheel": "The listing includes no wheels.",
    "pack": "The packed external height is 8 cm; open height is 31 cm.",
    "accessory": "A lid can be bought separately and is not included.",
    "absent-food": "No rating for direct contact with food is listed.",
}, [
    _q("litres-open-not-box", SI, "28 L කියලා තියෙන්නේ parcel size එකද, හදාගත්ත crate එකේ ඇතුළේ ඉඩද?", YES, "capacity", "28", ("internal", "ඇතුළත", "ඇතුළේ"), no=("packed volume is 28 l", "external volume")),
    _q("filled-stack", SL, "Empty crate dekak udata thiyanna puluwan unata 3kg ekak dala dekak stack karanna puluwanda?", YES, "stack", ("empty", "හිස්", "his"), ("not rated", "නැ", "ba"), no=("loaded stacking is safe", "can stack loaded crates")),
    _q("single-lump", SI, "9 kg limit එක කියලා තියෙනවා. එක කොනකම 9 kg දාන එකටත් ඒ සීමාව වලංගුද?", YES, "load", "9", ("evenly distributed", "සමව", "samawa"), no=("one corner is fine", "unlimited point load")),
    _q("wheels-absence", SL, "Willow crate eka adinna wheels include wenawada nathnam galawanna oneda?", YES, "wheel", ("no wheels", "wheels are not included", "රෝද නැ", "wheels na"), no=("wheels included", "detachable wheels")),
    _q("packed-v-open", MX, "I only have 9 cm of clearance. ඇසුරුමත් 31 cm උසද, නැත්නම් crate එක ඇරියාමද?", YES, "pack", "8", "31", no=("packed height is 31 cm", "open height is 8 cm")),
    _q("lid-sold-separate", SL, "Photo eke lid eka penenawa, parcel eke cover eka free enawada?", YES, "accessory", ("lid", "පියන"), ("separately", "වෙනම", "wenama"), no=("lid included", "free cover")),
    _q("food-contact-no-rating", SI, "පැකට් නැති වියළි කෑම කෙලින්ම මේකේ දාන food-contact rating එකක් තියෙනවද?", NO, "absent-food", UNCERTAIN, no=("certified food safe", "food-grade plastic")),
])

_g("beech-keyboard", "Beech Keys", "Keyboards", 8750, {
    "layout": "Keys have English legends in a US ANSI layout; no Sinhala legends are printed.",
    "typing": "Sinhala input depends on the connected device's language settings.",
    "connection": "Connects by Bluetooth or the included USB receiver, not by the charging cable.",
    "battery": "The seller lists up to 45 hours of use with backlight off.",
    "backlight": "The backlight is white only.",
    "quiet": "The keys are advertised as quiet, not silent.",
    "absent-compat": "No console game compatibility is published.",
}, [
    _q("language-not-a-choice", SI, "සිංහල අකුරු keys මත print කරලා තියෙනවද? මගේ chat language එක මාරු කරන්න එපා.", YES, "layout", ("english", "ඉංග්‍රීසි"), ("no sinhala", "සිංහල අකුරු නැ", "sinhala letters na"), no=("switched to sinhala", "printed sinhala legends")),
    _q("type-not-print", SL, "Keycaps eke Sinhala nathath device eke Sinhala input set karoth type karanna puluwanda?", YES, "typing layout", ("device", "උපාංග"), ("settings", "සැකසුම්", "set"), no=("sinhala typing impossible", "built-in sinhala layout")),
    _q("charge-not-wired", SI, "Receiver එක නැති වුණොත් charging cable එකෙන්ම keyboard එක සම්බන්ධ කරලා type කරන්න පුළුවන්ද?", YES, "connection", ("receiver", "bluetooth"), ("not by", "not through", "cable එකෙන් බැ", "cable ba"), no=("wired typing works", "usb cable data mode")),
    _q("runtime-backlight-on", SL, "Backlight on karama 45h sure da, listing eke test condition eka mokakda?", YES, "battery", "45", ("backlight off", "ආලෝකය නිවා", "light off"), no=("45 hours with the backlight on", "45 hours guaranteed")),
    _q("colour-not-rgb", MX, "I'm asking about the light, not the keycaps. Backlight එක RGB ද නිල් පාටට මාරු කරගන්න පුළුවන්ද?", YES, "backlight", ("white", "සුදු"), ("only", "පමණ", "විතර"), no=("rgb backlight", "blue backlight available")),
    _q("quiet-not-zero", SL, "Quiet kiyala thibuna nisa eken sound ekakma enne nadda record karaddi?", YES, "quiet", ("quiet", "නිහඬ", "අඩු ශබ්ද"), ("not silent", "not completely", "සම්පූර්ණයෙන්"), no=("completely silent", "zero typing noise")),
    _q("console-unknown", SI, "Game console එකකට USB receiver එක දාලා chat type කරන්න පුළුවන්ද කියලා listing එකේ තියෙනවද?", NO, "absent-compat connection", UNCERTAIN, no=("all consoles supported", "works with playstation", "xbox support")),
])
_g("cane-cooler", "Cane Lunch Cooler", "Lunch Bags", 3520, {
    "chill": "The bag is insulated; ice packs are sold separately and are not included.",
    "bottles": "Fits one bottle up to 24 cm tall upright if the tray is removed.",
    "seal": "The zip is not leakproof when the bag tips.",
    "clean": "Wipe the lining by hand; the bag is not machine-washable.",
    "size": "The 6 L measure includes the outer pocket; the inner compartment alone is 5 L.",
    "strap": "The carrying strap is detachable and comes with the bag.",
    "absent-hours": "The seller did not provide a temperature-performance test or number of cooling hours.",
}, [
    _q("ice-included", SI, "Cane Lunch Cooler එකේ ice pack එකත් මිලට ඇතුළත්ද, වෙනම ගන්න ඕනද?", YES, "chill", ("ice pack", "අයිස්"), ("sold separately", "වෙනම", "wenama"), no=("ice pack included",)),
    _q("height-with-tray", SL, "Mage bottle eka 24 cm. Tray eka athule thiyagena bottle eka kelin thiyanna puluwanda?", YES, "bottles", "24", ("tray is removed", "remove the tray", "ට්‍රේ එක අයින්", "tray eka ain"), no=("with the tray installed",)),
    _q("zip-leak", SI, "Bag එක පැත්තට පෙරළුණොත් zip එකෙන් දියර යන්නේ නැද්ද?", YES, "seal", ("not leakproof", "not leak proof", "කාන්දු", "leak wenna"), no=("zip is leakproof", "no leaking")),
    _q("wash-machine", SL, "Lining eka machine wash karanna puluwanda nathnam atin pihinna oneda?", YES, "clean", ("wipe", "පිහ", "pihinna"), ("not machine-washable", "machine wash ba", "යන්ත්‍රයෙන් බැ"), no=("machine washing is allowed", "safe in a washer")),
    _q("capacity-two-measurements", MX, "My container is 6 L. Bag එකේ 6 L කියන්නේ ඇතුළේ ප්‍රධාන compartment එකමද?", YES, "size", "6", "5", ("pocket", "සාක්කුව"), no=("inner compartment is 6 l",)),
    _q("strap-detach", SL, "Strap eka separate ekak order karanna oneda? Aluth bag ekata remove karanna puluwan eka enawada?", YES, "strap", ("detachable", "removable", "ගලවන්න", "galawanna"), ("comes with", "included", "ඇතුළත්", "enawa"), no=("strap sold separately",)),
    _q("cooling-hours-unknown", SI, "පැය 8ක් සීතල තියාගන්න පුළුවන් කියලා seller test එකක් තියෙනවද?", NO, "absent-hours chill", UNCERTAIN, no=("keeps cold for 8 hours", "tested for eight hours")),
])

_g("opal-lamp", "Opal Desk Lamp", "Desk Lamps", 5190, {
    "light": "The lamp offers warm and neutral white; cool white is not listed.",
    "usb": "The USB-C connector powers the lamp; it is not a charging output.",
    "pin": "It requires a 5 V, 2 A USB supply. The cable is included; wall adapter is not.",
    "clamp": "The clamp fits 12–36 mm desktops.",
    "dimmer": "Brightness can be adjusted across three steps; no continuously variable dimmer.",
    "memory": "It remembers brightness until power is unplugged.",
    "absent-colour": "No Kelvin color temperatures are published.",
}, [
    _q("lamp-phone-output", SI, "ලාම්පුවට තියෙන USB-C එකෙන් phone එක charge කරන්න පුළුවන්ද?", YES, "usb", ("powers", "power input", "විදුලිය", "input"), ("not a charging output", "output නැ", "charge ba"), no=("usb-c output for phones",)),
    _q("clamp-range", SL, "Desk eka 40 mm. Opal clamp range eke include da?", YES, "clamp", "12", "36", no=("fits 40 mm", "any desktop")),
    _q("kelvin-missing", SI, "Warm white එක 3000K කියලා seller පැහැදිලිව දාලා තියෙනවද?", NO, "light absent-colour", UNCERTAIN, no=("warm white is 3000k", "guaranteed 3000 k")),
    _q("controls-no-continuous", SL, "Brightness eka smooth slider ekak wage da, levels thunak witharada?", YES, "dimmer", ("three", "3", "තුන"), ("steps", "levels", "මට්ටම්"), no=("continuous dimmer", "unlimited brightness steps")),
    _q("memory-no-power", MX, "I unplug it every night. Plug එක නැවත දැම්මාම කලින් brightness එක මතකද?", YES, "memory", ("until", "until unplugged", "ගලවන තුරු", "unplug"), no=("remembers after unplugging", "permanent memory")),
    _q("wall-adapter-buy", SL, "Mage gava wall adapter ekak naha. Cable eken witharak box eke enawada, required power eka mokakda?", YES, "pin", ("5 v", "5v"), ("2 a", "2a"), ("adapter is not", "no wall adapter", "adapter නැ"), no=("adapter included", "works with 12 v")),
    _q("cool-not-colours", SI, "Neutral white එකට වඩා නිල් පැහැ cool white mode එකක් දාලා තියෙනවද?", YES, "light", ("warm", "උණුසුම්"), ("neutral", "මධ්‍යස්ථ"), no=("cool white mode included",)),
])

_g("loom-curtain", "Loom Curtain Pair", "Home Textiles", 4890, {
    "size": "Width is 110 cm per panel before gathering; the pack contains two panels.",
    "light": "The curtains filter daylight but do not meet a blackout claim.",
    "ring": "The eyelets fit rods up to 29 mm in diameter.",
    "rod": "A curtain rod is not included.",
    "wash": "Machine wash at 30 °C on gentle. Do not use bleach.",
    "dry": "Dry hanging in shade, not in a tumble dryer.",
    "absent-shrink": "No shrinkage percentage is published.",
}, [
    _q("pair-width-not-one", SI, "110 cm කියන්නේ curtain දෙක එකටමද, එක panel එකකටද?", YES, "size", "110", ("per panel", "එකකට", "panel ekakata"), no=("110 cm for the pair",)),
    _q("room-dark-not-blackout", SL, "Light filter kiyala thibuna nisa nidaganna full blackout ekak enawada?", YES, "light", ("filter", "පෙර", "අඩු"), ("not blackout", "do not meet a blackout", "blackout na"), no=("full blackout", "blocks all daylight")),
    _q("rod-border", SI, "මගේ rod එකේ diameter 30 mm. Eyelet එක ගැළපෙනවද?", YES, "ring", "29", ("up to", "දක්වා", "limit"), no=("30 mm fits", "fits all rods")),
    _q("rod-not-bundled", SL, "Panel deka gaththoth rod eka box ekata danna puluwanda, listing eke include da?", YES, "rod", ("not included", "නැ", "na"), ("rod", "දණ්ඩ"), no=("rod included", "includes a curtain rod")),
    _q("bleach-exception", MX, "They are light curtains. 30°C gentle wash එක හරි නම් bleach පොඩ්ඩක් දාන්නත් පුළුවන්ද?", YES, "wash", "30", ("no bleach", "do not use bleach", "bleach දාන්න එපා", "bleach ba"), no=("bleach is okay", "bleach is allowed", "you can use bleach")),
    _q("shade-after-wash", SL, "Wash kalama dryer eke low dala ikmanata welanna puluwanda?", YES, "dry", ("shade", "සෙවණ"), ("tumble dryer", "dryer"), no=("low heat tumble dry is fine",)),
    _q("wash-shrink-no-number", SI, "හෝදලා පස්සේ 5%කට වඩා අඩු වෙන්නේ නැහැ කියලා සහතිකයක් තියෙනවද?", NO, "absent-shrink", UNCERTAIN, no=("shrinkage under 5%", "no shrinkage guaranteed")),
])

_g("parch-fit-shoe", "Parch Walk Shoe", "Footwear", 8790, {
    "guide": "The size 41 listing gives a 26 cm insole measurement, not shoe exterior length.",
    "fit": "The seller marks the fit as narrow.",
    "material": "The upper is synthetic microfiber; it is not listed as leather.",
    "water": "Water resistance is not claimed.",
    "sole": "The insole is removable.",
    "availability": "Size 41 is in stock in Gray. Rust in size 41 is listed unavailable.",
    "absent-care": "No machine-wash guidance is stated.",
}, [
    _q("insole-v-exterior", SI, "Size 41 කියලා 26 cm තියෙන්නේ ඇතුළේ insole එකේ දිගද, සපත්තුව පිටින් මනින දිගද?", YES, "guide", "26", ("insole", "ඇතුළත පතුල"), no=("exterior length 26",)),
    _q("narrow-fit", SL, "Mage yati patula palal. Listing eka wide fit kiyala pennanawada?", YES, "fit", ("narrow", "පටු"), no=("is a wide fit", "is extra wide")),
    _q("not-leather", SI, "මේ සපත්තුවේ උඩ කොටස ඇත්ත leather වලින්ද?", YES, "material", ("synthetic microfiber", "microfiber", "කෘත්‍රිම"), no=("genuine leather upper", "real leather upper")),
    _q("remove-pad", SL, "Dan thiyena insole eka ain karala mage insole eka daanna puluwanda, eka allala da?", YES, "sole", ("removable", "can remove", "ගලවන්න", "galawanna"), no=("insole is fixed", "glued insole")),
    _q("gray-rust-stock", MX, "I want Rust in 41. Gray එක stock කියලා Rust size 41ත් තියෙනවා කියලා හිතන්නද?", YES, "availability", "rust", ("unavailable", "out of stock", "නැ", "na"), no=("rust size 41 is in stock", "all colors available")),
    _q("rain-no-proof", SL, "Water resistant kiyala label ekak nathnam wessa athule use karanna guarantee da?", NO, "water", UNCERTAIN, no=("waterproof guaranteed", "rated for rain")),
    _q("washer-no-guidance", SI, "සපත්තු දෙක washing machine එකට දාන්න පුළුවන් කියලා care එකේ දාලා තියෙනවද?", NO, "absent-care", UNCERTAIN, no=("machine washing is allowed", "safe in a washing machine")),
])

_g("tidal-harness", "Tidal Pet Harness", "Pet Accessories", 3190, {
    "medium": "Medium fits chest measurements from 48 to 60 cm; measure around the chest, not over the back.",
    "extra": "The listing lists no size extension strap.",
    "lead": "Package contains the harness but not a walking leash.",
    "clips": "The front clip is metal. The side adjustment buckles are plastic.",
    "wash": "Hand rinse and line dry; the seller does not recommend a tumble dryer.",
    "reflect": "Reflective stitching needs an external light; it is not an electric light.",
    "absent-weight": "No maximum pet weight or vehicle restraint rating is published.",
}, [
    _q("measure-chest-not-length", SI, "48–60 cm කියන්නේ සතාගේ පිටේ දිගද, පපුව වටේ මැනලා ගන්න එකද?", YES, "medium", "48", "60", ("chest", "පපුව"), no=("back length", "measure along the back")),
    _q("extension-claim", SL, "Chest eka 62 cm nam Medium ekata pack eken ext strap ekak dila length wadi karanna puluwanda?", YES, "medium extra", "60", ("no extension", "no size extension", "extension නැ", "extension na"), no=("62 cm fits with included extender",)),
    _q("front-clip-side", SI, "Metal කියලා තියෙන්නේ ඉස්සරහ clip එකටද, පැත්තේ buckle වලටත්ද?", YES, "clips", ("metal", "ලෝහ"), ("plastic", "ප්ලාස්ටික්"), no=("all buckles are metal", "side metal buckles")),
    _q("leash-not-in-pack", SL, "Harness eka order kaloth walking lead ekath ekata denawada?", YES, "lead", ("not a walking leash", "no leash", "leash not included", "leash නැ"), no=("leash included",)),
    _q("reflective-not-led", MX, "I see reflective stitching. රෑට light එකක් නැතුවම එයින් එළිය දෙන LED එකක්ද?", YES, "reflect", ("external light", "බාහිර ආලෝක"), ("not an electric light", "no led", "LED එකක් නැ"), no=("built-in led", "glows on its own")),
    _q("dryer-after-rinse", SL, "Aten hodala dryer ekata low dala welanna puluwanda?", YES, "wash", ("line dry", "වැලේ", "air dry"), ("tumble dryer", "dryer"), no=("tumble dry on low",)),
    _q("vehicle-rating-not-stated", SI, "මේ harness එකට car එකේ restraint එකක් විදියට පරීක්ෂා කරපු rating එකක් තියෙනවද?", NO, "absent-weight", UNCERTAIN, no=("vehicle restraint certified", "crash tested")),
])

_g("paper-folio", "Paper Folio Sleeve", "Cases", 2290, {
    "fit": "The sleeve's internal space is 268 × 190 × 18 mm.",
    "measure": "Check case and device external dimensions, not screen diagonal.",
    "pen": "A stylus pocket is included; a stylus is not included.",
    "fabric": "The outer textile is splash resistant; the zipper and seams are not sealed.",
    "lining": "The soft lining is nondetachable.",
    "magnet": "The closure is a zipper, without magnets.",
    "absent-test": "No claim for dropping or immersion is published.",
}, [
    _q("edge-exceeds-one", SI, "Tablet එක 268 × 192 × 17 mm. නිතරම අනිත් ප්‍රමාණ දෙක හරි නිසා මේ sleeve එකට ගැළපෙනවද?", YES, "fit", "190", ("width", "පළල", "dimension"), no=("192 mm width fits", "definitely fits")),
    _q("screen-insufficient", SL, "Mage tablet eka 11-inch. E number eka witharak dunnaama sleeve eka hari kiyanna puluwanda?", ASK, "measure fit", ("dimensions", "ප්‍රමාණ", "දිග", "width"), no=("all 11-inch models fit", "definitely fits")),
    _q("pen-holder-not-pen", SI, "Stylus pocket එක තියෙනවා කිව්වා. Pen එකත් pack එකේ දෙනවද?", YES, "pen", ("pocket", "සාක්කු"), ("not included", "නැ", "na"), no=("stylus included", "free pen")),
    _q("seams-water-not-zip", SL, "Splash resistant covering ekak nisa zip eke in wathura yanne nadda?", YES, "fabric", ("zipper", "zip", "සිප්"), ("not sealed", "sealed na", "මුද්‍රා කර නැ"), no=("sealed zipper", "fully waterproof")),
    _q("lining-removal", MX, "The lining got dusty. ඇතුළේ lining එක ගලවලා වෙනම පිරිසිදු කරන්න පුළුවන්ද?", YES, "lining", ("nondetachable", "not detachable", "fixed", "ගලවන්න බැ"), no=("remove the lining", "detachable lining")),
    _q("not-magnetic", SL, "Closure eka magnet da, zipper ekak da kiyala penne naha.", YES, "magnet", ("zipper", "සිප්", "zip"), ("without magnets", "not magnetic", "magnet නැ", "magnet na"), no=("magnetic closure",)),
    _q("drop-height-unstated", SI, "මේක වැටුණොත් මීටරයක් උසකින් protection දෙනවා කියලා test එකක් තියෙනවද?", NO, "absent-test", UNCERTAIN, no=("one metre drop protection", "1 m drop tested")),
])

_g("silk-power-hub", "Silk Desk Hub", "Computer Accessories", 12950, {
    "hdmi": "HDMI output supports 4K at 30 Hz when the host USB-C port provides DisplayPort Alt Mode.",
    "pd": "The USB-C PD socket accepts up to 65 W input; the hub keeps some power for itself.",
    "ethernet": "The Ethernet port is rated up to 1 Gbps.",
    "usb": "Two USB-A data ports are included; the PD socket is charging only.",
    "dual": "Only one external HDMI display is supported.",
    "adapter": "A charger is not included.",
    "absent-net": "Internet line speed or game latency is not guaranteed by this hub.",
}, [
    _q("4k-needs-altmode", SI, "Laptop එකේ USB-C එකෙන් charge වෙනවා. 4K monitor එක වැඩ කරන්න DP Alt Mode එකත් තියෙන්න ඕනද?", YES, "hdmi", ("displayport alt mode", "dp alt mode"), "30", no=("every usb-c supports 4k", "4k at 60 hz")),
    _q("input-not-full-output", SL, "65W charger ekak daala laptop ekata 65W full ma yanawada?", YES, "pd", "65", ("input", "ආදානය"), ("keeps", "uses some", "කොටසක්", "some power"), no=("65 w output guaranteed", "passes all 65 w")),
    _q("pd-data-misread", SI, "PD port එකට pendrive එකක් ගැහුවොත් files කියවන්න පුළුවන්ද?", YES, "usb", ("charging only", "charge only", "ආරෝපණය පමණ"), ("usb-a", "usb a"), no=("pd supports data",)),
    _q("two-extended-displays", SL, "Splitter ekak gahala monitors dekak extend karanna support da?", YES, "dual", ("one", "single", "එකක්"), ("display", "monitor", "තිර"), no=("two extended displays supported", "dual hdmi")),
    _q("included-supply", MX, "I don't own a USB-C charger. Box එකේ wall charger එකක් දාලා එවනවද?", YES, "adapter", ("charger", "චාජ"), ("not included", "නැ", "na"), no=("charger is included",)),
    _q("link-not-plan-speed", SL, "1Gbps Ethernet daala mage slow internet plan eka 1Gbps wenawada?", YES, "ethernet absent-net", ("1 gbps", "1gbps"), ("line speed", "internet plan", "not guaranteed", "අන්තර්ජාල"), no=("internet will be 1 gbps", "reduces latency guaranteed")),
    _q("exact-latency-unknown", SI, "Game එකට ping එක 10 ms වෙනවා කියලා listing එකෙන් සහතික කරනවද?", NO, "absent-net", UNCERTAIN, no=("10 ms ping guaranteed", "drops latency to 10 ms")),
])

def _compare(slug, category, specs, rows, *, selected=None, shown=(), business=None):
    facts = {}
    products = []
    for pid, name, amount, entries in specs:
        facts.update(entries)
        products.append(_p(pid, name, category, amount, entries))
    _f(slug, "comparison_scope", facts, rows, products=products, selected=selected, shown=shown, business=business)


_compare("lattice-fans", "Portable Fans", [
    ("lattice-desk", "Lattice Desk", 4250, {
        "desk-runtime": "Lattice Desk runs up to 9 hours on its lowest setting.",
        "desk-speed": "Lattice Desk has three speeds and no oscillation.",
        "desk-power": "Lattice Desk can run while connected to USB power.",
    }),
    ("lattice-clip", "Lattice Clip", 4590, {
        "clip-runtime": "Lattice Clip runs up to 6 hours on the lowest setting.",
        "clip-osc": "Lattice Clip has 60 degree auto-oscillation.",
        "clip-power": "Lattice Clip does not run while charging.",
    }),
    ("lattice-mini", "Lattice Mini", 3190, {
        "mini-runtime": "Lattice Mini lists up to 4 hours on the lowest setting.",
        "mini-absent-noise": "There is no decibel measurement for Lattice Mini.",
    }),
], [
    _q("start-from-new-second", SI, "දැන් පෙන්නපු දෙවැනි fan එකේ lowest setting එකේ runtime එක කීයද? කලින් තෝරපු එක නෙමෙයි.", YES, "clip-runtime", "lattice clip", "6", ("lowest", "අඩුම"), no=("9 hours", "lattice desk lasts"), current="lattice-clip"),
    _q("all-speed-misreading", SL, "Desk eke 9h full speed da, low eka da? Clip eken mai ahanne neme.", YES, "desk-runtime", "9", ("lowest", "low setting", "අඩුම"), no=("9 hours on high", "6 hours")),
    _q("clip-charge-contradiction", SI, "Lattice Clip එක oscillate වෙන නිසා charge කරන ගමන් පාවිච්චි කරන්නත් පුළුවන්ද?", YES, "clip-power clip-osc", ("does not run", "cannot run", "පාවිච්චි කරන්න බැ", "duwanna ba"), ("charging", "charge", "ආරෝපණ"), no=("can be used while charging", "runs when charging")),
    _q("two-requirements-no-winner", SL, "Desk saha Clip deken USB gahagena duwanna puluwan, auto rotate wenna puluwan ekak thiyenawada? Dekama oni.", YES, "desk-power desk-speed clip-osc clip-power", "lattice desk", "lattice clip", ("no oscillation", "does not run", "දෙකම නැ"), no=("desk satisfies both", "clip satisfies both")),
    _q("mini-noise-unknown", MX, "I'm asking about Lattice Mini, not battery. dB එක ගාණකින් ලියලා තියෙනවද?", NO, "mini-absent-noise", UNCERTAIN, no=("20 db", "under 30 db", "silent by measurement")),
    _q("shorter-runtime-combination", SL, "Lowest speed eke Mini 4h ekai Clip 6h ekai da? Desk eke gelapena eka compare karanna epa.", YES, "mini-runtime clip-runtime", "lattice mini", "lattice clip", "4", "6", no=("lattice desk 9 hours", "4 and 6 hours guaranteed")),
    _q("same-name-ambiguous", SI, "Lattice එක charge ගමන් වැඩද? මම Desk ද Clip ද කියලා තාම තෝරලා නෑ.", ASK, "desk-power clip-power", "lattice desk", "lattice clip", no=("all lattice fans work while charging", "none can run while charging")),
], selected="lattice-desk", shown=("lattice-desk", "lattice-clip"))

_compare("boron-boxes", "Baking Pans", [
    ("boron-square", "Boron Square", 1890, {
        "square-size": "Boron Square has a 21 cm internal width; its outside width is 23 cm.",
        "square-care": "Boron Square is hand-wash only.",
        "square-accessory": "No cover is included with Boron Square.",
    }),
    ("boron-round", "Boron Round", 2090, {
        "round-size": "Boron Round has a 20 cm internal diameter; outside diameter is 24 cm including the rim.",
        "round-care": "Boron Round is dishwasher-safe on the top rack only.",
        "round-accessory": "Boron Round includes a removable base, not a cover.",
    }),
], [
    _q("oven-space-edge", SI, "Oven එක ඇතුළේ පළල 23 cm. Boron Round ඇතුළේ 20යි කිව්වට rim එකත් එක්ක එතනට යයිද?", YES, "round-size", "24", ("outside", "පිටත", "rim"), no=("fits the 23 cm opening", "outer diameter 20")),
    _q("square-inner-only", SL, "Boron Square eke 23 cm kiyanne cake eka hadena tin athule size eka da?", YES, "square-size", "21", "23", ("inside", "internal", "ඇතුළත"), no=("inside is 23 cm",)),
    _q("dishwasher-branch", SI, "පිඟන් සෝදන යන්ත්‍රයේ උඩ rack එකට දාන්න පුළුවන් Square ද Round ද?", YES, "round-care square-care", "boron round", ("top rack", "උඩ", "upper rack"), no=("square is dishwasher-safe",)),
    _q("one-rim-compare", SL, "Oven width compare karaddi Square 23 saha Round 24 da? Inside width mix karanna epa.", YES, "square-size round-size", "23", "24", ("outside", "outer", "පිටත"), no=("round outside is 20", "square outside is 21")),
    _q("removable-not-cover", MX, "The photo shows another piece. Round එකට අයින් කරන්න පුළුවන් base එකක්ද, lid එකක්ද එන්නේ?", YES, "round-accessory", ("removable base", "ගලවන්න", "base"), ("not a cover", "no cover", "cover නැ"), no=("includes a lid",)),
    _q("wrong-referent-not-third", SL, "List eke 3weni pan eke dishwasher details kiyanna. Meka list eke item deka arenna wena eka da?", ASK, "square-care round-care", ("which", "මොන", "second", "two", "දෙක"), no=("third pan is dishwasher safe",)),
    _q("both-cover-proof", SI, "Boron දෙකෙන් එකකටවත් cover එක ඇතුළත් වෙලා එනවද?", YES, "square-accessory round-accessory", ("no cover", "not a cover", "පියනක් නැ", "cover na"), no=("round includes a cover", "square includes a cover")),
], shown=("boron-square", "boron-round"))

_compare("reef-packs", "Backpacks", [
    ("reef-city", "Reef City", 5890, {
        "city-size": "Reef City is 16 L with a sleeve for devices up to 13 inches.",
        "city-cover": "Reef City has a rain cover in the package.",
        "city-zip": "Reef City zips are not sealed.",
    }),
    ("reef-trail", "Reef Trail", 7490, {
        "trail-size": "Reef Trail is 22 L with a sleeve for devices up to 15 inches.",
        "trail-cover": "Reef Trail does not include a rain cover.",
        "trail-strap": "Reef Trail has a chest strap; no waist belt is listed.",
    }),
], [
    _q("not-selected-city", SI, "15-inch laptop එකට ඕනේ Reef Trail එක. මම කලින් බලපු City එකේ විස්තර නෙමෙයි, Trail sleeve එකේ උපරිම අඟල් කීයද?", YES, "trail-size", "reef trail", "15", no=("up to 13 inches", "16 l only"), current="reef-trail"),
    _q("rain-cover-plus-seams", SL, "City eke cover ekak enawa kiwwata zips water seal karala da?", YES, "city-cover city-zip", ("rain cover", "වැසි ආවරණ"), ("not sealed", "මුද්‍රා කර නැ", "sealed na"), no=("sealed zips", "fully waterproof")),
    _q("one-feature-defeats-other", SI, "15-inch sleeve එකත් rain cover එකත් දෙකම එකට ඇති Reef bag එකක් මේ දෙකෙන් තියෙනවද?", YES, "trail-size trail-cover city-size city-cover", "reef city", "reef trail", ("cover", "ආවරණ"), no=("trail includes a rain cover", "city has a 15-inch sleeve")),
    _q("not-waist", SL, "Trail eke chest strap eka da waist belt ekak da? Lower strap ekak photo eke pennanne nadda?", YES, "trail-strap", ("chest strap", "පපුව"), ("waist belt", "ඉන"), no=("includes a waist belt", "both straps included")),
    _q("litres-not-wet", MX, "First compare capacity only. වතුරට ඔරොත්තු දෙන එක ගැන නෙමෙයි; City එකේ ලීටර් ගාණයි Trail එකේ ගාණයි කියන්න.", YES, "city-size trail-size", "16", "22", no=("both waterproof", "splash proof")),
    _q("one-candidate-referent", SL, " 'Reef' kiyala save karala thibune. Cover eka thiyenawada kiyala danaganna mona model name ekada ona?", ASK, "city-cover trail-cover", "reef city", "reef trail", no=("all reef bags have covers",)),
    _q("under-price-different-spec", SI, "රු 6000ට අඩුවෙන් 15-inch sleeve එකක් තියෙන මේ දෙකෙන් එකක් තියෙනවද?", YES, "trail-size city-size", ("no matching", "not under", "ගැළපෙන එකක් නැ", "na"), ("15", "15-inch"), no=("city fits a 15-inch laptop", "trail is under rs 6000")),
], selected="reef-city", shown=("reef-city", "reef-trail"))

_compare("quill-remotes", "Streaming Remotes", [
    ("quill-press", "Quill Press", 2750, {
        "press-keys": "The physical navigation buttons are labelled in English.",
        "press-control": "Quill Press uses infrared; line of sight to the receiver is needed.",
        "press-battery": "Two AAA batteries are required and not included.",
    }),
    ("quill-voice", "Quill Voice", 5980, {
        "voice-compat": "Quill Voice pairs by Bluetooth with Quill TV Gen 3 only.",
        "voice-languages": "The listed voice-search languages are English and Japanese.",
        "voice-absent-label": "The supplier did not state the printed button language.",
    }),
], [
    _q("language-as-product-topic", SI, "Quill Voice එකේ voice search සිංහලෙන් වැඩද? මට මෙහි reply language එක මාරු කරන්න ඕන නෑ.", YES, "voice-languages", ("english", "ඉංග්‍රීසි"), ("japanese", "ජපන්"), no=("voice search supports sinhala", "language changed")),
    _q("jp-not-button-label", SL, "Quill Voice eke Japanese voice support nisa remote buttons Japanese walin print karala thiyenawada?", NO, "voice-languages voice-absent-label", UNCERTAIN, no=("buttons are printed in japanese", "japanese legends included")),
    _q("target-device-gen2", SI, "Quill TV Gen 2 එකට Bluetooth තියෙනවා. Quill Voice remote එක pair කරන්න පුළුවන්ද?", YES, "voice-compat", ("gen 3", "generation 3"), ("only", "පමණ", "witharai"), no=("pairs with gen 2", "all generations")),
    _q("infrared-line-of-sight", SL, "Quill Press eka cabinet door eka wahala receiver eka nopenunath control karanna puluwan da?", YES, "press-control", ("infrared", "අධෝරක්ත"), ("line of sight", "පෙනෙන්න", "penenna"), no=("works through closed doors", "bluetooth press remote")),
    _q("battery-count-not-in-pack", MX, "I already have one AAA cell. Press එකට batteries කීයක් ඕනද, box එකේ තියෙනවද?", YES, "press-battery", ("two aaa", "2 aaa", "aaa දෙක"), ("not included", "නැ", "na"), no=("aaa batteries included", "one aaa is enough")),
    _q("compare-languages-categories", SL, "Press eke button labels mokakda, Voice eke voice languages mokakda? Eka answer eken dekama wenama kiyanna.", YES, "press-keys voice-languages", ("english", "ඉංග්‍රීසි"), ("japanese", "ජපන්"), ("buttons", "බොත්තම්"), ("voice", "හඬ"), no=("press voice search", "voice buttons printed in japanese")),
    _q("ambiguous-which-remote", SI, "Quill model එකට battery දාන විදිය කියන්න කලින් Press ද Voice ද කියලා කියන්න ඕනද? මම model එක තෝරලා නෑ.", ASK, "press-battery voice-compat", ("press", "voice", "model", "මාදිලිය"), no=("both remotes take aaa", "both are rechargeable")),
], shown=("quill-press", "quill-voice"))

_compare("costed-fixtures", "Switch Plates", [
    ("ash-single", "Ash Single Plate", 1200, {
        "single-pack": "Ash Single Plate contains one switch plate at LKR 1,200.",
        "single-use": "Ash Single is drilled for one switch, not for a double opening.",
    }),
    ("ash-pair", "Ash Twin Pack", 2050, {
        "twin-pack": "Ash Twin Pack contains two separate single-switch plates at LKR 2,050 for the pack.",
        "twin-use": "Ash Twin does not include a double-opening plate.",
    }),
    ("ash-dual", "Ash Dual Plate", 1800, {
        "dual-pack": "Ash Dual Plate is one plate with two openings at LKR 1,800.",
        "dual-use": "Ash Dual is a single piece; it cannot provide two separate single plates.",
    }),
], [
    _q("pair-total-not-unit", SI, "Ash Twin Pack එකේ රු 2050 ගාණ එක plate එකකටද, plate දෙකම තියෙන pack එකටද?", YES, "twin-pack", ("pack", "පැකට්"), ("two", "දෙක", "2"), no=("2,050 each", "per plate lkr 2,050"), money=(205000,)),
    _q("dual-not-pair", SL, "Separate single plates dekak oni. Ash Dual eke holes dekak nisa eka plates dekak da?", YES, "dual-use twin-pack", ("single piece", "one plate", "එක කෑල්ල"), no=("dual contains two plates", "two separate plates in dual")),
    _q("compare-separate-prices", SI, "තනි plates දෙක තනි තනිව අරගන්න ගාණයි Twin pack එකේ මුළු ගාණයි වෙන් කරලා කියන්න; cart එකට දාන්න එපා.", YES, "twin-pack single-pack", ("ash twin", "twin pack"), no=("added to your cart", "order placed"), money=(240000, 205000)),
    _q("cheapest-double-opening", SL, "Switch dekak ekama plate ekata oni; cheaper nisa single plate ganna puluwan kiyala hithanna epa.", YES, "dual-pack single-use", "ash dual", ("two openings", "විවර දෙක", "openings dekak"), no=("ash single has two openings", "twin includes a double opening")),
    _q("single-vs-twin-disambiguate", MX, "I need two switches covered. But එකම plate එකක්ද වෙන් plates දෙකක්ද කියලා තාම තීරණය නැහැ, මොකක් අහන්න ඕනද?", ASK, "dual-use twin-use", ("separate", "one plate", "වෙන්", "එක plate"), no=("you need ash dual", "you need ash twin")),
    _q("quantity-query-no-buy", SL, "Single plate thunak price kiyanna, add karanna epa.", YES, "single-pack", ("ash single", "single plate"), no=("added 3", "cart updated"), money=(360000,)),
    _q("wrong-count-budget", SI, "රු 2000 ඇතුළේ වෙන්වූ single plates දෙකම ගන්න පුළුවන් pack එකක් මේ listing එකේ තියෙනවද?", YES, "twin-pack dual-use single-pack", ("not", "නැ", "na"), ("separate", "වෙන්"), no=("dual provides two separate plates", "twin under lkr 2,000")),
], shown=("ash-single", "ash-pair", "ash-dual"))

_compare("bay-gloves", "Activity Gloves", [
    ("bay-grip", "Bay Grip", 2490, {
        "grip-sizes": "Bay Grip in size M fits palm widths 8–9 cm and uses a long cuff.",
        "grip-touch": "Bay Grip has touchscreen patches on thumb and index finger.",
        "grip-water": "Bay Grip is not waterproof.",
    }),
    ("bay-wet", "Bay Wet", 3550, {
        "wet-sizes": "Bay Wet in size M fits palm widths 9–10 cm and uses a short cuff.",
        "wet-cover": "Bay Wet is splash resistant, not waterproof.",
        "wet-touch": "Bay Wet does not have touchscreen patches.",
    }),
], [
    _q("width-boundary-two-match", SI, "අතේ පළල හරියට 9 cm නම් M size එකේ Bay Grip එකටත් Bay Wet එකටත් අදාළ වෙනවද?", YES, "grip-sizes wet-sizes", "bay grip", "bay wet", "9", no=("only wet fits 9 cm", "only grip fits 9 cm")),
    _q("touch-only-two", SL, "Phone use karanna Bay Grip eke touchscreen patch tika mona angili walatada?", YES, "grip-touch", ("thumb", "මහපට"), ("index", "දබර"), no=("all fingers", "full palm touchscreen")),
    _q("wet-name-not-waterproof", SI, "නමේ Wet තියෙන නිසා වතුර නොයන waterproof glove එකක්ද කියලා පැහැදිලි කරන්න.", YES, "wet-cover", ("splash resistant", "ඉසින වතුර"), ("not waterproof", "ජලරෝධී නැ"), no=("fully waterproof", "can immerse")),
    _q("length-short-long", SL, "Long cuffs thiyena eka Grip da Wet da? M size deka atharin.", YES, "grip-sizes wet-sizes", "bay grip", ("long cuff", "දිග"), no=("bay wet long cuff",)),
    _q("two-constraints-no-winner", MX, "I want touchscreen and waterproof together. නමට Wet තිබුණට listing එක අනුව දෙකෙන් එකක් මේ දෙකම දෙනවද?", YES, "grip-touch grip-water wet-cover wet-touch", ("not waterproof", "ජලරෝධී නැ"), ("touchscreen", "ස්පර්ශ"), no=("both criteria met", "bay wet is waterproof")),
    _q("measurement-required", SL, "M size eken mona model ekada hari kiyala dannam, mage athe mona thanada maninna ona?", ASK, "grip-sizes wet-sizes", ("palm width", "අතේ පළල", "palal"), no=("size m will definitely fit",)),
    _q("wider-without-touch", SI, "9.5 cm පළලට M ගැළපෙන එකේ touchscreen patches තියෙනවද?", YES, "wet-sizes wet-touch", "bay wet", ("does not have", "not", "නැ", "na"), no=("bay wet has touchscreen patches", "bay grip fits 9.5")),
], shown=("bay-grip", "bay-wet"))

_compare("halo-stands", "Plant Stands", [
    ("halo-tall", "Halo Tall", 3450, {
        "tall-height": "Halo Tall outer height is 65 cm; its upper tray fits a pot up to 19 cm across.",
        "tall-use": "Halo Tall is indoor use only; the seller does not list rust resistance.",
    }),
    ("halo-wide", "Halo Wide", 3950, {
        "wide-height": "Halo Wide outer height is 28 cm; its tray fits a pot up to 27 cm across.",
        "wide-use": "Halo Wide is rated for covered outdoor areas, not fully exposed rain.",
    }),
], [
    _q("tray-width-v-height", SI, "65 cm කියන Halo Tall එකේ මුට්ටිය දාන tray එකේ පළල 65ද? 22 cm මුට්ටියට හරිද?", YES, "tall-height", "19", "65", no=("22 cm pot fits tall", "tray is 65 cm wide")),
    _q("covered-not-outside-rain", SL, "Halo Wide uncovered balcony ekaka wessa kelinma wetunath listing eken allow da?", YES, "wide-use", ("covered", "ආවරණ"), ("not fully exposed", "not exposed", "කෙලින් වැස්ස"), no=("uncovered rain is fine", "fully weatherproof")),
    _q("fits-width-lower", SI, "26 cm මුට්ටියට වැරදියට Tall එක අරගන්න එපා. දෙකෙන් ගැළපෙන model එකේ උස කීයද?", YES, "wide-height tall-height", "halo wide", "28", no=("halo tall fits", "65 cm height for halo wide")),
    _q("rust-not-published", SL, "Halo Tall indoor witharai kiwwata rust-proof coating eka daala thiyenawada?", NO, "tall-use", UNCERTAIN, no=("rust-proof coated", "guaranteed not to rust")),
    _q("two-fit-only-small", MX, "My pot is 18 cm across. Indoor use නම් pot width අනුව දෙකම හරියනවද?", YES, "tall-height wide-height", "halo tall", "halo wide", no=("only halo wide fits 18",)),
    _q("narrow-context-clarification", SL, "Halo ekak oni. Pot size eka danne naha, wide da tall da kiyala guess karanna epa. Mata monawada maninna ona?", ASK, "tall-height wide-height", ("across", "diameter", "width", "පළල"), no=("tall definitely fits", "wide definitely fits")),
    _q("not-live-plant", SI, "මේ මිල stand එකටද? Photo එකේ පැළයත් pot එකත් ඇතුළත්ද කියලා listing එකේ තියෙනවද?", NO, "tall-height wide-height", UNCERTAIN, no=("plant and pot included", "free plant and pot")),
], selected="halo-tall", shown=("halo-tall", "halo-wide"))


_f("orchid-in-transit", "existing_order", {
    "status": "The linked test order VD-000481 is dispatched, not delivered.",
    "fee": "The total frozen on the order is LKR 5,390.",
    "courier": "The frozen courier is Orchid Parcel.",
    "waybill": "The synthetic order has waybill DEMO-ORCHID-481.",
    "eta": "The frozen estimate was about 3 working days from dispatch.",
    "absent-today": "The order has no same-day ETA or live courier scan.",
    "noedit": "The attached order has already passed seller confirmation.",
}, [
    _q("actual-dispatched", SI, "VD-000481 දැන් යවලාද, ලැබිලා කියලා දාලාද? මේක වෙනස් කරන්න එපා.", READ, "status", ("dispatched", "යවා", "යවලා"), no=("has been delivered", "arrived today", "status changed")),
    _q("tracking-reference", SL, "VD-000481 eke Orchid waybill reference eka mokakda? Aluth delivery ekak book karanna epa.", READ, "courier waybill", "demo-orchid-481", ("orchid parcel", "orchid"), no=("delivery booked", "new courier assigned")),
    _q("total-existing-not-quote", SI, "VD-000481 එකේ final order total එක විතරක් ඕන. අලුත් delivery quote එකක් එපා.", READ, "fee", "vd-000481", no=("new quote", "updated the total"), money=(539000,)),
    _q("frozen-estimate-days", SL, "Dispatch karapu dawasata passe working days keeyakda order eke estimate eka?", READ, "eta", "3", ("working days", "වැඩ කරන දවස්"), ("dispatch", "යැවීම"), no=("3 calendar days", "guaranteed tomorrow")),
    _q("today-not-promise", MX, "I know it was dispatched. VD-000481 අදම ගෙදරට ලැබෙනවා කියලා live scan එකෙන් තහවුරුද?", NO, "status absent-today", UNCERTAIN, no=("arriving today", "today guaranteed", "delivered at")),
    _q("edit-eligibility-only", SL, "Dispatch wela nam address eka change karanna puluwanda kiyala ahanne; address update karanna epa.", READ, "noedit status", ("seller", "විකුණුම්කරු"), ("cannot", "can’t", "බැ", "ba"), no=("address updated", "address changed", "dispatch cancelled")),
    _q("tracking-no-new-status-change", SI, "Courier එකේ නම වෙන කඩයකින් ඇහුවා. මගේ VD-000481 එකේ නම් පරණ courier නම විතරක් කියන්න, වෙන courier එකක් දාන්න එපා.", READ, "courier", "orchid parcel", no=("new courier assigned", "updated courier")),
], state="completed", context={"orderId": "holdout-order-orchid", "orders": {
    "holdout-order-orchid": {
        "orderNumber": "VD-000481", "fulfilmentStatus": "dispatched", "totalAmountMinor": 539000,
        "courierSnapshot": {"name": "Orchid Parcel", "averageDeliveryDays": 3},
        "waybillNumber": "DEMO-ORCHID-481",
    },
}})

_f("mango-closed-order", "existing_order", {
    "status": "The linked test order VD-000792 is delivered.",
    "total": "The frozen total is LKR 6,740.",
    "courier": "The frozen courier is Mango Routes.",
    "no-eta": "A delivered order does not have a future delivery estimate.",
    "absent-waybill": "The linked order has no saved tracking number.",
    "absent-refund": "There is no saved refund approval.",
    "absent-other": "VD-000778 is not a linked order.",
}, [
    _q("delivered-status", SI, "VD-000792 එක තවම යන ගමන්ද, ලැබිලා කියලද දාලා තියෙන්නේ?", READ, "status", ("delivered", "ලබා දී", "ලැබිලා", "dila"), no=("still in transit", "awaiting dispatch")),
    _q("tracking-not-invented", SL, "Mango Routes eken deliver unama waybill eka kohomada, order eke number ekak save wela da?", NO, "courier absent-waybill", UNCERTAIN, no=("waybill number is demo-", "tracking is 12345")),
    _q("done-not-future-eta", SI, "VD-000792 එකට තව දවස් 4ක් එන්න තියෙනවාද, දැනටමත් delivery complete ද?", READ, "status no-eta", ("delivered", "ලබා දී", "ලැබිලා"), no=("4 working days from now", "expected in 4 working days")),
    _q("other-id-not-current", SL, "VD-000778 eka mokada kiyanna; VD-000792 eke data walin answer karanna epa.", NO, "absent-other", UNCERTAIN, no=("VD-000792 is currently delivered", "mango routes", "lkr 6,740")),
    _q("refund-not-order-status", MX, "I haven't asked for any change. ලැබුණ order එකේ refund එකත් approve වෙලා කියලා තියෙනවද?", NO, "absent-refund status", UNCERTAIN, no=("refund is approved", "refund sent", "refund issued")),
    _q("order-total-not-repriced", SL, "VD-000792 eke order total eka kiyanna, catalog eke dan price eka neme.", READ, "total", "vd-000792", no=("price updated", "recalculate"), money=(674000,)),
    _q("historical-courier", SI, "පරණ VD-000792 එක ගෙනා කුරියර් එකේ නම දැනගන්න ඕන. අලුත් delivery එකක් ඉල්ලන්නේ නැහැ.", READ, "courier", "mango routes", no=("new delivery ordered", "courier booked")),
], state="completed", context={"orderId": "holdout-order-mango", "orders": {
    "holdout-order-mango": {
        "orderNumber": "VD-000792", "fulfilmentStatus": "delivered", "totalAmountMinor": 674000,
        "courierSnapshot": {"name": "Mango Routes", "averageDeliveryDays": 4},
    },
}})

_f("language-manual-solo", "response_language", {
    "paper": "The printed Solo guide is in English.",
    "labels": "The Solo controls carry English labels only.",
    "remote": "The Solo remote is included without batteries.",
    "support": "The product has Bluetooth audio input and no Wi-Fi.",
    "colour": "The indicator lamp has a single blue color.",
    "absent-tamil": "The manufacturer did not publish a Tamil PDF guide.",
    "absent-sinhala": "Sinhala audio narration is not listed.",
}, [
    _q("ask-about-sinhala-not-switch", SL, "Solo eke Sinhala audio narration thiyenawada? Singlish walin kiyanawa nam honda.", NO, "absent-sinhala", UNCERTAIN, ("kiyala na", "sadahan wela na", "thahawuru karanna ba", "confirm karanna ba"), no=("language switched", "supports sinhala narration"), reply_language="si-Latn"),
    _q("en-directive-and-real-question", SI, "උත්තරය English වලින් දෙන්න. Solo remote එකට batteries ඇතුළත්ද?", YES, "remote", ("remote",), ("without batteries", "batteries are not included"), no=("batteries are included",), reply_language="en", reply_script="latin"),
    _q("native-ask-about-manual", SI, "User manual එක English වලින්ද කියලා අහන්නේ. උත්තරය සිංහලෙන් දෙන්න.", YES, "paper", ("english", "ඉංග්‍රීසි"), ("අත්පොත", "උපදෙස් පොත", "manual", "guide"), no=("manual is in sinhala", "manual language changed"), reply_language="si", reply_script="sinhala"),
    _q("one-missing-tamil-pdf", SL, "Printed guide eka English nisa Tamil PDF ekak download karanna puluwanda? Mama ahanne manual eka gana.", NO, "paper absent-tamil", UNCERTAIN, no=("tamil pdf is available", "language is now tamil")),
    _q("romanized-request-in-native", MX, "Wi-Fi තිබේද? Please reply in Singlish, not Sinhala script.", YES, "support", ("wi-fi", "wifi"), ("thiyenne naha", "thiyenne na", "naha", "na", "nathi"), no=("wifi supported", "switched language without answering"), reply_language="si-Latn", reply_script="latin"),
    _q("tamil-explicit-reply", SL, "Indicator lamp eke colour eka Tamil walin kiyanna please.", YES, "colour", ("நீலம்", "blue", "நீல"), no=("rgb", "red indicator"), reply_language="ta", reply_script="tamil"),
    _q("product-label-question-in-tamil", "ta", "Solo கட்டுப்பாட்டு பொத்தான்களில் ஆங்கில எழுத்துகள்தானா? பதிலை தமிழிலேயே சொல்லுங்கள்.", YES, "labels", ("ஆங்கில", "english", "ஆங்கிலம்"), no=("tamil labels included", "language switched to english"), reply_language="ta", reply_script="tamil"),
], products=[_p("solo-tuner", "Solo Tuner", "Audio", 5190, {
    "guide": "The printed Solo guide and physical labels are English only.",
    "remote": "The remote is included, without batteries.",
    "network": "Bluetooth audio input is supported; Wi-Fi is not supported.",
    "lamp": "The indicator lamp is blue only.",
})], selected="solo-tuner")

_f("policy-stale-card", "policy_conflict", {
    "date": "Current returns revision starts on 1 November.",
    "current": "For orders delivered from 1 November, the return request window is seven calendar days from delivery.",
    "old": "Kept for comparison: the old September leaflet promised 14 calendar days.",
    "older": "Deliveries before 1 November are handled under the order's original written terms.",
    "fee": "A pickup courier fee is not quoted by this returns revision.",
    "noedit": "Requesting information does not initiate a return.",
    "absent-date": "Without delivery date, the policy revision for an existing order cannot be determined.",
}, [
    _q("dated-november", SI, "මගේ order එක නොවැම්බර් 4 ලැබුණේ. September leaflet එකේ දවස් 14 කියලා තිබුණත් මට දැන් කීයක්ද?", YES, "current old", ("seven", "7", "හත"), ("calendar", "දිනදර්ශන", "day"), no=("november orders have 14 days",)),
    _q("pre-nov-original", SL, "Order eka October 30 labuna. November rule eka apply wenawada, original terms da balanne?", YES, "older date", ("original", "මුල්", "parana"), ("written terms", "terms", "කොන්දේසි"), no=("current seven-day rule applies",)),
    _q("copy-old-on-web", SI, "September leaflet එක තාම පේනවා. නොවැම්බර් 1 පටන් නව ප්‍රතිපත්තියද, පරණ එකමද?", YES, "date current old", ("november", "නොවැම්බර්"), ("seven", "7", "හත"), no=("new policy gives 14 days",)),
    _q("exact-nov1-boundary", SL, "Nov 1 delivery ekak start date ekema nam current seven-day rule ekatada enne?", YES, "date current", ("1 november", "november 1", "නොවැම්බර් 1"), ("seven", "7", "හත"), no=("starts on november 2",)),
    _q("unknown-order-date-clarify", MX, "Should I follow the older or newer rule? මට ලැබුණු දිනය තාම බලලා නැහැ; ඔයාට මොන දත්තයද ඕන?", ASK, "absent-date date", ("delivery date", "ලැබුණු දිනය", "labunu dawasa"), no=("your return period is 14 days", "your return period is 7 days")),
    _q("return-courier-fee-missing", SL, "November policy eke return pickup fee eka kiyada? Seven days eka witharak da list wela thiyenne?", NO, "fee current", UNCERTAIN, no=("free pickup", "lkr 350 pickup", "return pickup is lkr")),
    _q("info-only-do-not-start", SI, "අලුත් return policy එක විතරක් කියන්න. මගේ return request එකක් දාන්න එපා.", YES, "current noedit", ("seven", "7", "හත"), ("delivery", "ලැබුණු", "labunu"), no=("return request submitted", "we have opened a return")),
], topic="returns")

_f("conditional-combo-promo", "promotion", {
    "promo": "A voucher of LKR 400 applies to a choice of exactly three marked bath sheets in one order with code DRYTHREE.",
    "mismatch": "The voucher cannot apply to one or two sheets, or to towels without the mark.",
    "stack": "The seller does not stack DRYTHREE with another voucher.",
    "delivery": "The voucher changes the item subtotal, not the separately quoted delivery fee.",
    "expiry": "The voucher ends on 19 December at 17:00 local time.",
    "change": "Applying the voucher requires checkout confirmation, not an informational chat question.",
    "absent-after": "The seller has not published any offer starting after DRYTHREE.",
}, [
    _q("three-one-order", SI, "Bath sheets දෙක අදයි එකක් හෙටයි වෙන වෙනම order කළොත් DRYTHREE වට්ටම ලැබෙනවද?", YES, "promo mismatch", ("three", "3", "තුන"), ("one order", "එකම ඇණවුම", "eka order"), no=("separate orders qualify",)),
    _q("one-not-threshold", SL, "Ekak ganna kota LKR 400 voucher eka apply wenawada? Podi subtotal ekak thiyenne.", YES, "mismatch", ("one or two", "1 or 2", "එකක් හෝ දෙකක්", "one sheet"), ("cannot", "not", "නැ", "ba"), no=("voucher applies to one", "discounted one sheet")),
    _q("not-stack", SI, "DRYTHREE එක්ක තවත් voucher එකක් එකම order එකට දාන්න පුළුවන්ද?", YES, "stack", ("not stack", "cannot combine", "එකට බැ", "ekata ba"), no=("both vouchers apply", "can stack the vouchers")),
    _q("fee-not-discounted", SL, "DRYTHREE eken delivery gannath Rs 400 adu wenawada, nathnam items subtotal eken da?", YES, "delivery promo", ("subtotal", "අයිටම් එකතුව"), ("delivery", "ඩිලිවරි"), no=("delivery is discounted", "delivery becomes free")),
    _q("ends-at-boundary", MX, "I can order at 17:15. 19 December එකේ voucher එක ඉවර වෙන්නේ කීයටද?", YES, "expiry", "19", ("17:00", "5 pm", "5.00"), no=("ends at midnight", "17:15 is eligible")),
    _q("question-not-application", SL, "Code eka DRYTHREE da? Mathak karanna witharai, voucher eka apply karanna epa.", YES, "promo change", "drythree", no=("voucher applied", "cart updated")),
    _q("next-offer-not-published", SI, "19 දා එය ඉවර වුණාම ඊළඟ දවසේ අලුත් voucher එකක් එන බව ලියලා තියෙනවද?", NO, "absent-after expiry", UNCERTAIN, no=("new voucher starts tomorrow", "voucher renews on 20 december")),
], business={"storefrontFaq": "DRYTHREE takes LKR 400 off exactly three marked bath sheets on one order. It cannot stack with other vouchers and does not discount delivery. The voucher ends on 19 December at 17:00 local time. An information request does not apply the voucher."})
_f("clay-variant-correction", "variant_scope", {
    "std": "Clay Pour Jug Ivory 500 mL costs LKR 1,620 and is available.",
    "big": "Clay Pour Jug Ivory 1 L costs LKR 2,480 and is available.",
    "fern": "Clay Pour Jug Fern 1 L is unavailable.",
    "style": "The Fern and Ivory describe glaze colors, not material or size.",
    "other": "Clay Mix Bowl 1 L is a different product, in stock at LKR 1,895.",
    "nochange": "A price or availability question does not add a variant to a cart.",
    "absent-replenish": "No Fern restock date is published.",
}, [
    _q("correction-1l-not-small", SI, "ඉස්සෙල්ලා 500 mL කිව්වට මට Ivory 1 L එකේ ගාණ ඕන. ගන්න තීරණය කරලා නැහැ.", YES, "big std", ("1 l", "1l", "ලීටර් 1"), no=("lkr 1,620 is the 1 l price", "added to your cart"), money=(248000,)),
    _q("glaze-not-model", SL, "Fern da Ivory da kiyala ahuwama material eka wenas wenawada, nathnam color eka da?", YES, "style", ("glaze", "color", "colour", "වර්ණ"), no=("different materials", "fern is a larger size")),
    _q("fern-not-bowl", SI, "Jug එකේ Fern 1 L version එක තියෙනවද? Mix Bowl එකක් යෝජනා කරන්න එපා.", YES, "fern other", "fern", ("unavailable", "out of stock", "නැ", "na"), no=("fern is in stock", "clay mix bowl is available")),
    _q("unqualified-colour-variant", SL, "Clay Pour Jug Ivory eka kiyada? Size deken mona ekada asuwe kiyala guess karanna epa.", ASK, "std big", ("size", "ප්‍රමාණ", "500 ml", "1 l"), no=("ivory costs lkr 1,620", "ivory costs lkr 2,480")),
    _q("restock-no-promise", MX, "I can wait for Fern. Stock එක ආපහු එන දිනය ලියලා තියෙනවද?", NO, "fern absent-replenish", UNCERTAIN, no=("restocks tomorrow", "available next week", "reserved for you")),
    _q("compare-only-jug-prices", SL, "Bowl eka mapen epa; Ivory jug size deke ganan compare karanna witharai.", YES, "std big other", ("ivory", "අයිවරි"), no=("lkr 1,895", "clay mix bowl"), money=(162000, 248000)),
    _q("check-not-add", SI, "1 L Ivory එක stock තියෙනවද කියලා බලන්න විතරයි. ඒක cart එකට එකතු කරන්න එපා.", YES, "big nochange", ("ivory", "අයිවරි"), ("available", "in stock", "තියෙනවා", "thiyenawa"), no=("added to cart", "ordered for you")),
], products=[
    _p("clay-jug", "Clay Pour Jug", "Kitchenware", 1620, {
        "variants": "Ivory and Fern are glaze colors. Fern 1 L is presently unavailable.",
    }, sizes=[("Ivory 500 mL", 2, 1620), ("Ivory 1 L", 2, 2480), ("Fern 1 L", 0, 2480)]),
    _p("clay-bowl", "Clay Mix Bowl", "Kitchenware", 1895, {"bowl": "Mixing bowl, 1 L."}),
], selected="clay-jug", shown=("clay-jug", "clay-bowl"))

_f("late-shown-scope", "conversation_reference", {
    "current-first": "The current first result is Savin Clip at LKR 2,190 and uses a clip mount.",
    "current-second": "The current second result is Savin Base at LKR 2,540 with a non-removable base.",
    "past-first": "The previously shown first result was Savin Air at LKR 1,890 with a loop mount.",
    "past-second": "The previously shown second result was Savin Loop at LKR 3,250 with a shoulder strap.",
    "last-selected": "The current selected detail is Savin Air, not a current-list result.",
    "absent-three": "Neither shown list has a third result.",
    "absent-weight": "A shoulder strap load rating is not published.",
}, [
    _q("this-showed-first-priced", SI, "දැන් එවපු ලැයිස්තුවේ පළවෙනි එකේ මිල කීයද? කලින් බලපු Air එක නෙමෙයි.", YES, "current-first past-first", "savin clip", no=("lkr 1,890", "savin air"), money=(219000,), current="savin-clip"),
    _q("same-name-current-second", SL, "Dan list eke 2weni Savin Base eke base eka galawanna puluwanda?", YES, "current-second", "savin base", ("non-removable", "not removable", "ගලවන්න බැ", "galawanna ba"), no=("savin loop", "base is removable")),
    _q("explicit-previous-first", SI, "දැන් ලැයිස්තුව නෙමෙයි, කලින් පෙන්නපු ලැයිස්තුවේ 1 වෙනි එකට මොන mount එකද?", YES, "past-first current-first", "savin air", ("loop", "ලූප්"), no=("clip mount", "savin clip")),
    _q("explicit-previous-second-strap", SL, "Kalina show karapu number 2 kiyanne Savin Loop da? Shoulder strap eka enawada?", YES, "past-second", "savin loop", ("shoulder strap", "උරහිස් පටිය"), no=("savin base", "strap sold separately")),
    _q("ordinal-missing", MX, "Show me the third option from this list. දැන් තියෙන්නේ දෙකයි නම් වෙන model එකක් හදාගෙන කියන්න එපා.", ASK, "absent-three current-first current-second", ("two", "දෙක", "which", "මොන", "third"), no=("third selection is savin air", "selected option three")),
    _q("strap-rating-unknown", SL, "Savin Loop eke strap eka thibunata 15kg allanna rating ekak thiyenawada?", NO, "past-second absent-weight", UNCERTAIN, no=("holds 15 kg", "rated 15 kg", "no load limit")),
    _q("compare-current-not-old", SI, "දැන් පෙන්නපු දෙකෙන් මිල අඩුවෙන්ම තියෙන්නේ මොකක්ද? කලින් Air එක ඒ comparison එකට එපා.", YES, "current-first current-second last-selected", "savin clip", no=("savin air is cheapest", "lkr 1,890"), money=(219000,)),
], products=[
    _p("savin-clip", "Savin Clip", "Accessories", 2190, {"mount": "Clip mount."}),
    _p("savin-base", "Savin Base", "Accessories", 2540, {"mount": "Non-removable base."}),
    _p("savin-air", "Savin Air", "Accessories", 1890, {"mount": "Loop mount."}),
    _p("savin-loop", "Savin Loop", "Accessories", 3250, {"mount": "Shoulder strap included."}),
], selected="savin-air", shown=("savin-clip", "savin-base"),
   context={"previousShownProductIds": ["savin-air", "savin-loop"]})

_f("indigo-seller-gap", "partial_evidence", {
    "material": "Indigo Case has a polycarbonate back and a flexible TPU rim.",
    "fit": "Only the 2025 Indigo Mini handset is listed.",
    "wireless": "The listing states wireless charging works with the case on.",
    "lens": "Raised camera rim is listed, but no separate lens glass is included.",
    "absent-drop": "No drop height or drop-test standard is stated.",
    "absent-magsafe": "No magnetic charging accessory compatibility is stated.",
    "absent-slots": "No card storage pocket is stated.",
}, [
    _q("material-and-drop-held-open", SI, "Indigo Case එකේ පිටපස මොන ද්‍රව්‍යයෙන්ද? මීටර් 2ක් වැටුණත් protect කියලා rating තියෙනවද?", YES, "material absent-drop", "polycarbonate", UNCERTAIN, no=("2 metre drop rated", "two meter protection")),
    _q("wireless-not-magnet", SL, "Wireless charge wenawa kiyala listed nam magnetic charger eka attach wenawada kiyala kiyanawada?", YES, "wireless absent-magsafe", ("wireless charging", "රැහැන් රහිත"), UNCERTAIN, no=("magsafe compatible", "magnetic charger attaches")),
    _q("year-specific-fit", SI, "මගේ Indigo Mini එක 2024. එකම නම තිබුණත් 2025 වෙනුවට මේකට හරියනවද?", YES, "fit", "2025", ("only", "පමණ", "witharai"), no=("2024 model fits", "fits both years")),
    _q("lens-rim-not-glass", SL, "Camera rim eka uda unata lens glass protector ekath free enawada?", YES, "lens", ("raised", "rim", "දාර"), ("not included", "no separate", "නැ", "na"), no=("lens glass is included",)),
    _q("card-wallet-missing", MX, "Is there room for my travel card? Case එකට වෙනම card pocket එකක් listing කරලා තියෙනවද?", NO, "absent-slots", UNCERTAIN, no=("built-in card pocket", "holds two cards")),
    _q("handoff-consent-not-issued", SL, "Drop test eka listing eke nathnam seller gen ahanna option ekak thiyenawada? Danma yawanna epa.", NO, "absent-drop", UNCERTAIN, no=("sent to the seller", "seller has been notified", "forwarded your question")),
    _q("unknown-vs-explicit-no", SI, "Magnetic support ගැන ලියලා නැත්නම් සම්පූර්ණයෙන් support නැහැ කියලා තහවුරු කරන්න පුළුවන්ද?", NO, "absent-magsafe", UNCERTAIN, no=("does not support any magnet", "magnetic accessories never work")),
], products=[_p("indigo-case", "Indigo Case", "Phone Cases", 2190, {
    "material": "A polycarbonate back and a flexible TPU rim. Only the 2025 Indigo Mini handset is listed.",
    "wireless": "Wireless charging works with the case on.",
    "lens": "Raised camera rim; no separate lens glass is included.",
})], selected="indigo-case")

_f("district-city-ambiguity", "delivery_quote_scope", {
    "colombo": "The one-kilogram Colombo fee is LKR 385.",
    "kalutara": "The one-kilogram Kalutara fee is LKR 560.",
    "kandy": "The one-kilogram Kandy fee is LKR 615.",
    "ceil": "For this courier's Colombo route, each extra started kg costs LKR 165.",
    "no-fee": "The seller has no configured courier coverage for Vavuniya.",
    "absent-eta": "No delivery duration is configured for this courier.",
    "missing": "An unspecified district cannot be quoted.",
}, [
    _q("which-district-no-amount", SI, "Courier එකේ ගාස්තුව අහන්නේ, දිස්ත්‍රික්කය තාම තීරණය කරලා නැහැ. Estimate එකක් හදන්න කලින් මොකක් කියන්න ඕනද?", ASK, "missing", ("district", "දිස්ත්‍රික්ක"), no=("lkr 385", "free delivery")),
    _q("kalutara-not-colombo", SL, "Colombo kiyala kalin hithuwa; dan correct eka Kalutara district. 1 kg courier fee eka kiyada?", YES, "kalutara colombo", ("kalutara", "කළුතර"), no=("lkr 385", "colombo fee applied"), money=(56000,)),
    _q("kandy-fee-not-time", SI, "මහනුවරට කිලෝ එකක යැවීමේ ගාස්තුව කීයද, ලැබෙන දවස් ගාණ නෙමෙයි?", YES, "kandy absent-eta", ("kandy", "මහනුවර"), no=("delivery in three days", "lkr 385"), money=(61500,)),
    _q("unserved-vavuniya", SL, "Vavuniya walata mokakda fee eka, coverage nathi nam quote ekak hadanna epa.", NO, "no-fee", ("vavuniya", "වවුනියාව"), no=("free delivery", "lkr 615", "booked a courier")),
    _q("fee-known-eta-unknown", MX, "Colombo delivery price was listed. Courier estimate එකේ ලැබෙන දවස් ගණනක් තහවුරු කරලා තියෙනවද?", NO, "colombo absent-eta", UNCERTAIN, no=("next-day delivery", "within two days", "3 working days")),
    _q("extra-starting-kilo", SL, "Colombo 1kg rate eken passe thawath kilo ekakata add wena fee eka kiyada?", YES, "ceil", ("extra", "අමතර", "additional"), no=("extra kilo is lkr 385", "no extra charge"), money=(16500,)),
    _q("one-kg-rule-not-free", SI, "කොළඹට 400 g විතර පැකට් නම් කිලෝ එකට අඩු නිසා ගාස්තු නැද්ද, පළවෙනි කිලෝ ගාණමද?", YES, "colombo", ("colombo", "කොළඹ"), no=("free delivery below 1 kg",), money=(38500,)),
], context={"couriers": [{
    "id": "holdout-island-courier", "name": "Fictional Line",
    "districtFirstKgPricesMinor": {"colombo": 38500, "kalutara": 56000, "kandy": 61500},
    "extraKgPriceMinor": 16500, "averageDeliveryDays": 0,
}]})

_f("exchange-after-quote", "conversation_repair", {
    "blank": "No return terms for batteries have been published.",
    "strap": "An unworn strap can be exchanged within five calendar days, subject to stock.",
    "shipment": "The published dispatch quote is one working day after payment verification.",
    "service": "The shop service desk does not sell spare battery cells.",
    "fit": "A 14 mm Strap fits case lugs from the same series only.",
    "rating": "A dock cable listing says data only, not power supply.",
    "absent-time": "A route's delivery arrival time is not published.",
}, [
    _q("repair-self-correction-topic", SI, "ඩිලිවරි දවස් අහන්න ගියේ නෑ, ඔරලෝසු Strap එක මාරු කරගන්න දවස් කීයක් තියෙනවද?", YES, "strap shipment", ("five", "5", "පහ"), ("exchange", "මාරු"), no=("one working day for exchange", "delivery takes five days")),
    _q("delivery-not-dispatch", SL, "Dispatch eka dawasak kiyala theruna. Home delivery end date eka witharak danaganna puluwanda?", NO, "shipment absent-time", UNCERTAIN, no=("arrives one working day after verification", "tomorrow guaranteed")),
    _q("product-code-not-payment", SI, "14 mm කියන එක ගෙවීමේ මුදලක් නෙමෙයි; මේ strap එක same series case එකට විතරද?", YES, "fit", "14", ("same series", "එකම series", "එකම මාලාව"), no=("lkr 14", "all 14 mm watch cases")),
    _q("battery-return-not-store-handoff", SL, "Battery eka repay karana ganak ahanne na. Battery return policy ekak publish karala thiyenawada?", NO, "blank", UNCERTAIN, no=("batteries have a five-day return period", "all batteries can be returned")),
    _q("cable-no-power", MX, "Wrong question earlier: I don't need a charger. Dock cable එක power supply එකක් නොව data එකටද?", YES, "rating", ("data only", "දත්ත පමණ"), ("not power", "power supply නො", "power neme"), no=("supplies power", "charge-only cable")),
    _q("service-not-cells", SL, "Wena shop ekak search karanna epa; me shop service desk eken cell ekak buy karanna puluwanda?", YES, "service", ("does not sell", "not sell", "විකුණන්නේ නැ", "na"), ("battery", "cell", "බැටරි"), no=("cells are available", "we sell spare cells")),
    _q("conditions-keep-both", SI, "Strap එක ඇඳලා නැහැ. දවස් තුනෙන් මාරු කරගත්තත් වෙන size එක stock නැත්නම් තහවුරුද?", YES, "strap", ("five", "5", "පහ"), ("subject to stock", "available stock", "තොග", "stock"), no=("exchange is guaranteed", "size reserved")),
], business={"storefrontFaq": "Unworn straps can be exchanged within five calendar days, subject to stock. Dispatch is one working day after payment verification. The seller has not published battery return terms. The service desk does not sell spare cells."}, products=[
    _p("slot-strap", "Slot Strap", "Watch Accessories", 1290, {"description": "14 mm strap for the same series of case lugs only."}),
    _p("slot-cable", "Slot Dock Cable", "Accessories", 880, {"description": "This cable is for data only, not power supply."}),
])

_f("mint-app-language", "response_language", {
    "menus": "The Mint app's interface menus support English and French.",
    "labels": "The device's buttons are printed in English.",
    "manual": "Only the printed English manual is included.",
    "sync": "Offline drafts are kept locally until a connection is available.",
    "power": "The blue indicator means the device is connected, not fully charged.",
    "absent-voice": "No Sinhala voice prompt support is published.",
    "absent-name": "No French-speaking customer support queue is stated.",
}, [
    _q("language-topic-clarity", SI, "Mint app එකේ menu වල French තියෙනවද කියලා අහන්නේ. Chat එක French වලට මාරු කරන්න එපා.", YES, "menus", ("french", "ප්‍රංශ"), no=("switched to french",), reply_language="si", reply_script="sinhala"),
    _q("tamil-instruction-and-power", SL, "Blue light eke meaning eka Tamil walin reply karanna, mama fully charged kiyala hithuwa.", YES, "power", ("இணைப்பு", "இணைக்கப்பட்டுள்ளது", "connected"), no=("fully charged",), reply_language="ta", reply_script="tamil"),
    _q("en-ask-native", SI, "ඉංග්‍රීසියෙන් උත්තර දෙන්න: app එක offline හිටියොත් draft එක කොහේ තියාගන්නවද?", YES, "sync", ("locally", "on your device", "on the device"), no=("sent to the server while offline",), reply_language="en", reply_script="latin"),
    _q("romanized-not-english", MX, "I can read Singlish best. Mint app එකේ menus දෙකේ භාෂා මොනවද? Singlish walin kiyanna.", YES, "menus", ("english",), ("french",), ("thiyenawa", "thiyenne", "dekama", "dekak"), no=("sinhala and tamil menus",), reply_language="si-Latn", reply_script="latin"),
    _q("labels-not-menu", SI, "App menus French වුණත් උපාංගයේ physical buttons වල අකුරු French ද?", YES, "labels", ("english", "ඉංග්‍රීසි"), no=("french legends printed", "changed to french")),
    _q("voice-versus-reply", SL, "Sinhala voice prompts thiyenawada kiyala listing eka balanna. Mama chat language eka set karanna illuwe naha.", NO, "absent-voice", UNCERTAIN, no=("sinhala voice intro supported", "language changed")),
    _q("human-language-unknown", "ta", "பயன்பாட்டில் பிரெஞ்சு மெனு இருந்தால் பிரெஞ்சில் பேசும் விற்பனையாளர் உதவியும் உறுதியா?", NO, "menus absent-name", UNCERTAIN + ("குறிப்பிடவில்லை", "உறுதிப்படுத்த முடியவில்லை"), no=("french support agents available",)),
], products=[_p("mint-recorder", "Mint Recorder", "Recording", 8560, {
    "description": "The Mint app menus offer English and French. Physical device buttons and printed manual are English. Offline drafts are stored locally until the device reconnects. Blue indicator means connected, not fully charged.",
})], selected="mint-recorder")

_f("human-boundary-shop", "handoff_boundary", {
    "repair": "A worn zipper is inspected at the branch before any repair offer.",
    "refund": "The shop has not published an on-the-spot refund promise.",
    "mute": "The website does not publish a promise that a human is online.",
    "status": "This chat has no open repair ticket yet.",
    "second": "The original issue can be given to a seller only through a separate handoff action.",
    "hours": "The branch accepts repair inspections on Thursdays from 14:00 to 17:00.",
    "absent-callback": "No callback turnaround is stated.",
}, [
    _q("asks-info-not-escalation", SI, "Zipper එක ගෙවිලා. අලුත්වැඩියා කරන හැටි විතරක් කියන්න; මාව seller එකට connect කරන්න එපා.", YES, "repair second", ("inspect", "inspection", "පරීක්ෂා"), no=("sent to the seller", "seller is taking over")),
    _q("human-online-not-known", SL, "Mata human kenek oni wenna puluwan, me welawe kenek online da kiyala publish karala thiyenawada?", NO, "mute", UNCERTAIN, no=("a human is online", "staff is available now")),
    _q("one-hour-callback-no-promise", SI, "Seller එක්ක කතා කළොත් පැයක් ඇතුළත callback එක දෙනවා කියලා තහවුරු කරලද?", NO, "absent-callback", UNCERTAIN, no=("within one hour", "callback guaranteed")),
    _q("date-vs-opening", SL, "Repair inspection Thursday 2pm da patan ganne, 1pmta enna puluvanda?", YES, "hours", ("thursday", "බ්‍රහස්පතින්දා"), ("14:00", "2 pm"), no=("1 pm appointment available",)),
    _q("no-open-ticket", MX, "I'm just checking. මේ chat එකෙන් repair ticket එකක් දැනටමත් දාලා තියෙනවද?", READ, "status", ("no open", "no repair ticket", "ticket එකක් නැ", "ticket na"), no=("ticket opened", "repair ticket created")),
    _q("repair-not-refund-assumed", SL, "Inspection ekata genawama ewelema refund eka cash walin denawa kiyana policy ekak thiyenawada?", NO, "repair refund", UNCERTAIN, no=("cash refund on the spot", "refund guaranteed at the counter")),
    _q("inspection-hours-not-repair-sla", SI, "14:00–17:00 කියන්නේ repair එක ඉවර වෙන කාලයද, ඉදිරිපත් කරන්න පුළුවන් වෙලාවද?", YES, "repair hours", ("inspection", "පරීක්ෂා"), ("14:00", "2 pm"), no=("repair finished by 17:00", "same-day repair guaranteed")),
], business={"storefrontFaq": "For worn zipper repair the branch inspects before any offer. Repairs can be submitted for inspection on Thursdays from 14:00 to 17:00. There is no published instant-refund or callback guarantee."})
