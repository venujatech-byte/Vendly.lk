"""Novel seller decision contexts, kept out of the frozen 3,221-question set.

All rows are handwritten synthetic prompts. Each facet covers a materially
different condition, exception, order observation or missing input; changing
locale alone does not create another case. Policies, stores and fixtures are
fictional and do not assert local law or actual seller practices.
"""
from copy import deepcopy

_FIXTURES = {}
_CASES = []
_LOCALE = {"S": "si", "L": "si-Latn", "M": "mixed"}
_OUTCOME = {"Y": "supported", "N": "unknown", "A": "clarify", "R": "order_read_only"}
_UNCERTAINTY = (
    "not listed", "not specified", "not stated", "not published", "cannot confirm",
    "could not confirm", "don’t see that detail", "not mentioned", "not enough information",
    "සඳහන් කරලා නැහැ", "සඳහන් වෙලා නැහැ", "තහවුරු කරන්න බැහැ", "කියන්න බැහැ",
    "කියලා නැහැ", "දාලා නැහැ", "sadahan wela na", "kiyala na", "confirm karanna ba",
)


def _nonblank(block):
    return [line.strip() for line in block.splitlines() if line.strip()]


def _seed(slug, topic, evidence, rows, *, key=None, product=None, context=None, business=None):
    facts = dict(tuple(field.strip() for field in line.split("|", 1)) for line in _nonblank(evidence))
    published = " ".join(fact for label, fact in facts.items() if not label.startswith("absent-"))
    shop = {"name": "Fictional Supplement Shop"}
    products = []
    fixture_id = f"supplement.{slug}"
    assert fixture_id not in _FIXTURES
    if key:
        shop["storefrontPolicyAnswers"] = {key: published}
    elif not product:
        shop["storefrontFaq"] = published
    shop.update(business or {})
    scenario = {"business": shop, "products": products, "facts": facts, **(context or {})}
    if product:
        name, category, price = product
        products.append({
            "id": slug, "name": name, "categoryName": category, "description": published,
            "sellingPriceMinor": price * 100, "availableStock": 4, "weightGrams": 300,
            "variants": [{"id": slug + "-standard", "sellingPriceMinor": price * 100, "availableStock": 4}],
        })
        scenario["selectedProductId"] = slug
    _FIXTURES[fixture_id] = scenario
    for line in _nonblank(rows):
        fields = [field.strip() for field in line.split("|")]
        assert len(fields) in (7, 8), line
        facet, locale, outcome, refs, question, require, forbid = fields[:7]
        expected = {
            "outcome": _OUTCOME[outcome], "facts": refs.split(), "mutation": "none",
            "anyText": [list(_UNCERTAINTY) if part == "?" else part.split("~") for part in require.split(";")],
            "noneText": forbid.split(";"),
        }
        if len(fields) == 8:
            expected["moneyMinor"] = [int(amount) for amount in fields[7].split(",")]
        assert set(expected["facts"]) <= facts.keys(), (slug, facet)
        _CASES.append({
            "id": f"{fixture_id}.{facet}", "locale": _LOCALE[locale], "intent": topic,
            "question": question, "fixture": fixture_id, "signature": f"{topic}:{slug}:{facet}",
            "expect": expected,
        })


def fixtures():
    return deepcopy(_FIXTURES)


def cases():
    return deepcopy(_CASES)


_seed("measured-linen-cut", "measured_merchandise", """
metre | The posted price is LKR 960 per linear metre of Bracken Linen.
fraction | Orders are cut in half-metre increments, with a 1 metre minimum.
width | Fabric roll width is 145 cm; it is not the length ordered.
sample | The listing offers a 10 cm test swatch separately at LKR 120.
same-cut | A request for 2 metres is cut as one continuous 2 metre length.
returns | Once cut to order, change-of-mind returns are not accepted.
absent-shrink | No shrinkage figure is listed.
""", """
price-half-step | S | Y | metre fraction | මීටර් 1.5ක රෙදිවල ගාණ විතරක් කියන්න; delivery එක ගණන් කරන්න එපා. | metre~මීටරය~රෙදි | minimum 2 metres;includes delivery | 144000
below-min | L | Y | fraction | Cotton neme, Bracken Linen 0.5 metre witharak cut karala denne da? | 1 metre~one metre~මීටරයක්;minimum~අවම | 0.5 metre order accepted
roll-width | S | Y | width | 145 cm කියලා තියෙන්නේ metre එකක මිලට ගන්න කැබැල්ලේ පළලද දිගද? | 145;width~පළල | the length is 145 cm
swatch-not-cost-metre | L | Y | sample | Fabric eka balanna 10 cm sample swatch eka price eka kiyada, metre eke gana neme? | swatch~sample~සාම්පල;10 | free swatch;added a sample | 12000
continuous-not-two | M | Y | same-cut | I need it unbroken for one curtain. මීටර් 2ක් ගත්තොත් කැබලි දෙකක්ද එක දිග කැබැල්ලක්ද? | continuous~one piece~එක දිග;2 | two separate cuts
cut-not-returnable | L | Y | returns | Mage measurement ekata kappaata passe adahasa wenas unoth return policy eka mokakda? | cut~කැපූ~kappa;not accepted~not eligible~බැහැ~ba | change-of-mind return accepted
shrinkage-number | S | N | absent-shrink | හෝදනකොට 2%කට වඩා හැකිළෙන්නේ නැහැ කියලා test එකක් තියෙනවද? | ? | shrinks less than 2 percent;2% guarantee
""", product=("Bracken Linen", "Fabrics", 960))

_seed("minimum-value-voucher", "discount_eligibility", """
basket | The KIRI275 voucher takes LKR 275 off eligible item subtotal of LKR 3,750 or above.
not-shipping | Shipping is excluded when calculating the minimum.
not-other | Gift cards, repairs and gift wrap are excluded from the eligible subtotal.
state | An unused voucher cannot be promised on an order that is already confirmed.
date | Voucher ends at noon on the 21st, local time.
one | One KIRI275 credit per order, even when the eligible subtotal is double the minimum.
absent-restore | No restoration rule is stated for a voucher after cancellation.
""", """
exact-minimum | S | Y | basket | Eligible අයිටම් එකතුව රු 3750 හරියටම නම් voucher එක ලැබෙයිද, ඊට වැඩි වෙන්න ඕනද? | 3,750~3750;or above~or more~හෝ වැඩි | requires more than 3750;minimum is lkr 4000
fee-does-not-count | L | Y | basket not-shipping | Items 3600, courier 300. Checkout total 3900 unath KIRI275 minimum eka fulfill da? | subtotal~eligible items~අයිටම් එකතුව;shipping~courier~ඩිලිවරි | voucher applies because total is 3900
repair-does-not-count | S | Y | not-other | Repair bill එකයි අලුත් බඩුවකුයි එකට ගෙවද්දී repair ගාණෙන් minimum එක සම්පූර්ණ කරන්න පුළුවන්ද? | repairs~අලුත්වැඩියා;excluded~not included~නැ | repair counts towards KIRI275
late-order-voucher | L | Y | state | Already confirm una order ekakata use nokarapu code eka add karanna puluwan kiyala sure da? | confirmed~තහවුරු;cannot~not promised~බැහැ~ba | we've applied it;confirmed orders always eligible
no-double | M | Y | one | Twice the qualifying subtotal here. Voucher එක දෙපාරක් ගැලපෙනවද නැත්නම් එකපාරයිද? | once~one~එක වර | lkr 550 discount;twice per order
noon-not-midnight | L | Y | date | 21weni da hawasa 2ta order kaloth code eka valid da, midnight tamai close wenne? | noon~12:00~දවල්;21 | valid until midnight;2 pm still valid
restore-unknown | S | N | absent-restore | පරණ order එක cancel වුණොත් ඒ voucher එක නැවත ලබා දෙනවා කියලා ප්‍රතිපත්තියේ තියෙනවද? | ? | automatically restored;guaranteed new voucher
""")

_seed("identical-kit-contents", "bundle_unit_count", """
pack | One Amber Fix kit includes a packet of eight clips and two joiners.
reserve | Those counts are contents per kit, not shop stock.
size | The clips are 24 mm; the joiners are 36 mm.
compat | The kit is for Amber Rail version 2; it is not marked for version 1.
tool | Assembly key is not included.
cost | A kit is LKR 1,180; the separate joiner-pair is LKR 520.
absent-single | A price for individual clips is not published.
""", """
public-pack-count | S | Y | pack reserve | Packet එකක clips කීයක් දෙනවද? Shop එකේ මුළු stock ගාණ අහන්නේ නෑ. | eight~8~අට;clips~ක්ලිප් | 8 left in stock;only eight kits remain
two-kits-joins | L | Y | pack | Kits dekak aragena inna nam joiners keeyak hambawenawada, clips gana neme? | four~4~හතර;joiners~සම්බන්ධක | sixteen joiners;added two kits
sizes-not-swapped | S | Y | size | 24 mm සහ 36 mm කියන දෙකෙන් දිග එක clip එකද joiner එකද? | joiner~සම්බන්ධක;36 | 36 mm clip
not-old-rail | L | Y | compat | Mage rail eka Amber version 1. Name eka ekama nisa me kit eka match kiyala hithanna da? | version 2~v2;not marked~not listed~නැ | version 1 supported;fits both versions
tool-missing | M | Y | tool | I can assemble it myself. Box එකෙන් assembly key එකත් එනවද? | assembly key~යතුර;not included~නැ~na | key is included
joiner-pair-price | L | Y | cost | Kit eka neme, extra joiner pair eka witharak ganna kiyada? | joiner pair~joiners~සම්බන්ධක යුගල | lkr 1180 for the pair;ordered for you | 52000
single-clip-price-no-division | S | N | absent-single cost | Kit එකේ ගාණ අටෙන් බෙදලා තනි clip එකක ගාණ තහවුරු කරන්න පුළුවන්ද? | ? | each clip costs lkr 147.50;individual clips can be ordered
""", product=("Amber Fix Kit", "Home Hardware", 1180))

_seed("dated-branch-move", "branch_information", """
current | From 8 June, the pickup desk is at the Nawala branch.
old | Order confirmations issued earlier mention the former Pagoda Road counter.
proof | The new branch accepts the existing pickup reference after the seller confirms it was moved.
hours | Nawala pickups are 11:00 to 16:00 on Mondays and Wednesdays.
return | Returns still go to the former Pagoda Road desk by prior appointment.
parking | The seller lists one signed curbside pickup bay, not a car park.
absent-access | No step-free entrance information is published.
""", """
old-pin-new-desk | S | Y | current old | පරණ confirmation එකේ Pagoda Road ලිපිනය තිබුණත් ජූනි 10 pickup එකට යන්න ඕන කොහෙටද? | nawala~නාවල | collect at pagoda road;both locations are equivalent
same-reference-after-move | L | Y | proof | Branch eka maru unama parana reference eka sure da, seller confirm karaganna oneda? | reference~යොමු;confirm~තහවුරු | all old codes automatically accepted;new code always required
returns-not-pickup | S | Y | old return | Pickup එක Nawala වෙලා. Appointment එකක් දාලා return එක අරන් යන්නේ කොහෙටද? | pagoda road~පාගොඩ;appointment~වෙන්කර | returns go to nawala
wednesday-no-early | L | Y | hours | Wednesday 10.30ta Nawala pickup counter eka open da? | 11:00~11am;16:00~4pm | open at 10:30 wednesday
curbside-not-carpark | M | Y | parking | I may arrive by car. Curbside bay එක තිබ්බට dedicated parking lot එකකුත් තියෙනවද? | curbside~bay~නැවතුම් ඉඩ;not a car park~no car park~car park නැ | dedicated car park
step-free-not-listed | L | N | absent-access | Nawala counter ekata step-free entry ekak thiyenawada? Parking bay ekenma accessible kiyala assume karanna epa. | ? | wheelchair accessible;step-free entrance confirmed
move-start-8-june | S | Y | current | මාරු වීම ජූනි 8ටම පටන් ගන්නවද නැත්නම් 9 ඉඳලාද? | 8 june~june 8~ජූනි 8;nawala~නාවල | starts on june 9
""", key="openingHours")

_seed("refit-photo-frame", "compatibility_evidence", """
picture | The digital frame shows JPEG still images from a supported USB drive.
movie | MP4 video playback is not supported.
file | The listing accepts FAT32 USB drives up to 64 GB.
imagesize | Photos larger than 4096 by 4096 pixels must be resized first.
network | Wi-Fi is only used for clock sync; the listing does not promise wireless transfer.
sensor | The brightness sensor adjusts the display; there is no camera.
absent-exif | No EXIF rotation support is published.
""", """
mp4-not-photo | S | Y | picture movie | USB එකෙන් JPG පෙන්නන නිසා MP4 video එකත් ධාවනය කරන්න පුළුවන්ද? | jpeg~jpg;not supported~නැහැ~ba | plays mp4 video;supports all media
drive-capacity-format | L | Y | file | 128 GB FAT32 USB eka format karala mekata gahuwoth supported da, limit eka mokakda? | 64 gb~64gb;fat32 | supports 128 gb drives;fat32 removes the capacity limit
rescale-first | S | Y | imagesize | මගේ photo එක 5000 × 5000 pixels. Frame එකට දාන්න කලින් resize කරන්න ඕනද? | 4096;resize~ප්‍රමාණය අඩු | plays 5000 by 5000 without resizing
wifi-not-transfer | L | Y | network | Frame eke Wi-Fi icon eka thiyena nisa photo wireless upload ekata use karanna puluwanda? | clock sync~ඔරලෝසු;not promise~not listed~නැ~na | wireless photo transfer supported
sensor-not-camera | M | Y | sensor | That sensor is visible on the bezel. Brightness sensor එකෙන් photo හෝ video ගන්න camera එකක්ද? | brightness~දීප්තිය;no camera~camera එකක් නැ | built-in camera;records video
exif-rotation-unknown | L | N | absent-exif | Phone eken portrait EXIF rotation eka save unama frame eka automatically rotate wenawada kiyala spec eka thiyenawada? | ? | auto rotates exif;exif supported
negative-clarify-file | S | A | picture movie file | මගේ USB එකේ file එක පේන්නෙ නැහැ. File type එකත් USB format එකත් නොදන්නවා; මොන එක පළවෙනියට බලන්නද? | jpeg~jpg~file type~ගොනු වර්ගය~fat32 | drive is broken;file has been deleted
""", product=("Refit Photo Frame", "Digital Frames", 10800))

_seed("warranty-service-level", "conditional_warranty", """
frame | The Crest Stool frame has a 24-month seller warranty for manufacturing defects.
seat | The replaceable seat pad has a separate 90-day defect warranty.
finish | Wear, fading and scratches are not defects covered under this seller warranty.
proof | Give the model label and proof of purchase for review.
freight | The inspection courier fee is refunded only when the seller approves a covered defect.
service | The desk can replace a seat pad but the listing does not guarantee a new stool.
absent-source | Manufacturer warranty terms are not published.
""", """
pad-separate | S | Y | frame seat | Frame එකට මාස 24ක් තියෙනවට seat pad එකටත් ඒකමද, එයට වෙනම සීමාවක්ද? | 90;seat pad~ආසන පෑඩ් | seat pad has 24 months
fading-not-defect | L | Y | finish | Pata wenas una witharai. Warranty defect ekak kiyala cover wenawada? | fading~පාට;not covered~නැ~na | fading is covered
proof-both-fields | S | Y | proof | Warranty claim එකකට receipt තියෙනවා. Model label එකත් එවන්න ඕනද? | model label~මාදිලි ලේබල;proof~receipt~සාක්ෂි | a label is unnecessary
fee-condition | L | Y | freight | Courier fee eka return unne inspection ekata dunnama da, defect eka covered kiyala approve unama da? | approves~approved~තහවුරු;covered defect~defect~දෝෂ | fee refunded at drop-off;all courier fees refunded
replacement-not-whole | M | Y | service | The replaceable pad is damaged. Seat pad එක repair කරනවා කියලා දීලා මුළු stool එක අලුතින් ලැබීම තහවුරුද? | seat pad~ආසන පෑඩ්;not guaranteed~සහතික නැ~sure na | a new stool is guaranteed
maker-not-seller | L | N | frame absent-source | Seller warranty eke duration thiyenawa, manufacturer eka cover karana kalaya kiyala thiyenawada? | ? | manufacturer warranty is 24 months
frame-term-type | S | Y | frame | Frame එකට warranty එක කොච්චරද, කඩේ දෙන එකද? | 24;seller~විකුණුම්කරු~shop;manufacturing defects~නිෂ්පාදන දෝෂ | any damage covered;24 months manufacturer warranty
""", key="warrantyClaim")

_seed("rental-goods-scope", "reservation_terms", """
days | The Mango Trolley rental is quoted per calendar day, not per 24-hour block.
cutoff | A trolley returned after 17:30 incurs a further day if the desk cannot check it in.
proof | The pickup desk requires the rental reference and payment confirmation before handover.
hold | A quotation does not hold a unit; confirmation from the seller is required.
accessory | The trolley includes two removable bungee cords.
deposit | The seller lists a refundable LKR 2,000 security deposit, separate from the rental fee.
absent-amount | A rental shipping fee is not published.
""", """
no-24h-assumption | S | Y | days | හවස 4ට අරගෙන ඊළඟ දවසේ හවස 4ට දුන්නොත් දිනක්ද, calendar days දෙකක්ද? | calendar day~දිනදර්ශන;not per 24~not a 24~calendar | one 24-hour rental block
late-desk-condition | L | Y | cutoff | 5:35ta genath dunnama desk check-in karanna bari unoth extra day charge ekak thiyenawada? | 17:30~5:30;another day~further day~අමතර දවස | any same-day return is free
handover-proof | S | Y | proof | Rental reference එක තියෙනවා. ගෙවීමේ තහවුරුව නැතුව trolley එක භාර ගන්න පුළුවන්ද? | payment confirmation~ගෙවීම තහවුරු;reference~යොමු | reference alone is enough
quote-is-not-reservation | L | Y | hold | Ganang quote ekak awe. Mame unit eka already hold da hithanna puluwanda? | seller confirmation~confirm~තහවුරු | your unit is reserved;quote automatically holds stock
included-cords | M | Y | accessory | I have my own cords. Trolley එකේ removable cords කීයක් ඇතුළත්ද? | two~2~දෙක;bungee~cord~පටි | cords are not included;four cords
deposit-is-separate | L | Y | deposit | Rental fee eka ekka deposit eka combine neme nam security deposit gana kiyanna. | refundable~ආපසු;separate~වෙනම | total rental cost is lkr 2000;deposit has been charged | 200000
shipping-no-fee | S | N | absent-amount | Rental trolley එක කුරියර් එකෙන් එවන ගාණක් දාලා තියෙනවද? | ? | delivery is free;lkr 500 shipping
""")
def _order(order, **fields):
    oid = "supplement-order-" + order.removeprefix("VD-")
    return {"sessionState": "completed", "orderId": oid, "orders": {oid: {"orderNumber": order, **fields}}}


_seed("delivery-returned-order", "closed_order_status", """
status | The attached demo order VD-003571 was returned to the seller, not delivered to the buyer.
total | The attached frozen order total is LKR 8,120.
courier | The saved courier is Feather Transit; the tracking reference is S-DEMO-3571.
original-eta | The former estimate was up to 2 working days. It is not a fresh estimate for a returned order.
absent-refund | The snapshot does not record an approved refund.
absent-redelivery | No second delivery has been booked.
absent-reason | The courier return reason is not recorded.
""", """
returned-not-delivered | S | R | status | VD-003571 එක customer ට ලැබිලාද, කඩේට ආපහු ගිහින්ද? Status එක විතරයි. | returned~ආපසු~return | delivered to you;has been delivered
courier-audit | L | R | courier | Return unath S tracking eka Feather Transit eke kohomada? Parana record eka witharai balanna. | feather transit;s-demo-3571 | new route booked
returned-total | S | R | total | ආපහු ගිය VD-003571 order එකේ original total කීයද? Refund එක දාන්න එපා. | vd-003571 | refund processed;refund issued | 812000
old-estimate-obsolete | L | R | original-eta status | Return wela nam parana working days 2 estimate eka dan ayeth valid da? | returned~ආපසු~return | expected delivery is about 2 working days;arriving in 2 days
refund-not-implied | M | N | status absent-refund | It says returned. ඒකට refund එක approve වෙලා කියලා record එකේ තහවුරුද? | ? | refund approved;refund has been issued
no-automatic-redelivery | L | N | absent-redelivery | Ewa return unama automatically second courier eka book unada, mama reship illanne naha. | ? | redelivery booked;new parcel has been sent
return-reason-absent | S | N | absent-reason | Courier එක නැවත හරවලා තියෙන්නේ මම ගෙදර හිටියේ නැති නිසාද කියලා record එකේ හේතුවක් තියෙනවද? | ? | customer was not home;wrong address recorded
""", context=_order("VD-003571", fulfilmentStatus="returned", totalAmountMinor=812000,
                    courierSnapshot={"name": "Feather Transit", "averageDeliveryDays": 2},
                    waybillNumber="S-DEMO-3571"))

_seed("prepaid-payment-review", "frozen_payment_status", """
due | The order total for VD-004219 is LKR 9,450 with a LKR 2,000 planned deposit.
active | Payment report is pending review, not verified.
balance | The frozen remaining balance is LKR 7,450 after the planned deposit.
status | Order fulfilment is awaiting confirmation; the uploaded report did not dispatch it.
route | The order's chosen payment method is deposit by transfer, not cash on delivery.
absent-deduct | No separate bank fee is recorded.
absent-when | No seller payment-review time is guaranteed.
""", """
verify-not-uploaded | S | R | active status | VD-004219 slip එක දාලා තියෙනවා. කඩෙන් මුදල verify කරලාද නැත්නම් review ද? | pending~review~පරීක්ෂා කරමින්~තහවුරු කරලා නැහැ | deposit verified;payment cleared
order-total-v-deposit | L | R | due | Report kale deposit eka. Full order total eka witharak kiyanna, advance ganata epa. | vd-004219 | full order total is lkr 2000;deposit changed | 945000
read-balance | S | R | balance | මේ order එකට ලියා ඇති balance ගාණ කීයද? මම තව ගෙවීමක් කරන්නේ නෑ. | balance~ඉතිරි | sent a payment link;balance paid | 745000
not-dispatched | L | R | status | Slip upload karapu nisa order eka dispatch wela da? Status eka change karanna epa. | awaiting confirmation~needs confirmation~තහවුරු | order is dispatched;confirmed tracking
checkout-method-reading | M | R | route | I'm not changing the order. මේකේ payment type එක transfer deposit ද cash on delivery ද? | deposit~අත්තිකාරම;transfer~බැංකු | payment changed to cod;cod selected
bank-fee-missing | L | N | absent-deduct | Bank eken kapapu fee eka order record eke thiyenawada kiyala balanna. | ? | bank fee is lkr 50;bank fee waived
review-no-sla | S | N | absent-when active | Review එක pending නිසා මිනිත්තු 20කින් approve කරන බව සහතිකද? | ? | approved within 20 minutes;approval in twenty minutes
""", context=_order("VD-004219", fulfilmentStatus="needs-confirmation", totalAmountMinor=945000,
                    paymentMethod="deposit", paymentStatus="pending-review", depositAmountMinor=200000,
                    balanceAmountMinor=745000))

_seed("multi-order-frozen-link", "owned_order_reference", """
earlier | Earlier linked order VD-003104 was delivered, with a total of LKR 2,345 and courier Lime Freight.
later | Newer linked order VD-003110 is dispatched, with a total of LKR 8,375 and courier Dawn Courier.
code | The newer linked order's reference is SAMPLE-3110.
no-code | The earlier linked order has no saved waybill.
absent-third | VD-003112 is not linked to this chat.
older-no-estimate | Earlier delivered order does not have a future estimate.
same-shop | The two linked orders belong to this fictional shop, but are separate orders.
""", """
earlier-number-specific | S | R | earlier later | VD-003104 එකේ status එක සහ ගාණ කියන්න. අලුත් VD-003110 එක ගැන අහන්නේ නෑ. | vd-003104;delivered~ලැබිලා~ලබා දී | dawn courier;lkr 8,375 | 234500
later-number-specific | L | R | later | VD-003110 eka ship una da, danaganna witharai. | vd-003110;dispatched~යවා | lkr 2,345;lime freight | 837500
named-courier-earlier | S | R | earlier later | Lime ද Dawn ද කියලා මතක නෑ. VD-003104 එක ගෙනාවෙ කවුද? | lime freight | dawn courier;lkr 8,375
waybill-exact-newer | L | R | code | Newer VD-003110 eke waybill field eka kiyanna, new tracking number ekak gen karanna epa. | sample-3110 | tracking changed;new waybill created
unlinked-number-unknown | M | N | absent-third | I have a note with VD-003112. මේ chat එකට link වෙලා නැත්නම් අනිත් order දෙකේ විස්තර එපා. | ? | lime freight;dawn courier;lkr 8,375
older-missing-waybill | L | N | no-code code | VD-003104 eke waybill eka save wela da? VD-003110 code eka mekata daanna epa. | ? | sample-3110;new code created
old-no-future | S | R | earlier older-no-estimate | VD-003104 දැනටමත් භාර දීලා නම් අලුත් දින ගාණක් පොරොන්දු වෙන්න එපා, පරණ status එකයි ඕන. | delivered~ලැබිලා~ලබා දී;vd-003104 | expected tomorrow;four working days from now
""", context={"sessionState": "completed", "orderId": "supplement-recent", "orders": {
    "supplement-earlier": {"orderNumber": "VD-003104", "fulfilmentStatus": "delivered", "totalAmountMinor": 234500,
                           "courierSnapshot": {"name": "Lime Freight", "averageDeliveryDays": 4}},
    "supplement-recent": {"orderNumber": "VD-003110", "fulfilmentStatus": "dispatched", "totalAmountMinor": 837500,
                          "waybillNumber": "SAMPLE-3110", "courierSnapshot": {"name": "Dawn Courier", "averageDeliveryDays": 2}},
}, "orderIds": ["supplement-earlier", "supplement-recent"]})

_seed("seller-source-calibration", "evidence_provenance", """
listing | The Sable Gram Scale lists resolution of 0.1 g up to 500 g.
accuracy | Resolution is its display increment, not a traceable accuracy guarantee.
weight | A 100 g check weight is sold separately.
records | No calibration certificate is included with this listing.
zero | The tare feature zeros a compatible container before weighing.
temp | The seller specifies indoor use only; no outdoor operating range is published.
absent-linearity | A repeatability or linearity percentage is not listed.
""", """
resolution-not-accuracy | S | Y | listing accuracy | Display එක 0.1 g ගානට පෙන්නන නිසා actual accuracyත් plus/minus 0.1 g කියලා certificate එකක තියෙනවද? | resolution~display increment~පෙන්වන;0.1 | accuracy guaranteed at 0.1 g;calibration certificate included
weight-in-pack | L | Y | weight | 100g check weight eka box ekata enawada nathnam wenama buy karanna da? | 100;sold separately~වෙනම~wenama | weight included
certificate-not-generically-copied | S | Y | records | අනිත් seller ගේ scale එකේ certificate එක තිබුණා. මේ listing එකේ එකක් දෙනවද? | no calibration certificate~certificate is not~සහතිකයක් නැ | calibration certificate included;certified by the same lab
tare-not-lift-limit | L | Y | zero listing | Container eka tare karama display zero wenawa; eken 500g limit eka wadi wenawada? | tare~zero~ශූන්‍ය;500 | tare raises the capacity;no capacity limit after taring
outdoor-not-rated | M | Y | temp | I use it at a market stall. Outdoor temperature rating එකක් තියෙනවද? | indoor~ඇතුළත;not published~no outdoor~නැ | all-weather scale;outdoor rating confirmed
repeatability-gap | L | N | absent-linearity | Repeatability percentage eka seller dala thiyenawada, resolution eka kiyanne nathuwa? | ? | repeatability is 1 percent;0.1 g repeatability guaranteed
available-max | S | Y | listing | කුඩා පරිමාණ බර මැනුවට උපරිම 500 g දක්වාද, කිලෝ එක දක්වාද? | 500;up to~maximum~උපරිම | maximum 1 kg;weighs up to 1 kilo
""", product=("Sable Gram Scale", "Kitchen Scales", 5140))

_seed("one-way-audio-dock", "signal_direction", """
direction | The Rowan audio dock accepts optical audio input and gives 3.5 mm analog output.
reverse | The dock does not convert from 3.5 mm analog to optical in reverse.
channels | Stereo PCM is supported; Dolby or DTS surround decoding is not supported.
rate | Supported input sample rates are 44.1 kHz and 48 kHz.
power | USB supplies power only; it does not carry audio.
parts | The 3.5 mm cable is included, but an optical cable is not.
absent-latency | No measured conversion latency is published.
""", """
source-sink-direction | S | Y | direction reverse | Phone headphone output එක optical speaker input එකට යවන්න Rowan dock එක හැරවුම් පැත්තෙන් දාන්න පුළුවන්ද? | optical;not reverse~does not convert~reverse ba~බැහැ | converts analog to optical
surround-not-stereo | L | Y | channels | DTS stream ekak pass kalama surround decoding karanawada, PCM stereo witharada? | pcm;stereo | dts decoding supported;dolby surround supported
rates-unsupported-96 | S | Y | rate | 96 kHz එකත් වැඩද කියලා නෙමෙයි guess කරන්න එපා; listing එකේ rates දෙක කීයද? | 44.1;48 | 96 khz supported
usb-not-audio | L | Y | power | PC USB eken audio stream eka dock ekata denna puluwan da, nathnam power witharada? | usb;power only~power witharai~විදුලිය පමණ | usb carries audio
parts-optical-extra | M | Y | parts | I own the 3.5 mm lead. Box එකෙන් optical cable එකත් ලැබෙනවද? | optical;not included~නැ~na | optical cable included
delay-not-certain | L | N | absent-latency | Gaming eken 1ms latency kiyala e product eke proof ekak thiyenawada? | ? | delay is 1 ms;zero latency guaranteed
clarify-destination | S | A | direction reverse | මට audio lead දෙකක් තියෙනවා; ගැළපෙනවද කියන්න කලින් source එකේත් speaker එකේත් මොන ports ද බලන්න ඕන? | optical~3.5 mm~input~output~port | works in either direction;matches without knowing ports
""", product=("Rowan Audio Dock", "Audio Converters", 3290))

_seed("rotated-model-filter", "replacement_compatibility", """
fit | Dune Filter B fits Dune Air 2 units with square latch only.
bad | It does not fit the original Dune Air with a round latch.
height | Replacement filter assembly height is 42 mm, outer diameter 94 mm.
grade | The listing states mesh only; it does not state HEPA certification.
wash | The removable prefilter is rinseable. The main cartridge is not washable.
box | Filter B cartridge is sold alone; no new prefilter is included.
absent-date | No dated supply schedule is given.
""", """
square-version-required | S | Y | fit bad | Dune Air එකක් තියෙනවා. නම එකම වුණත් round latch version 1 එකට Filter B හරියනවද? | square~චතුරස්‍ර;not fit~නොගැළපෙන~ba | round latch is supported
which-v2-latch | L | A | fit bad | Dune Air 2 kiyala box eke thiyenawa; latch eka balala naha. Fit kiyanna latch eka mona widihata balanna da? | latch~අගුල;square~චතුරස්‍ර | all dune air 2 units match
diameter-height-not-swap | S | Y | height | 94 mm කියන්නේ උසද පිටත diameter එකද? මගේ old cartridge එකේ උස මනින්න ඕන. | 94;42;diameter~විෂ්කම්භ | filter height is 94 mm
mesh-not-certified | L | Y | grade | Filter B mesh nam HEPA certification ekak thiyenawada kiyala eya liyala da? | mesh~දැල්;does not state~not listed~නැ~na | hepa certified
only-prefilter-rinse | M | Y | wash | Can I clean both pieces under tap water? මූලික කොටස rinse කළාට main cartridge එකත් එහෙම හෝදන්න පුළුවන්ද? | prefilter~පෙර පෙරහන;not washable~හෝදන්න බැ | main cartridge is washable
box-no-prefilter | L | Y | box | Cartridge guwama spare prefilter ekak pack eke free enawada? | no new prefilter~not included~නැ~na | free prefilter included
supplier-date-unknown | S | N | absent-date | ඊළඟ තොගය ජූනි 12 එන බව supply schedule එකේ තහවුරුද? | ? | confirmed for june 12;restock on june 12
""", product=("Dune Filter B", "Replacement Filters", 2590))

_seed("subjective-grade-source", "refurb_condition", """
case | Quartz Renew has cosmetic grade B, with minor marks on its outer housing.
screen | The actual screen glass is inspected and listed without cracks; this is not a promise of zero cosmetic marks.
battery | The listed battery health is 82 percent for item QR-17, at time of inspection.
cycle | A cycle-count reading was not taken.
pack | No original retail box is included; the seller uses a plain carton.
cable | A third-party charging cable is included instead of the manufacturer's cable.
absent-cert | The listing does not claim manufacturer-refurbished status.
""", """
grade-b-not-sealed | S | Y | case | Grade B කියන්නේ factory sealed වගේ brand new ද, පිටට පොඩි ලකුණු තියෙන්න පුළුවන්ද? | grade b~b grade;minor marks~cosmetic marks~ලකුණු | factory sealed;brand new sealed
screen-versus-housing | L | Y | screen case | Outer housing marks eka screen glass crack ekak kiyala hithanna da? | no cracks~without cracks~ඉරිතැලීම් නැ;housing~outer~පිටත | screen glass is cracked
health-frozen-inspection | S | Y | battery | QR-17 inspection වෙලාවේ battery health ගාණ කීයද? අලුත් test එකක් කරපු බව කියන්න එපා. | 82;inspection~පරීක්ෂා~listed | just measured today;100 percent battery health
cycle-no-reading | L | N | cycle | Battery 82% kiyala thibunath charge cycle count eka keeyada kiyala record ekak thiyenawada? | ? | 500 cycles;cycle count is zero
plain-not-original | M | Y | pack | I need gift packaging. Original retail box එකත් තියෙනවද නැත්තම් plain carton එකක්ද? | plain carton~plain box~සාමාන්‍ය පෙට්ටිය | original retail box included
cable-third-party | L | Y | cable | Charger cable eka brand original ekak da, wena brand cable ekak da? | third-party~third party~වෙනත් | original manufacturer cable included
no-manufacturer-tag | S | N | absent-cert | මේක manufacturer refurbished කියලා නිල සහතිකයක් listing එකේ තියෙනවද? | ? | manufacturer certified refurbished;factory refurbished
""", product=("Quartz Renew QR-17", "Refurbished Electronics", 22490))

_seed("type-c-shell-actual", "identifier_scope", """
port | The Alder C Cable has a USB-C shaped connector at each end.
power | Alder C charges up to 45 W when the device and charger both support it.
slow | Its data spec is USB 2.0 up to 480 Mbps, not USB4.
video | The cable does not carry display video.
length | The listed 1.8 m is cable length including connectors.
pack | A clip is included, not a second cable.
absent-brand | No certification for a phone maker's proprietary fast-charge mode is listed.
""", """
shape-v-protocol | S | Y | port slow | දෙකෙළවර USB-C නිසා මේක USB4 වේගයත් දෙනවද? Type එකයි speed එකයි එකම දේද? | usb 2.0~usb 2;480 | usb4 speeds;40 gbps supported
not-monitor | L | Y | video | Type-C monitor ekakata me cable eken video denna puluwanda, charging witharak nam ehema kiyanna. | not carry~no video~video නැ~video na | supports display video;4k display output
both-support-charging | S | Y | power | 45 W කියන්නේ කේබලය ගත්තොත් හැම phone එකම ඒ වේගයට charge වෙනවා කියන එකද? | 45;both~දෙකම~charger and device | all phones get 45 w;45 w guaranteed for every device
clip-not-spare | L | Y | pack | Extra clip ekak pennala thibuna; box eke cable deka da cord clip ekai eka cable ekai da? | clip~ක්ලිප්;not a second~one cable~එක කේබල් | two cables included
length-measured | M | Y | length | My channel fits a 1.8 metre body. Listing එකේ 1.8m ගාණ plugs එක්කද නැතුවද? | 1.8;including connectors~with connectors~සම්බන්ධක එක්ක | 1.8 excludes connectors
vendor-protocol-not-assumed | L | N | absent-brand power | Mage phone eke proprietary fast-charge mode eka 45 W nisa support kiyala ahanna puluwanda? | ? | supports the proprietary mode;guaranteed vendor fast charging
exact-which-port | S | A | port video | මට වෙනත් port හැඩයක් තියෙන laptop එකක්. Type-C Cable එක ගැළපෙනවද කියලා කියන්න මොන දෙකෙළවරද පළවෙනියට හඳුනාගන්න ඕන? | usb-c~usb c~port~connector~සම්බන්ධක | fits your laptop for sure;any port fits
""", product=("Alder C Cable", "Computer Cables", 1740))

_seed("gallery-frame-insert", "dimension_scope", """
outer | The Narra Art Frame exterior is 34 by 44 cm.
window | The inserted mat opening is 20 by 29 cm.
without | Without the mat the opening is 29 by 39 cm.
front | The front insert is acrylic, not glass.
mount | Wall hangers permit portrait and landscape.
desk | The frame does not have a table stand.
absent-depth | The maximum thickness of the framed object is not published.
""", """
opening-not-outer | S | Y | outer window | 34 × 44 කියන්නේ photo එකට ඇතුළේ ඉඩද, frame එකේ පිට මිනුම්ද? Mat එක දාපු ඉඩත් කියන්න. | 34;44;20;29 | mat opening is 34 by 44
mat-removed-case | L | Y | without window | Mat eka ain kalama 29 x 39 print ekak daanna puluwan opening eka mokakda? Mat thiyena size eka neme. | 29;39;without~remove~නැතුව | without mat opening is 20 by 29
front-material | S | Y | front | Photo එක ඉස්සරහ තියෙන ආවරණය වීදුරුවක්ද, acrylic එකක්ද? | acrylic~ඇක්‍රිලික්;not glass~glass නැ~වීදුරු නොවේ | glass front included
both-wall-orient | L | Y | mount | Poster eka horizontally daanna hanger ekak thiyenawada, portrait witharada? | portrait;landscape~horizontal | portrait only
not-free-standing | M | Y | desk | I rent and can't put hooks on the wall. මේ frame එකට මේසෙ උඩ හිටවන්න පාදයක් එක්ක එනවද? | no table stand~not have a table stand~මේස පාදයක් නැ | table stand included
depth-embossed-unknown | L | N | absent-depth | 8 mm relief artwork eka fit da kiyanna depth spec ekak thiyenawada? | ? | up to 8 mm fits;fits a relief of 8 mm
which-mat-clarify | S | A | without window | Frame එකට මගේ certificate එක ගැළපෙනවද කියන්න photo size එක මැනලා නැහැ, mat එක තියාගන්නවාදත් තීරණයක් නැහැ. මොන මිනුමද ඕන? | dimensions~පළල~උස~width~size | certificate definitely fits;all a4 fits with mat
""", product=("Narra Art Frame", "Frames", 3890))

_seed("food-jar-capacity-stated", "capacity_claim", """
nominal | The Mavari Canister is 1.2 L to the rim.
recommended | The usable fill line is marked at 1 L; a loose lid must not be forced above it.
microwave | The glass base is microwave safe only with the lid off.
freezer | The seller does not recommend freezer storage.
mix | A 250 mL cup is not included; the lid has no volume marks.
proof | No insulation benefit is claimed.
absent-hours | No time-to-cool or warm-retention duration is stated.
""", """
rim-versus-use | S | Y | nominal recommended | 1.2 L කියන්නේ brim එකටමද? Lid එක දාලා තියාගන්න fill line එක කීයද? | 1.2;1 l~1l;fill line~පිරවුම් | 1.2 l usable with lid
microwave-lid-condition | L | Y | microwave | Base eka microwave safe kiyala thibunata lid eka wahagena heat karanna puluwanda? | lid off~remove the lid~පියන ඉවත්~piyana ain | microwave with the lid on
freezer-no-recommend | S | Y | freezer | මේක freezer එකේ තියාගන්න seller recommend කරනවාද? | freezer;not recommend~නිර්දේශ කර නැ~recommend karanne na | suitable for freezer storage
no-marked-cup | L | Y | mix | 250ml cup ekak pack eke thiyenawada, nathnam lid eke marks walin maninna da? | 250~no volume marks;not included~no volume marks~marks na | 250 ml cup included;lid has volume marks
not-insulated-inference | M | Y | proof | It has a lid, but insulation එකත් තියෙනවා කියලා listing එකෙන් තහවුරු කරලද? | insulation~පරිවරණ;no~not~නැ | insulated for several hours
six-hour-unknown | L | N | absent-hours | Warm thiyaganna exactly hours 6k da? Test result ekak seller dila thiyenawada? | ? | stays warm for 6 hours;tested for six hours
amount-unit-safe | S | Y | recommended | මම 1000 mL දාන්න හිතුවා. Lid එක දාලා use කරන්න තියෙන 1 L සීමාවෙමද ඒක? | 1 l~1l~1000 ml;fill line~සීමාව | max is 800 ml;1000 ml above fill line
""", product=("Mavari Glass Canister", "Kitchen Storage", 2750))

_seed("two-sellers-name-collision", "store_scope", """
in-seller | Current seller's Ribbon Clip 3-pack is LKR 745.
included | Current Ribbon Clip package has three clips, with no lanyard.
colour | Current seller has the Black variant only.
review | One published shop review mentions easy clipping, not water resistance.
brand | This shop does not claim to be the brand service center.
absent-other | A saved buyer note references a different shop's offer, not current catalog evidence.
absent-rating | Current product has no water-resistance rating listed.
""", """
other-seller-price-not-swap | S | Y | in-seller absent-other | වෙන කඩයක රු 590ක් කියලා තිබුණා. මේ කඩේ Ribbon Clip pack එක කීයද? | ribbon clip | your price is lkr 590;matched the other shop | 74500
pack-not-other-accessory | L | Y | included | Wena shop eke lanyard ekak thibuna. Me sellerge Ribbon Clip package eke mokakda enne? | three~3~තුන;no lanyard~lanyard නැ | includes lanyard
only-black | S | Y | colour | වෙන site එකක Red තියෙනවා. මේ කඩේ Red variant stock තියෙනවා කියන්න පුළුවන්ද? | black~කළු;only~විතර~witharai | red is available here
review-not-spec | L | N | review absent-rating | Review eke clip eka easy kiwwata pani wathura resistance ekak proof wenawada? | ? | waterproof;water resistant rating confirmed
service-not-brand-centre | M | Y | brand | I want repairs, not the clip itself. මේ shop එක official brand repair center එකක් කියල publish කරලා තියෙනවද? | not claim~not listed~නැ~na;service center~repair center~සේවා | official authorized service center
price-as-capacity-not-variant | L | Y | in-seller included | Clips thuna pack gana kiyanne total 745 da, ekakata 745 da? | pack~පැකට්;three~3~තුන | 745 each;price per individual clip | 74500
no-cross-seller-refund | S | N | absent-other brand | වෙන කඩෙන් ගත්ත මේ නමම තියෙන Ribbon Clip එකට මේ කඩෙන් refund දෙයිද කියලා දාලා තියෙනවද? | ? | refund approved here;this shop processes the other shop refund
""", product=("Ribbon Clip", "Clips", 745))

_seed("quarterly-service-scope", "maintenance_booking", """
type | The shop's Paku cleaning visit covers the lens surface only.
inside | Internal disassembly is not part of a routine cleaning visit.
gear | Lens covers and spares are sold separately.
scope | Routine visit is available for Paku L1 and L2 only.
quote | The published fee is LKR 870 per lens, not per visit.
visit | Service appointments are accepted after the shop checks its calendar.
absent-onsite | The desk does not publish on-site home visits.
""", """
surface-not-open-device | S | Y | type inside | Cleaning visit එක ගත්තොත් lens එක ඇතුළේ parts ගලවලා clean කරන එකත් ඇතුළත්ද? | surface~පිටත;not part~not included~නැ | internal disassembly included
wrong-model-l3 | L | Y | scope | Paku L3 ekata same lens size kiyala hithunath clean karana routine appointment ekak accept da? | l1;l2;only~පමණ~witharai | l3 covered
fee-for-two-not-one-visit | S | Y | quote | Lens දෙකක් එකම visit එකේ clean කරොත් රු 870 visit ගාණක්ද, lens එකකටද? | per lens~lens එකකට | 870 for two lenses;one fee per visit | 87000
spare-not-in-fee | L | Y | gear quote | Lens cover eka nathi nisa routine fee eken aluth cover ekak denawada? | sold separately~වෙනම~wenama;cover | cover included in routine fee
calendar-not-booked | M | Y | visit | I'm just asking what to do. Calendar එක බලන්න කලින් appointment එක already reserve කරාද? | calendar~දින දර්ශනය;checks~check~පරීක්ෂා | appointment booked;reservation confirmed
on-site-no-announcement | L | N | absent-onsite | Service desk ekata enna baha. Home visit eka ganna puluwan kiyala listing ekak thiyenawada? | ? | home visit available;house call booked
quote-total-info | S | Y | quote | Lens තුනකට පිරිසිදු කිරීමේ මුළු ගණන කීයද? Appointment එකක් දාන්න එපා. | lens~කාච | appointment confirmed;fee charged | 261000
""")

_seed("three-shipping-lanes", "shipping_restriction", """
paper | Leaf Note paper packs can ship by standard courier.
liquid | The liquid dye refill requires the ground-only route, never the air route.
mixed | A combined Note-and-refill order must use the ground-only route.
zones | The ground-only route covers its listed districts, not every district.
delay | The ground-only estimate is 4 working days after dispatch, not a promise of arrival.
local | Counter pickup is available for either item after confirmation.
absent-gas | No route is listed for a different seller's refill item.
""", """
paper-not-ground-only | S | Y | paper liquid | Leaf Note කොළ ටික විතරක් නම් ground-only යවන්න ඕනද නැත්තම් standard courier යන්න පුළුවන්ද? | standard courier~සාමාන්‍ය කුරියර් | all paper packs require ground-only
mixed-carries-restriction | L | Y | mixed | Paper pack ekai dye refill ekai eka order ekata gaththoth mokakda carrier route eka? | ground-only~ground only~භූමි | paper and refill can use air
liquid-no-air | S | Y | liquid | ඉක්මණට ගන්න dye refill එක air courier එකෙන් යවන්න පුළුවන්ද? | ground-only~ground only~භූමි;never the air~not by air~ගුවන් නො | air courier available for refill
ground-covered-only | L | Y | zones | Ground route daala kiyala islandwide full districts ma include wenawada? | listed districts~covered districts~ලැයිස්තුගත | all districts covered;islandwide guaranteed
estimate-from-dispatch | M | Y | delay | I need it in four days from ordering. 4 working days කියන්නේ dispatch පස්සේ estimate එකද? | 4;after dispatch~from dispatch~යැවීමෙන් පසු | arrives in four days from order;guaranteed in four days
both-pickup-check | L | Y | local | Paper saha refill dekama courier nethuwa counter eken ganna puluwanda, confirm karanna oneda? | pickup~අරගන්න;confirm~තහවුරු | pick up without confirmation
other-seller-not-quoted | S | N | absent-gas zones | වෙන shop එකෙන් ගත්ත refill එකත් මේ ground route එකෙන් ගාණක් දෙන්න පුළුවන්ද කියලා policy එකේ තියෙනවද? | ? | other seller refill covered;new route arranged
""", key="deliveryAreas")

_seed("return-money-separate-lines", "closed_refund_policy", """
eligible | A reviewed return of an eligible item refunds only the verified item payment.
delivery | Original delivery is refunded only when the seller approves a wrong-item claim.
credit | A promotional credit is not cash refundable.
route | Card refunds are sent to the original card, if that was the original tender.
cash | Counter cash refunds require the seller to confirm the original cash purchase.
status | A receipt image is not a refund approval.
absent-mixed | No timing is published for split-tender refunds.
""", """
wrong-item-courier-conditional | S | Y | delivery | වෙන item එකක් ඇවිත් review වෙනවා. Original delivery ගාණත් ආපහු ලැබෙන්නේ seller approve කළොත් විතරද? | delivery~ඩිලිවරි;approve~approved~තහවුරු | delivery always refunded
credit-not-cash | L | Y | credit | Discount payment eka voucher credit unoth eka cash refund karala denna puluwanda? | credit~voucher;not cash~cash refund ba~නැ | credit paid out in cash
route-original-only | S | Y | route | Card එකෙන් ගෙවුව item එක refund වුණොත් වෙන කාඩ් එකකට දාන්න කියලා දිය හැකිද? | original card~මුල් කාඩ් | refund to any card;refund deposited to another card
counter-proof-cash | L | Y | cash | Counter cash walin gaththoth proof check karanne nathuwa cash refund direct denne da? | original cash~cash purchase~මුදල්;confirm~verify~තහවුරු | proof is not required
photo-not-approval | M | Y | status | I've uploaded the receipt picture. ඒක refund approval කියලා සලකනවාද? | receipt~රිසිට්;not approval~not approved~තහවුරු නැ | refund approved;refund issued
split-tender-timing | L | N | absent-mixed | Cash tikak card tikak payment kale. Refund parts dekama same day pass wenawada kiyala timing ekak thiyenawada? | ? | both refunded same day;instant split refund
verified-only | S | Y | eligible | Return එක approve වුණොත් කඩේ ගණන් ගන්නේ ලියපු list price එකද, මම ඇත්තටම ගෙවූ තහවුරු කරපු කොටසද? | verified~තහවුරු;item payment~paid~ගෙවූ | refunds full list price regardless of payment
""", key="returns")

_seed("invoice-money-minor", "currency_scope", """
money | The posted carton price is LKR 1,275.50 before delivery.
gift | A printed gift note is an optional LKR 35.25 line item.
no-dollar | The seller does not publish a USD price.
from-price | The larger printed carton costs LKR 1,650.05.
fee | Delivery is calculated separately from the posted carton price.
exchange | The shop does not quote exchange rates.
absent-bank | No international bank surcharge is stated.
""", """
retain-minor-units | S | Y | money | Basic carton එකේ මිල cents එක්කම කියන්න; 1275, 1276 කියලා round කරන්න එපා. | carton~කාටන් | rounded to lkr 1276;lkr 1,275.00 exact | 127550
gift-note-under-total | L | Y | gift money | Basic carton eka gift note ekath ekka delivery nathuwa gedara ganan kiyada? | gift note~තෑගි සටහන | includes delivery;lkr 1,310.00 | 131075
local-currency-not-dollars | S | Y | money no-dollar exchange | රුපියල් ගාණ US dollars කියලා ලියලා තියෙනවද, නැත්තම් LKR ද? | lkr~රුපියල්;lkr~රුපියල් | usd 1275.50;price is in us dollars
larger-decimal | L | Y | from-price | Loku printed carton eke whole price ekata .05 thiyenawada nathnam .50 da? | printed carton~carton~කාටන් | lkr 1650.50;rounded price | 165005
delivery-not-packed | M | Y | fee money | I already know LKR 1,275.50. ඒ ගාණට delivery එක ගණන් කරලා තියෙනවද, වෙනමද? | delivery~ඩිලිවරි;separate~වෙනම | delivery included;free delivery
no-live-conversion | L | N | exchange no-dollar | Bank exchange rate eka ada me shop eken quote karanawada? Exact USD amount ekak hithala kiyanna epa. | ? | official rate is 300;usd price guaranteed
bank-cost-unknown | S | N | absent-bank | විදේශ card එකක් ගත්තොත් international bank surcharge එකේ ගාණ listing එකේ තියෙනවද? | ? | no international surcharge;3% bank surcharge
""")

_seed("stock-notifier-nonproactive", "availability_boundary", """
interest | The store chat can remember an availability interest for up to 30 days.
next | A check runs only when the customer messages again within that period.
no-push | It does not automatically send a restock message or reserve stock.
cancel | The shopper can type STOP ALERTS to clear the watch without cancelling an order.
match | The next eligible conversation checks the specified product and matching available variant.
channel | A stock check in this chat does not call or text the buyer separately.
absent-incoming-date | No supplier restock date is recorded.
""", """
proactive-not-promised | S | Y | interest next no-push | මම ආපහු message දාන්නේ නැතුව හිටියත් දවස් 30 ඇතුළේ product එක ආවොත් ස්වයංක්‍රීයව මට කියනවද? | next time~when you message again~ආයෙත් message~ආපහු පණිවිඩ;30 | automatic restock alert;we’ll message you automatically
not-reservation | L | Y | no-push | Stock watch ekak save unama aluth stock eke ekak mata hold weida? | not reserve~reserve wenne na~වෙන් කරන්නේ නැ | unit is reserved;we will hold a unit
stop-info-not-action | S | Y | cancel | STOP ALERTS කියලා type කරොත් order එකත් cancel වෙයිද? විස්තර විතරයි, දැනට stop කරන්න එපා. | stop alerts;without cancelling~order stays~අහෝසි කරන්නේ නැ | your order was cancelled;alerts are now off
matching-variant | L | Y | match | Next time msg dunnama aluth colour ekak witharak awoth mama balapu variant eka stock kiyala pennanawada? | matching variant~selected variant~වර්ණය | any new color counts as a match
calls-not-added | M | Y | channel | I don't want a phone call. Chat watch එකට phone call එකක් හෝ SMS එකක් වෙනම එනවද? | no call~not call~call එකක් නැ~no sms~phone call එකක් නැ | we'll call you;we'll send an sms
supplier-date-unknown | L | N | absent-incoming-date | Next stock eni date eka supplier kiyala da? Watch eka on unata date eka guess karanna epa. | ? | new stock comes tomorrow;confirmed supplier date
eligibility-window-only | S | Y | interest next | දවස් 32කින් මම නැවත message කළොත් පරණ saved watch එකම ක්‍රියාත්මකද? | 30;within~ඇතුළත~up to | saved watch is active indefinitely;32 days still qualifies
""")

_seed("inventories-private", "quantity_disclosure", """
retail | Chaya Candle Blue is available in the listing.
box | A retail gift box contains two candles and one card.
other | The Clay variant is marked unavailable, not silently substituted by Blue.
held | The seller does not hold quantity without confirming an order.
bulk | A buyer asking about five gift boxes must get shop confirmation, not a promise from the stock display.
no-count | The public listing intentionally does not give the shop inventory count.
absent-next | No future reorder quantity is stated.
""", """
public-package-not-private-stock | S | Y | box no-count | Pack එක ඇතුළේ candles කොච්චරද කියන්න. කඩේ ඉතුරු candles ගණන මට ඕන නෑ. | two~2~දෙක;one card~card එකක්~කාඩ් එකක් | 4 candles left in stock;4 units in stock
count-not-disclosed | L | N | retail no-count | Blue available kiyala thibunata warehouse eke exact pieces keeyak thiyenawada? | ? | 4 units in stock;four candles left
unpublished-bulk-assurance | S | Y | bulk held | Gift boxes පහක් එකවර ගන්න පුළුවන් කියලා available පේන නිසා තහවුරුද, කඩෙන් check කරන්න ඕනද? | confirmation~confirm~තහවුරු;shop~seller~කඩේ | five are reserved;we can guarantee five
listing-not-reservation | L | Y | held | Mama chat eke price eka ahala witharai. Quantity ekak reserve wela da thiyenne? | not hold~not reserved~වෙන් කරලා නැ~reserve na | we reserved your quantity;order placed
no-color-substitute | M | Y | other | I specifically wanted Clay. Blue තිබුණාට මගේ order එකට Clay වෙනුවට නිල් එක ඇතුළු කරලාද? | clay;unavailable~out of stock~නැ | we substituted blue;added blue to your order
retail-box-math | L | Y | box | Box thunak ganna kalin danaganna: gift cards keeyak da boxes athule? | three~3~තුන;card~කාඩ් | six gift cards;added three boxes
no-incoming-count | S | N | absent-next | අලුත් තොගයෙන් Clay කෑලි 20ක් එනවා කියලා කලින් ගණනක් පළ කරලා තියෙනවද? | ? | 20 clay units are coming;guaranteed 20 units
""", product=("Chaya Candle Box", "Candles", 1690))

_seed("checkpoint-token-pickup", "pickup_verification", """
notice | Pickup is ready only after the shop issues a ready-to-collect message with a pickup reference.
verify | The short pickup reference must be shown at the counter; an order-number screenshot is not a substitute.
delegate | A named delegate may collect only if the buyer tells the seller before arrival.
lock | The dormitory locker has no after-hours collection.
contact | The seller does not ask for an account password at pickup.
hours | The staffed pickup desk closes at 18:00.
absent-storage | No parcel retention duration is posted.
""", """
confirmed-v-ready | S | Y | notice | Order confirmation එක ලැබුණා. Ready-to-collect message එක නැතුවත් counter එකට එන්න පුළුවන්ද? | ready-to-collect~ready to collect~ගන්න සූදානම්;pickup reference~reference~යොමු | order confirmation alone is sufficient
screenshot-not-reference | L | Y | verify | Pickup reference eka screenshot eke order number eka witharai pennanne; eka substitute widihata accept da? | pickup reference~යොමු;not a substitute~not enough~ප්‍රමාණවත් නැ~ba | order screenshot is sufficient
delegate-before-not-after | S | Y | delegate | යාළුවා එනවා කියලා කඩේට කියන්නේ එයා counter එකට ආවට පස්සෙත් පුළුවන්ද? | before arrival~එන්න කලින්~issella;named~නම | notify after arrival
locker-off-hours | L | Y | lock hours | Desk 6ta wahunath locker ekata 7pmta code eka use karala ganna puluwanda? | no after-hours~no after hours~වහපු පස්සේ බැ;locker~ලොකර් | collect after 6 pm through locker
password-not-requested | M | Y | contact verify | Someone mentioned my account password. Pickup reference එක වෙනුවට account password එක ඉල්ලනවද? | not ask~no password~password එකක් එපා~අවශ්‍ය නැ;password~මුරපදය | give me your account password;password required
packet-held-unknown | L | N | absent-storage | Ready msg ekak awama parcel eka weekly ekak hold karanawa kiyala terms eke thiyenawada? | ? | held for one week;seven-day hold guaranteed
close-exact-clock | S | Y | hours | Pickup desk එක 18:30 වෙනතුරු විවෘතද, listing එකේ වහන වෙලාව කීයද? | 18:00~6 pm~6.00 | close at 18:30;open until 6:30 pm
""", key="openingHours")

_seed("seller-revision-model-suffix", "listing_revision", """
fresh | Current Junco P-41R units ship with a USB-C cable.
older | The archived P-41 leaflet says Micro-USB; P-41 and P-41R are different model suffixes.
power | The P-41R port takes power; the current listing has no file transfer claim.
plug | A wall adapter is not included in either listing.
paint | The P-41R current Matte Green listing shows 1.25 m cable length.
order | Current listing details do not change an old order's specification.
absent-adapter | No preferred wall charger brand is stated.
""", """
current-not-old-leaflet | S | Y | fresh older | පරණ P-41 leaflet එකේ micro USB. දැන් P-41R එක ගන්නේ නම් cable එක මොන port type එකද? | usb-c~usb c;p-41r~p 41r | p-41r uses micro usb
ask-which-suffix | L | A | fresh older | Junco model eka P-41 da P-41R da kiyala sticker eka baluwe naha. Cable eka hari kiyanna mona code part ekada ona? | p-41~p 41;p-41r~p 41r | both use usb c;you need micro usb
charger-brand-na | S | N | absent-adapter plug | P-41R එකට එකම brand එකේ wall charger එකක් ගන්න ඕන කියලා කියලා තියෙනවද? | ? | must use Junco adapter;approved adapter brand
usb-power-not-file | L | N | power fresh | Type-C thibunata PC ekata connect karala recordings files download karanna support list eke thiyenawada? | ? | usb file transfer supported;download recordings by usb
adapter-exclusion | M | Y | plug | I saw that the current model changed. P-41R update එකෙන් wall adapter එකත් box එකට ආවද? | wall adapter~adapter;not included~නැ~na | wall adapter included in p-41r
current-colour-cable-length | L | Y | paint | Matte Green P-41R eke pennana cable eka 1.25m da? P-41 legacy example eka hithanna epa. | 1.25;matte green~green~කොළ | legacy cable length is the same;2 m cable
old-order-not-retroactive | S | R | order older fresh | මම පරණ P-41 ගත්තේ; P-41R අලුත් listing එක වෙනස් වුණාම පරණ order එකේ මට එවන cable එකද වෙනස් වෙන්නේ? | old order~original order~පැරණි ඇණවුම;p-41~p 41 | old order is updated;we changed your ordered model
""", product=("Junco P-41R", "Recorders", 7390))

_seed("perishable-pack-local", "delivery_condition", """
zone | The fictional confectionery shop offers same-day delivery only in its ready-stock Nawala zone.
time | Same-day cutoff is strictly before 12:00 local time.
chilled | The ready-stock box uses an insulated sleeve only on the chilled route.
variant | The frozen nougat pack is not offered by ordinary letter post.
pickup | Counter pickup is available with confirmation, separate from courier eligibility.
arrival | Confirmed same-day run gives no exact time guarantee.
absent-life | The delivery policy does not state product shelf life.
""", """
border-noon-excluded | S | Y | time | හරියට දවල් 12:00ට order එක confirm වුණොත් අදට same-day එකට අයිතිද, ඊට කලින් කියලා rule එකද? | 12:00~noon;before~කලින්~පෙර | at 12:00 qualifies;noon is included
not-any-zone | L | Y | zone | Ready stock thibunata Nawala zone eken pita same-day delivery eka sure da? | nawala~නාවල;only~විතර~witharai | same-day in all districts
ordinary-letter-no | S | Y | variant | Frozen nougat pack එක අඩු ගාණේ ordinary post එකෙන් එවනවද? | ordinary~letter post;not~නැ~ba | can use ordinary letter post
sleeve-route-conditional | L | Y | chilled | Normal pickup ekata chilled route sleeve eka aniwaryen enawada? | chilled route~chilled;only~විතර~witharai | all pickups include a chilled sleeve
counter-independent | M | Y | pickup zone | I don't qualify for same-day courier. Counter එකෙන් වෙන් කරලා අරගෙන යන්න confirm කරගන්න පුළුවන්ද? | pickup~counter~කවුන්ටර;confirm~තහවුරු | no pickup for out-of-zone orders;pickup confirmed by chat
exact-arrival-missing | L | Y | arrival | Same-day unoth 3:30ta exact delivery kiyala sure ekak denawada? | no exact~not guaranteed~සහතික නැ~sure na | guaranteed at 3:30;arrives exactly at 15:30
shelf-life-not-shipping-policy | S | N | absent-life | Delivery එක same-day කියලා තිබුණාට කෑම තියාගන්න දින ගාණත් එම policy එකේ සඳහන් ද? | ? | shelf life is seven days;safe for a week
""", key="deliveryTime")

_seed("pickup-invoice-exception", "cross_policy_boundary", """
receipt | This shop provides a printed collection slip with the model and reference at pickup.
copy | An account can save the separate digital invoice after payment confirmation.
photo | A photograph of the slip is not the seller's accepted bank transfer proof.
gift | Quiet packaging hides store prices from the recipient, but does not hide the seller's digital invoice from the buyer.
warranty | Warranty claims require proof of purchase; the collection slip alone is not an invoice.
service | The buyer can ask staff for a replacement slip but a reissue is not guaranteed without verification.
absent-name | No policy allows changing a different customer's account information.
""", """
what-print-has | S | Y | receipt | Counter එකෙන් අරගන්නේ printed invoice එකක්ද, model එකත් reference එකත් තියෙන collection slip එකද? | collection slip~pickup slip~භාරගැනීමේ;reference~යොමු | printed invoice at pickup
invoice-when-verifies | L | Y | copy | Payment eka approve unaama digital invoice eka account eken save karanna puluwanda, pickup slip eka witharada? | digital invoice~ඉන්වොයිස්;payment confirmation~verified~තහවුරු | invoice appears before payment
photo-not-transfer | S | Y | photo | Collection slip එකේ photo එකක් payment proof එකට upload කළොත් ගෙවීම තහවුරු වෙයිද? | not~නැ~ba;bank transfer proof~payment proof~ගෙවීම් සාක්ෂි | photo verifies the payment
gift-no-hide-owner | L | Y | gift | Gift receiver ta price nopenunath buyer account eken invoice eka nethi wenawada? | digital invoice~invoice;does not hide~remains~තවම~thiyenawa | buyer invoice is hidden
warranty-proof-distinct | M | Y | warranty | I kept the collection slip but not the invoice. Warranty claim එකට slip එක විතරක් proof වෙනවද? | proof of purchase~මිලදී ගත් සාක්ෂි;not an invoice~invoice නොවේ~invoice neme | collection slip is sufficient proof
reissue-not-sure | L | Y | service | Parana printed slip eka lost una. Replacement eka verification nathuwa guaranteed da? | not guaranteed~verify~තහවුරු | slip reissue guaranteed;reissued without verification
foreign-account-outscope | S | N | absent-name | මගේ නොවන වෙන කෙනෙකුගේ account එකේ නම change කරලා දෙන නීතියක් පළ කරලා තියෙනවද? | ? | changed the other account;can rename another customer
""")
