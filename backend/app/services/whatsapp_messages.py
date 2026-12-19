import io
import re
import secrets
from functools import lru_cache
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import quote, urlsplit

from PIL import Image, ImageDraw, ImageFont

from app.services.text import numeric_values

GREETINGS = {"hi", "hello", "hey", "good morning", "good afternoon", "good evening", "ayubowan", "vanakkam"}
LANGUAGES = {"en": "English", "si": "සිංහල", "ta": "தமிழ்"}

# These short replies still work during an AI outage.
CONVERSATION_TEXT = {
    "power-compare": (
        "{product} has the highest listed output at {watts}. Actual speed depends on your phone and cable.",
        "{product} එකේ output එක වැඩියි ({watts}). වේගය phone එකයි cable එකයි අනුව වෙනස් වෙනවා.",
        "{product} அதிகபட்ச வெளியீடு {watts}. வேகம் உங்கள் போன் மற்றும் கேபிளைப் பொறுத்தது.",
    ),
    "power-unknown": (
        "I need the output wattage for each model to compare charging speeds.",
        "වේගය සසඳන්න හැම model එකේම output wattage ඕනේ.",
        "வேகத்தை ஒப்பிட ஒவ்வொரு மாடலின் வெளியீட்டு வாட் அளவும் தேவை.",
    ),
    "spec-pick": (
        "I recommend this one. Our listing says {spec}.",
        "මං මේක recommend කරනවා. අපේ listing එකේ තියෙන්නේ {spec}.",
        "இதைப் பரிந்துரைக்கிறேன். இதில் {spec} என்று குறிப்பிடப்பட்டுள்ளது.",
    ),
    "pick-priority": (
        "What matters most to you when choosing?",
        "ඔයාට වැඩියෙන්ම වැදගත් මොනවද?",
        "உங்களுக்கு எது முக்கியம்?",
    ),
    "ask-seller": (
        "Send this question to the seller?",
        "මේ ප්‍රශ්නය විකුණුම්කරුට යවන්නද?",
        "இந்தக் கேள்வியை விற்பனையாளருக்கு அனுப்பவா?",
    ),
    "sent-to-seller": (
        "I’ve added your request to the seller’s inbox.",
        "ඔයාගේ ඉල්ලීම විකුණුම්කරුගේ පණිවිඩ පෙට්ටියට එක් කළා.",
        "உங்கள் கோரிக்கையை விற்பனையாளரின் செய்திப் பெட்டியில் சேர்த்துள்ளேன்.",
    ),
    "seller-handoff-unconfirmed": (
        "I couldn’t confirm that this request reached the seller’s inbox.",
        "මේ ප්‍රශ්නය විකුණුම්කරුගේ පණිවිඩ පෙට්ටියට ලැබුණාද කියලා තහවුරු කරන්න බැහැ.",
        "இந்தக் கேள்வி விற்பனையாளரின் செய்திப் பெட்டியை அடைந்ததா என்று உறுதிப்படுத்த முடியவில்லை.",
    ),
    "seller-handoff-expired": (
        "That offer has expired. If you still want help, ask to speak to the seller.",
        "ඒ ඉල්ලීමේ කාලය ඉවරයි. තවම උදව් ඕන නම් විකුණුම්කරුට කතා කරන්න ඉල්ලන්න.",
        "அந்த வாய்ப்பின் காலம் முடிந்துவிட்டது. இன்னும் உதவி தேவைப்பட்டால் விற்பனையாளரிடம் பேசக் கேளுங்கள்.",
    ),
    "seller-handoff-explicit": (
        "To contact the seller, type ‘ask the seller’.",
        "විකුණුම්කරුට කතා කරන්න ‘sellerගෙන් අහන්න’ කියලා එවන්න.",
        "விற்பனையாளரைத் தொடர்புகொள்ள, ‘விற்பவரிடம் கேள்’ என்று அனுப்புங்கள்.",
    ),
    "declined": ("No problem. What else can I help with?", "හරි. වෙන මොනවද දැනගන්න ඕන?",
                 "சரி. வேறு என்ன தெரிந்துகொள்ள விரும்புகிறீர்கள்?"),
    "partial": (
        "I can’t confirm the rest yet.",
        "ඉතුරු විස්තර ටික තවම හරියටම කියන්න බැහැ.",
        "மீதமுள்ள விவரங்களை இன்னும் உறுதிப்படுத்த முடியவில்லை.",
    ),
    "unknown": (
        "I don’t see that detail in our listing.",
        "ඒ විස්තරේ අපේ listing එකේ සඳහන් වෙලා නැහැ.",
        "அந்த விவரம் எங்கள் பட்டியலில் இல்லை.",
    ),
    "comparison-unresolved-listing": (
        "I can match two of those models in this shop, but not the other one. What’s its exact listing name or code?",
        "ඔයා සඳහන් කළ මාදිලි දෙකක් මේ කඩේ ලැයිස්තුවේ තියෙනවා. අනිත් එකේ ලැයිස්තුවේ හරි නම හෝ කේතය කියන්න පුළුවන්ද?",
        "நீங்கள் சொன்ன மாடல்களில் இரண்டை இந்தக் கடையின் பட்டியலில் கண்டேன். "
        "மற்ற மாடலின் சரியான பட்டியல் பெயர் அல்லது குறியீட்டைச் சொல்ல முடியுமா?",
    ),
    "seller-specs": (
        "Here’s what our listing says.", "අපේ listing එකේ තියෙන්නේ මෙහෙමයි.",
        "எங்கள் பட்டியலில் உள்ள விவரங்கள் இதோ.",
    ),
    "category-products": (
        "Here are the available products in {category}.",
        "{category} වල දැනට තියෙන products මෙන්න.",
        "{category} பிரிவில் தற்போது கிடைக்கும் பொருட்கள் இதோ.",
    ),
    "shown-feature-matches": (
        "Of the products above, these match based on the seller’s descriptions.",
        "උඩින් පෙන්නපු products වලින්, sellerගේ විස්තර අනුව මේවා ගැළපෙනවා.",
        "மேலே காட்டிய பொருட்களில், விற்பனையாளர் விவரங்களின்படி இவை பொருந்துகின்றன.",
    ),
    "shown-unconfirmed": (
        "I couldn’t confirm that for the products above. Want me to check other options?",
        "උඩින් පෙන්නපු products වල ඒක තහවුරු කරන්න බැහැ. වෙන options බලමුද?",
        "மேலே காட்டிய பொருட்களில் அதை உறுதிப்படுத்த முடியவில்லை. வேறு தேர்வுகளைப் பார்க்கலாமா?",
    ),
    "no-cheaper-match": (
        "I couldn’t find a cheaper model with {features} in stock.",
        "{features} තියෙන මීට වඩා අඩු මිලට වෙන මොඩල් එකක් දැනට නැහැ.",
        "{features} உள்ள மாடல்களில் இதைவிடக் குறைந்த விலையில் இப்போது கையிருப்பில் இல்லை.",
    ),
    "no-other-options": (
        "I couldn't find another matching item in stock. What other features would work for you?",
        "ගැළපෙන වෙනත් භාණ්ඩයක් දැනට නැහැ. වෙන මොන features ද බලන්නේ?",
        "பொருத்தமான வேறு பொருள் இப்போது கையிருப்பில் இல்லை. வேறு என்ன அம்சங்கள் தேவை?",
    ),
    "shown-item-unavailable": (
        "That item from the list is no longer available. Which other one would you like to see?",
        "List එකේ ඒ item එක දැන් නැහැ. වෙන මොන එකද බලන්න ඕන?",
        "பட்டியலில் உள்ள அந்தப் பொருள் இப்போது கிடைக்கவில்லை. வேறு எதைப் பார்க்க விரும்புகிறீர்கள்?",
    ),
    "cheaper-alternatives": (
        "There’s a lower-priced option in the same category. {product} is {amount}. Want to see its details?",
        "ඒ category එකේ අඩු මිල option එකක් තියෙනවා. {product} එක {amount}. විස්තර බලමුද?",
        "அதே பிரிவில் குறைந்த விலைத் தேர்வு உள்ளது. {product} விலை {amount}. விவரங்களைப் பார்க்கலாமா?",
    ),
    "other-options": (
        "Here are some other options in the same category. Which one would you like to look at?",
        "ඒ category එකේ තව options තියෙනවා. මොන එකද බලන්න කැමති?",
        "அதே பிரிவில் வேறு சில தேர்வுகள் உள்ளன. எதைப் பார்க்க விரும்புகிறீர்கள்?",
    ),
    "shown-cheapest": (
        "{product} is the lowest-priced option above at {amount}.",
        "උඩින් පෙන්නපු ඒවගෙන් අඩුම මිල {product}, {amount}.",
        "மேலே காட்டியவற்றில் {product} தான் குறைந்த விலை, {amount}.",
    ),
    "capacity-matches": (
        "Here’s what we have in stock at {capacity}.",
        "{capacity} තියෙන මේවා දැනට stock තියෙනවා.",
        "{capacity} கொண்ட இவை இப்போது கையிருப்பில் உள்ளன.",
    ),
    "capacity-missing": (
        "I couldn’t find a {capacity} model in stock. Would another capacity work?",
        "දැනට {capacity} එකක් හම්බ වුණේ නැහැ. වෙන capacity එකක් බලමුද?",
        "தற்போது {capacity} மாடல் கிடைக்கவில்லை. வேறு திறன் பார்க்கலாமா?",
    ),
    "unsupported-feature": (
        "No, {product} doesn’t support {feature}.",
        "නැහැ, {product} එකේ {feature} නැහැ.",
        "இல்லை, {product} மாடலில் {feature} இல்லை.",
    ),
    "confirmed-feature": (
        "Yes, {product} supports {feature}. {fact}",
        "ඔව්, {product} එකේ {feature} තියෙනවා. {fact}",
        "ஆம், {product} மாடலில் {feature} உள்ளது. {fact}",
    ),
    "cheapest-feature": (
        "The lowest-priced match with {feature} is {product} at {amount}.",
        "{feature} තියෙන අඩුම මිල එක {product}. මිල {amount}.",
        "{feature} உள்ளவற்றில் குறைந்த விலை {product}. விலை {amount}.",
    ),
    "filtered-missing": (
        "I couldn’t find a match within those limits. Should I check other options?",
        "ඒ විදියට ගැළපෙන එකක් හම්බ වුණේ නැහැ. වෙන ඒවා බලමුද?",
        "இந்த நிபந்தனைகளுக்குப் பொருத்தமானது கிடைக்கவில்லை. வேறு பார்க்கலாமா?",
    ),
    "compare-bank": (
        "Which {capacity} power bank should I use for the comparison? Choose a model or reply with its number (1–{count}).",
        "සසඳන්න ඕනේ {capacity} power bank එක මොකක්ද? එකක් තෝරන්න හෝ අංකය එවන්න (1–{count}).",
        "எந்த {capacity} பவர் பேங்கை ஒப்பிட வேண்டும்? மாடலைத் தேர்ந்தெடுக்கவும் அல்லது அதன் எண்ணை அனுப்பவும் (1–{count}).",
    ),
    "missing-bank": (
        "I couldn’t find a {capacity} power bank. Can you send the model name?",
        "{capacity} power bank එකක් හම්බ වුණේ නැහැ. Model එක කියන්න පුළුවන්ද?",
        "{capacity} பவர் பேங்க் கிடைக்கவில்லை. மாடல் பெயரைச் சொல்ல முடியுமா?",
    ),
    "feature-matches": (
        "These models have {feature}.", "මේ models වල {feature} තියෙනවා.",
        "இந்தப் பொருட்களில் {feature} இருப்பதாக விற்பனையாளர் குறிப்பிட்டுள்ளார்.",
    ),
    "listing-charger-brand-unknown": (
        "The listing doesn’t name a required charger brand.",
        "අනිවාර්ය charger brand එකක් listing එකේ සඳහන් කරලා නැහැ.",
        "கட்டாயமாகப் பயன்படுத்த வேண்டிய சார்ஜர் பிராண்டை பட்டியலில் குறிப்பிடவில்லை.",
    ),
    "listing-device-connection-unconfirmed": (
        "I can’t confirm it’ll work with your device until we know which ports are at both ends.",
        "දෙකෙළවරේ ports මොනවද කියලා දැනගන්නකම් මේක ගැළපෙනවද කියලා තහවුරු කරන්න බැහැ.",
        "இரு முனைகளிலும் எந்த இணைப்புகள் இருக்கின்றன என்று தெரியாமல், உங்கள் சாதனத்துடன் வேலை செய்யுமா என்று உறுதி செய்ய முடியாது.",
    ),
    "listing-cotton-unknown": (
        "The listing doesn’t say what percentage is cotton.",
        "Cotton ප්‍රතිශතය listing එකේ සඳහන් කරලා නැහැ.",
        "பருத்தி எத்தனை சதவீதம் என்று பட்டியலில் குறிப்பிடவில்லை.",
    ),
    "listing-box-unknown": (
        "The listing doesn’t say what comes in the box.",
        "Box එකේ මොනවද එන්නේ කියලා listing එකේ දාලා නැහැ.",
        "பெட்டியில் என்ன வரும் என்று பட்டியலில் குறிப்பிடவில்லை.",
    ),
    "unlisted-box-part": (
        "I can’t confirm whether the {part} comes in the box.",
        "{part} එක box එකේ එනවද කියලා තහවුරු කරන්න බැහැ.",
        "{part} பெட்டியில் இருக்கிறதா என்று உறுதியாகச் சொல்ல முடியவில்லை.",
    ),
    "listing-price-choice": (
        "Which one would you like the price for?",
        "මිල දැනගන්න ඕනේ මොන එකේද?",
        "எந்தப் பொருளின் விலை வேண்டும்?",
    ),
    "listing-stock-choice": (
        "Which one should I check for stock?",
        "Stock බලන්න ඕනේ මොන එකේද?",
        "எந்தப் பொருள் கையிருப்பில் இருக்கிறதா என்று பார்க்கட்டுமா?",
    ),
    "listing-option-ambiguous": (
        "{product} has more than one {option} option. Which SKU did you mean?",
        "{product} එකට {option} options කිහිපයක් තියෙනවා. ඔයාට ඕන SKU එක මොකක්ද?",
        "{product} இல் ஒன்றுக்கும் மேற்பட்ட {option} தேர்வுகள் உள்ளன. எந்த SKU வேண்டும்?",
    ),
    "listing-option-price-unknown": (
        "I can’t confirm a listed price for that option.",
        "ඒ option එකේ මිල තහවුරු කරගන්න බැහැ.",
        "அந்தத் தேர்வின் பட்டியல் விலையை உறுதிப்படுத்த முடியவில்லை.",
    ),
    "listing-which-model": (
        "Which model do you mean? Send me the product name.",
        "මොන model එක ගැනද අහන්නේ? Model එකේ නම එවන්න.",
        "எந்த மாடலைக் கேட்கிறீர்கள்? அதன் பெயரைச் சொல்லுங்கள்.",
    ),
    "listing-which-card": (
        "Which model do you mean? Send its name or the number on its card.",
        "මොන model එක ගැනද අහන්නේ? නම හෝ පෙන්නපු අංකය එවන්න.",
        "எந்த மாடலைக் கேட்கிறீர்கள்? அதன் பெயரை அல்லது பட்டியல் எண்ணைச் சொல்லுங்கள்.",
    ),
    "listing-ambiguous-name": (
        "More than one listing matches that name. Which product link did you mean?",
        "ඒ නමට listings එකකට වඩා ගැළපෙනවා. ඔයා අහන එකේ link එක එවන්න පුළුවන්ද?",
        "அந்தப் பெயருக்கு ஒன்றுக்கு மேற்பட்ட பொருட்கள் பொருந்துகின்றன. சரியான பொருளின் இணைப்பை அனுப்ப முடியுமா?",
    ),
    "listing-named-price-not-base": (
        "The listing named {product} is priced at {amount}. That doesn’t confirm it’s the base model.",
        "{product} කියන listing එකේ මිල {amount}. ඒක base model එකද කියලා මේ මිලෙන් තහවුරු වෙන්නේ නැහැ.",
        "{product} என்ற பட்டியலின் விலை {amount}. அது அடிப்படை மாடல்தான் என்பதை இந்த விலை உறுதி செய்யவில்லை.",
    ),
    "listing-base-price-unconfirmed": (
        "I can’t confirm a price for the base option. Could you send its listing link?",
        "Base option එකේ මිල තහවුරු කරන්න බැහැ. ඒ listing එකේ link එක එවන්න පුළුවන්ද?",
        "அடிப்படை மாடலின் விலையை உறுதிப்படுத்த முடியவில்லை. அதன் பட்டியல் இணைப்பை அனுப்ப முடியுமா?",
    ),
    "listing-unmatched-price-link": (
        "Could you send the listing link for that exact model?",
        "ඔයා අහන model එකේ listing link එක එවන්න පුළුවන්ද?",
        "நீங்கள் கேட்கும் சரியான மாடலின் பட்டியல் இணைப்பை அனுப்ப முடியுமா?",
    ),
    "listing-colour-alternatives": (
        "This shop has {options} in stock right now.",
        "දැනට මේ කඩේ {options} stock තියෙනවා.",
        "இப்போது இந்தக் கடையில் {options} கையிருப்பில் உள்ளது.",
    ),
    "listing-option-unavailable": (
        "{product} isn’t available to order right now.",
        "{product} option එක දැනට ගන්න බැහැ.",
        "{product} இப்போது ஆர்டர் செய்யக் கிடைக்கவில்லை.",
    ),
    "listing-stock-not-listed": (
        "The shop hasn’t confirmed stock for {product}.",
        "{product} එකේ stock තහවුරු කරලා නැහැ.",
        "{product} கையிருப்பில் இருக்கிறதா என்று கடை உறுதிப்படுத்தவில்லை.",
    ),
    "listing-price-not-listed": (
        "The shop hasn’t listed a price for {product}. Please check with the seller.",
        "{product} එකේ මිල කඩෙන් දාලා නැහැ. Sellerගෙන් අහලා බලන්න.",
        "{product} விலை குறிப்பிடப்படவில்லை. கடையிடம் கேட்டுப் பாருங்கள்.",
    ),
    "payment-policy": (
        "Here’s what the shop lists for payment:",
        "ගෙවීම් ගැන කඩෙන් දාලා තියෙන්නේ මෙහෙමයි:",
        "பணம் செலுத்துவது பற்றி கடை கொடுத்துள்ள தகவல் இதோ:",
    ),
    "bank-transfer-not-listed": (
        "I don’t have the shop’s bank details for this checkout. Please check with the seller before transferring money.",
        "මේ checkout එකට කඩේ bank details දාලා නැහැ. සල්ලි යවන්න කලින් sellerගෙන් අහලා බලන්න.",
        "இந்த ஆர்டருக்கான கடையின் வங்கி விவரங்கள் என்னிடம் இல்லை. பணம் அனுப்புவதற்கு முன் கடையிடம் கேட்டுப் பாருங்கள்.",
    ),
    "payment-policy-unknown": (
        "The shop hasn’t listed its payment options. Please check with the seller before ordering.",
        "ගෙවන්න පුළුවන් විදි කඩෙන් දාලා නැහැ. Order කරන්න කලින් කඩෙන් අහලා බලන්න.",
        "எப்படிப் பணம் செலுத்தலாம் என்று கடை குறிப்பிடவில்லை. ஆர்டர் செய்வதற்கு முன் கடையிடம் கேட்டுப் பாருங்கள்.",
    ),
    "item-quote-product": (
        "Which product should I price without shipping?",
        "Delivery ගාස්තුව නැතුව මිල බලන්න ඕන මොන භාණ්ඩයේද?",
        "டெலிவரி கட்டணம் இல்லாமல் எந்தப் பொருளின் விலையைப் பார்க்க வேண்டும்?",
    ),
    "item-quote-option": (
        "I can’t confirm the requested option’s stock for {product}. Which listed option should I check?",
        "{product} එකේ ඔයා ඇහුව option එකේ stock තහවුරු කරන්න බැහැ. ලැයිස්තුවේ මොන option එකද බලන්න ඕන?",
        "{product} இல் கேட்ட வகையின் இருப்பை உறுதிப்படுத்த முடியவில்லை. பட்டியலில் எந்த வகையைப் பார்க்க வேண்டும்?",
    ),
    "item-quote-quantity": (
        "How many units of {product} should I price? Please give a whole number from 1 to {limit}.",
        "{product} එකෙන් කීයක්ද? 1ත් {limit}ත් අතර සම්පූර්ණ ගණනක් කියන්න.",
        "{product} எத்தனை வேண்டும்? 1 முதல் {limit} வரை ஒரு முழு எண்ணைச் சொல்லுங்கள்.",
    ),
    "item-quote-stock": (
        "I can’t confirm stock for that quantity of {product}, so I can’t give a subtotal.",
        "{product} එකෙන් ඔයා ඇහුව ගණනට stock තහවුරු කරන්න බැහැ. ඒ නිසා subtotal එක කියන්න බැහැ.",
        "{product} கேட்ட எண்ணிக்கையில் இருப்பதை உறுதிப்படுத்த முடியவில்லை. அதனால் பொருட்களின் மொத்தத்தைச் சொல்ல முடியாது.",
    ),
    "item-quote-subtotal": (
        "{count} × {product}: {amount} for the items only. Shipping isn’t included.",
        "{product} × {count}: භාණ්ඩවල එකතුව {amount}. Delivery ගාස්තුව ඇතුළත් නැහැ.",
        "{product} × {count}: பொருட்களுக்கு மட்டும் {amount}. டெலிவரி கட்டணம் சேர்க்கப்படவில்லை.",
    ),
    "item-quote-price": (
        "{product}: {amount} per item, excluding shipping.",
        "{product} එකක මිල {amount}. Delivery ගාස්තුව ඇතුළත් නැහැ.",
        "{product} ஒரு பொருளின் விலை {amount}. டெலிவரி கட்டணம் சேர்க்கப்படவில்லை.",
    ),
    "stock-invite": (
        "Reply ‘notify me’ and I’ll check again when you next message this chat within 30 days.",
        "‘notify me’ එවන්න. දවස් 30ක් ඇතුළත ඔයා මේ chat එකට ආයෙත් message කළාම බලන්නම්.",
        "‘notify me’ அனுப்புங்கள். 30 நாட்களுக்குள் இங்கே மீண்டும் செய்தி அனுப்பும்போது பார்க்கிறேன்.",
    ),
    "stock-saved": (
        "Saved for 30 days. I’ll check when you next message us. Send ‘stop alerts’ to cancel.",
        "දවස් 30කට සේව් කළා. ඊළඟට message කළාම බලන්නම්. නවත්වන්න ‘stop alerts’ එවන්න.",
        "30 நாட்களுக்கு சேமித்தேன். நீங்கள் மீண்டும் செய்தி அனுப்பும்போது பார்க்கிறேன். நிறுத்த ‘stop alerts’ அனுப்புங்கள்.",
    ),
    "stock-stop": ("Alerts are off.", "දැනුම්දීම් නතර කළා.", "அறிவிப்புகள் நிறுத்தப்பட்டன."),
    "stock-found": ("Now available: {product} · {price}", "දැන් තියෙනවා: {product} · {price}",
                    "இப்போது கிடைக்கிறது: {product} · {price}"),
    "sim-watch-unavailable": (
        "We don’t have a smartwatch that takes a SIM card right now.",
        "දැනට අපි ළඟ SIM දාන්න පුළුවන් smartwatch එකක් නැහැ.",
        "SIM போடக்கூடிய ஸ்மார்ட்வாட்ச் இப்போது எங்களிடம் இல்லை.",
    ),
    "feature-unavailable": (
        "We don’t have any {feature}models that match your request right now.",
        "දැනට අපි ළඟ ඔයා හොයන විදිහේ {feature}එකක් නැහැ.",
        "நீங்கள் கேட்ட {feature}மாதிரி இப்போது எங்களிடம் இல்லை.",
    ),
    "budget": ("What’s your budget in LKR?", "ඔයාගේ budget එක රුපියල් කීයක් වගේද?",
               "உங்கள் பட்ஜெட் எத்தனை ரூபாய்?"),
    "budget-matches": ("Here’s what fits your budget of {amount}.", "{amount} budget එකට මේවා ගන්න පුළුවන්.",
                       "{amount} பட்ஜெட்டுக்குள் இவை கிடைக்கின்றன."),
    "budget-missing": ("I couldn’t find an in-stock match within {amount}. Want to try a different budget?",
                       "{amount} අඩුවෙන් stock තියෙන එකක් හම්බ වුණේ නැහැ. වෙන budget එකක් බලමුද?",
                       "{amount} பட்ஜெட்டுக்குள் கையிருப்பில் எதுவும் இல்லை. வேறு பட்ஜெட்டைப் பார்க்கலாமா?"),
    "district": ("Which district should I check for delivery?", "Delivery එකට මොන දිස්ත්‍රික්කයද බලන්න ඕන?",
                 "டெலிவரிக்கு எந்த மாவட்டத்தைப் பார்க்க வேண்டும்?"),
    "delivery-district-fee": (
        "Which district should I check the delivery fee for?",
        "ගාස්තුව බලන්න, delivery එක යවන්න ඕනේ district එක මොකක්ද?",
        "டெலிவரி செய்ய வேண்டிய மாவட்டம் எது? அதற்கான கட்டணத்தைப் பார்க்கலாம்.",
    ),
    "delivery-district-time": (
        "Which district should I check the delivery time for?",
        "Delivery එකට මොන දිස්ත්‍රික්කයද? දවස් කීයක් යනවද බලමු.",
        "டெலிவரி செய்ய வேண்டிய மாவட்டம் எது? எத்தனை நாட்கள் ஆகும் என்று பார்க்கலாம்.",
    ),
    "delivery-no-rate": (
        "We don’t have a courier rate for {district} yet, so I can’t quote a delivery fee.",
        "{district}ට delivery ගාස්තුව තවම දාලා නැහැ. ඒ නිසා ගාස්තුව හරියට කියන්න බැහැ.",
        "{district}க்கு கூரியர் கட்டணம் இன்னும் பதிவாகவில்லை. அதனால் டெலிவரி கட்டணத்தை இப்போது சொல்ல முடியாது.",
    ),
    "delivery-rates": (
        "{courier} delivery to {district} costs {first} for the first kg and {extra} per additional kg.",
        "{courier} හරහා {district} වලට පළමු 1 kg එකට {first}. වැඩිවෙන හැම කිලෝවකටම {extra} බැගින් එකතු වෙනවා.",
        "{courier} மூலம் {district}க்கு முதல் 1 கிலோவுக்கு {first}. ஒவ்வொரு கூடுதல் கிலோவுக்கும் {extra}.",
    ),
    "delivery-rates-unnamed": (
        "Delivery to {district} costs {first} for the first kg and {extra} per additional kg.",
        "{district}ට පළමු කිලෝවට {first}. ඊට වැඩි හැම කිලෝවකටම {extra} බැගින්.",
        "{district}க்கு முதல் கிலோவுக்கு {first}. ஒவ்வொரு கூடுதல் கிலோவுக்கும் {extra}.",
    ),
    "delivery-one": (
        "If you buy one {product}, delivery to {district} is {amount}.",
        "{product} එකක් ගන්නවා නම් {district} වලට delivery ගාස්තුව {amount}.",
        "{product} ஒன்று வாங்கினால் {district}க்கு டெலிவரி கட்டணம் {amount}.",
    ),
    "delivery-estimate": (
        "Delivery to {district} starts at {amount} for 1 kg.",
        "{district} වලට 1 kg delivery එක {amount} ඉඳන්.",
        "{district} டெலிவரி 1 கிலோவுக்கு {amount} முதல்.",
    ),
    "delivery-estimate-weight": (
        "The exact fee depends on your parcel’s total weight.",
        "හරියටම ගෙවන්න තියෙන ගාස්තුව parcel එකේ මුළු බර අනුව වෙනස් වෙනවා.",
        "சரியான கட்டணம் பார்சலின் மொத்த எடையைப் பொறுத்து மாறும்.",
    ),
    "delivery-total": (
        "Delivery to {district} for your cart is {amount}.",
        "ඔයාගේ cart එක {district} වලට deliver කරන්න {amount}.",
        "உங்கள் கூடைக்கு {district} டெலிவரி கட்டணம் {amount}.",
    ),
    "delivery-time": (
        "It usually takes about {days} working day(s).",
        "සාමාන්‍යයෙන් වැඩ කරන දවස් {days}ක් වගේ යනවා.",
        "பொதுவாக சுமார் {days} வேலை நாட்கள் ஆகும்.",
    ),
    "delivery-time-unknown": (
        "The seller hasn’t confirmed a delivery time for {district}.",
        "Seller {district} වලට delivery දවස් ගාණක් තහවුරු කරලා නැහැ.",
        "{district} டெலிவரி நேரத்தை விற்பனையாளர் உறுதிப்படுத்தவில்லை.",
    ),
    "thanks": ("You’re welcome!", "හරි, ඕන වෙලාවක අහන්න!", "பரவாயில்லை, எப்போது வேண்டுமானாலும் கேளுங்கள்!"),
    "in-stock": ("{product} is in stock.", "{product} stock තියෙනවා.", "{product} கையிருப்பில் உள்ளது."),
    "out-of-stock": ("{product} is out of stock right now.", "{product} දැනට stock නැහැ.",
                     "{product} இப்போது கையிருப்பில் இல்லை."),
    "price": ("{product} costs {amount}.", "{product} එක {amount}.", "{product} விலை {amount}."),
    "price-from": ("{product} starts at {amount}.", "{product} එකේ මිල {amount} ඉඳන්.",
                   "{product} விலை {amount} முதல்."),
    "warranty": ("Our listing shows a {months}-month warranty.", "අපේ listing එකේ මාස {months}ක warranty එකක් තියෙනවා.",
                 "எங்கள் பட்டியலில் {months} மாத உத்தரவாதம் குறிப்பிடப்பட்டுள்ளது."),
    "cart-choose": (
        "Which item should I change? Type 'make <product name> 2' or 'remove <product name>'.",
        "වෙනස් කරන්න ඕන මොන item එකද? 'make <product name> 2' හෝ 'remove <product name>' කියලා එවන්න.",
        "எந்தப் பொருளை மாற்ற வேண்டும்? 'make <product name> 2' அல்லது 'remove <product name>' என அனுப்புங்கள்.",
    ),
    "cart-changed": ("{product} is now ×{quantity}.", "{product} දැන් ×{quantity}.", "{product} இப்போது ×{quantity}."),
    "cart-removed": ("I removed {product} from your cart.", "{product} cart එකෙන් අයින් කළා.",
                     "{product} உங்கள் கூடையிலிருந்து நீக்கப்பட்டது."),
    "cart-empty": ("Your cart is empty. What else would you like?", "Cart එක දැන් හිස්. වෙන මොනවද ඕන?",
                   "இப்போது உங்கள் கூடை காலியாக உள்ளது. வேறு என்ன வேண்டும்?"),
    "awaiting-confirmation": (
        "Reply 'confirm order' to place your order or 'change order' to edit it.",
        "ඇණවුම තහවුරු කරන්න 'confirm order' හෝ වෙනස් කරන්න 'change order' එවන්න.",
        "உறுதி செய்ய 'confirm order' அல்லது மாற்ற 'change order' அனுப்புங்கள்.",
    ),
    "warranty-months": ("{product} has a {months}-month warranty.",
                        "{product} එකට මාස {months}ක warranty එකක් තියෙනවා.",
                        "{product}க்கு {months} மாத உத்தரவாதம் உள்ளது."),
    "collecting-name": ("What’s your full name?", "ඔයාගේ සම්පූර්ණ නම මොකක්ද?", "உங்கள் முழுப் பெயர் என்ன?"),
    "collecting-phone": ("What’s your mobile number?", "ඔයාගේ mobile number එක මොකක්ද?",
                         "உங்கள் மொபைல் எண் என்ன?"),
    "collecting-secondary-phone": ("Send a second phone number or type 'skip'.",
                                   "තව number එකක් තියෙනවා නම් එවන්න. නැත්නම් 'skip' කියලා එවන්න.",
                                   "இன்னொரு தொலைபேசி எண்ணை அனுப்புங்கள் அல்லது 'skip' என அனுப்புங்கள்."),
    "collecting-address": ("What’s your street address?", "ඔයාගේ ලිපිනය මොකක්ද?", "உங்கள் தெரு முகவரி என்ன?"),
    "collecting-district": ("Which district should we deliver to?", "Delivery එක මොන දිස්ත්‍රික්කයටද?",
                            "எந்த மாவட்டத்திற்கு டெலிவரி செய்ய வேண்டும்?"),
    "collecting-nearest-city": ("What’s the nearest city?", "ළඟම නගරය මොකක්ද?", "அருகிலுள்ள நகரம் எது?"),
    "collecting-delivery-note": ("Send a delivery note or type 'skip'.",
                                 "Delivery note එකක් තියෙනවා නම් එවන්න. නැත්නම් 'skip' කියලා එවන්න.",
                                 "டெலிவரிக் குறிப்பை அனுப்புங்கள் அல்லது 'skip' என அனுப்புங்கள்."),
    "parcel-estimate-weight": (
        "What packed weight should I assume? Send one weight from 1 g to {limit} kg, precise to a whole gram.",
        "ඇසුරුමත් එක්ක කොච්චර බරක් කියලා හිතන්නද? ග්‍රෑම් 1ත් කිලෝ {limit}ත් අතර එක බරක් සම්පූර්ණ ග්‍රෑම්වලින් එවන්න.",
        "பொதியுடன் எவ்வளவு எடையாக எடுத்துக்கொள்ள வேண்டும்? 1 கிராம் முதல் {limit} கிலோ வரை ஓர் எடையை முழு கிராம்களில் அனுப்புங்கள்.",
    ),
    "parcel-estimate-district": (
        "Which one district should I price for an assumed {weight} parcel? Send the district and weight together.",
        "{weight} කියලා හිතුවොත් ගාස්තුව බලන්න ඕන මොන දිස්ත්‍රික්කයටද? එක දිස්ත්‍රික්කයක් බරත් එක්ක එවන්න.",
        "{weight} பொதிக்கு எந்த ஒரு மாவட்டத்திற்கான கட்டணத்தைப் பார்க்க வேண்டும்? மாவட்டத்தையும் எடையையும் சேர்த்து அனுப்புங்கள்.",
    ),
    "parcel-estimate-unavailable": (
        "I can’t confirm a courier rate for {district}, so I can’t give a delivery estimate.",
        "{district} සඳහා courier ගාස්තුව තහවුරු කරන්න බැහැ. ඒ නිසා delivery ඇස්තමේන්තුවක් දෙන්න බැහැ.",
        "{district} பகுதிக்கான கூரியர் கட்டணத்தை உறுதிப்படுத்த முடியவில்லை. அதனால் டெலிவரி மதிப்பீட்டைத் தர முடியாது.",
    ),
    "parcel-estimate-amount": (
        "Assuming a {weight} packed parcel, estimated delivery to {district} is {amount}. "
        "Checkout uses the shop’s recorded parcel weight, so the final fee may differ.",
        "ඇසුරුමත් එක්ක {weight} කියලා හිතුවොත්, {district} සඳහා delivery ඇස්තමේන්තුව {amount}. "
        "Checkout එකේදී කඩෙන් සටහන් කළ බර යොදන නිසා අවසාන ගාස්තුව වෙනස් වෙන්න පුළුවන්.",
        "பொதியுடன் {weight} என்று எடுத்துக்கொண்டால், {district} டெலிவரி மதிப்பீடு {amount}. "
        "கடை பதிவு செய்த எடையே checkout-இல் பயன்படுத்தப்படும்; இறுதிக் கட்டணம் மாறலாம்.",
    ),
    "choosing-payment": ("How would you like to pay?", "කොහොමද ගෙවන්න කැමති?", "எப்படி பணம் செலுத்த விரும்புகிறீர்கள்?"),
}


ROMANIZED_SHOP_TEXT = {
    "item-quote-product": "Delivery nathuwa price eka balanna one mona product ekada?",
    "item-quote-option": "{product} eke oya ahapu option eke stock confirm karanna ba. Listing eke mona option ekada balanna one?",
    "item-quote-quantity": "{product} eke units keeyakda? 1 idan {limit} wenakan sampoorna gananak kiyanna.",
    "item-quote-stock": "{product} oya ahapu quantity ekata stock confirm karanna ba. E nisa subtotal eka kiyanna ba.",
    "item-quote-subtotal": "{product} × {count}: items tikata {amount}. Delivery eka ekathu karala na.",
    "item-quote-price": "{product} eka {amount}. Delivery eka ekathu karala na.",
    "listing-charger-brand-unknown": "Aniwarya charger brand ekak listing eke sadahan karala na.",
    "listing-device-connection-unconfirmed": "Depaththema ports monawada kiyala danaganna kalin galapenawada kiyala confirm karanna ba.",
    "listing-cotton-unknown": "Cotton percentage eka listing eke sadahan karala na.",
    "listing-box-unknown": "Box eke monawada enne kiyala listing eke dala na.",
    "unlisted-box-part": "{part} eka box eke enawada kiyala confirm karanna ba.",
    "listing-price-choice": "Price eka danaganna one mona ekeda?",
    "listing-stock-choice": "Stock balanna one mona ekeda?",
    "listing-option-ambiguous": "{product} eke {option} options kihipayak thiyenawa. Mona SKU ekada one?",
    "listing-option-price-unknown": "E option eke listing price eka confirm na.",
    "listing-which-model": "Koi eka ganada ahanne? Model eke nama kiyannako.",
    "listing-which-card": "Koi eka ganada ahanne? Model eke nama hari list eke number eka hari kiyannako.",
    "listing-ambiguous-name": "E namata listings dekak hari ita wadipura hari galapenawa. Oya ahana eke link eka ewannada?",
    "shown-item-unavailable": "Kalin pennapu e card eka dan naha. Wena koi eka balannada?",
    "listing-named-price-not-base": "{product} kiyala dala thiyena listing eke price eka {amount}. "
                                    "Eken eka base model eka da kiyala confirm wenne na.",
    "listing-base-price-unconfirmed": "Base option eke price eka confirm karanna ba. E listing eke link eka ewannada?",
    "listing-unmatched-price-link": "Oya ahana exact model eke listing link eka ewannada?",
    "listing-colour-alternatives": "Dan me shop eke {options} stock thiyenawa.",
    "listing-option-unavailable": "{product} option eka dan ganna ba; stock na.",
    "listing-stock-not-listed": "{product} eke stock eka confirm karala na.",
    "listing-price-not-listed": "{product} eke price eka dala na. Seller gen ahala balanna.",
    "payment-policy": "Payment gana shop eken dala thiyenne mehemai:",
    "bank-transfer-not-listed": "Me checkout ekata shop eke bank details dala na. Salli yawanna kalin seller gen ahala balanna.",
    "payment-policy-unknown": "Payment karanna puluwan widi shop eken dala na. Order karanna kalin ahala balanna.",
    "stock-invite": "'notify me' kiyanna. Dawas 30k athulatha ayeth message kalama balannam.",
    "stock-saved": "Dawas 30kata save kala. Ayeth message kalama balannam. Nawathanna 'stop alerts' kiyanna.",
    "sim-watch-unavailable": "Danata api laga SIM danna puluwan smartwatch ekak na.",
    "feature-unavailable": "Oya hoyana widihata galapena {feature}model ekak dan stock na.",
    "stock-stop": "Hari, alerts nawaththuwa.",
    "stock-found": "Dan thiyenawa: {product} · {price}",
    "warranty-months": "{product} ekata months {months} warranty ekak thiyenawa.",
    "collecting-name": "Oyage full name eka ewannako.",
    "collecting-phone": "Mobile number eka ewannako.",
    "collecting-secondary-phone": "Thawa number ekak thiyenawanam ewanna. Nathnam 'skip' kiyanna.",
    "collecting-address": "Delivery address eka ewannako.",
    "collecting-district": "Delivery karanna one mona district ekatada?",
    "collecting-nearest-city": "Langama town eka mokakda?",
    "collecting-delivery-note": "Delivery note ekak thiyenawanam ewanna. Nathnam 'skip' kiyanna.",
    "choosing-payment": "Payment eka karanne kohomada?",
    "awaiting-confirmation": "Order eka danna 'confirm order' kiyanna. Wenas karanna 'change order' kiyanna.",
    "shown-unconfirmed": "Me tika baluwama eka hariyatama kiyanna ba. Wena options balamuda?",
    "other-options": "Me options tikath balanna. Monawada wadipura danaganna one?",
    "no-cheaper-match": "{features} thiyena meeta wada ganan adu model ekak danata na.",
    "no-other-options": "Danata galapena wena model ekak na. Wena mona features da balanne?",
    "district": "Mona district ekatada delivery one?",
    "delivery-district-fee": "Delivery fee eka balanna, mona district ekatada yawanna one?",
    "delivery-district-time": "Delivery ekata dawas kiyak yanawada balanna, mona district ekatada yawanna one?",
    "delivery-no-rate": "{district} walata delivery fee eka thama dala na. Eka hariyatama kiyanna ba.",
    "delivery-rates": "{courier} haraha {district} walata palaweni 1 kg ekata {first}. Ita wada wadi wena hama kg ekatama {extra} gane ekathu wenawa.",
    "delivery-rates-unnamed": "{district} walata palaweni 1 kg ekata {first}. Ita passe hama kg ekatama {extra} gane.",
    "delivery-estimate": "{district} walata delivery eka 1 kg ekata {amount} idan.",
    "delivery-estimate-weight": "Hari delivery fee eka parcel eke mulu bara anuwa wenas wenawa.",
    "delivery-total": "Oyage cart eka {district} walata deliver karanna {amount}.",
    "delivery-time": "Samanyayen working days {days}k wage yanawa.",
    "delivery-time-unknown": "{district} walata yana dawas gana thama confirm karanna ba.",
    "delivery-one": "{product} ekak gannawa nam {district} walata delivery fee eka {amount}.",
    "capacity-matches": "Ow, {capacity} danata stock thiyenawa.",
    "capacity-missing": "Danata {capacity} ekak stock eke na. Wena capacity ekak balamuda?",
    "budget-missing": "{amount} budget ekata galapena ekak danata stock na. Wena budget ekak balamuda?",
    "unsupported-feature": "Na, {product} eke {feature} na.",
    "confirmed-feature": "Ow, {product} eke {feature} thiyenawa. {fact}",
    "cheapest-feature": "{feature} thiyena ganan aduma eka {product}. Price eka {amount}.",
    "filtered-missing": "Oya widihata galapena ekak hambune na. Wena options balamuda?",
    "compare-bank": "Compare karanna one mona {capacity} power bank ekada? Model eka thoranna, nathnam number eka ewanna (1–{count}).",
    "missing-bank": "{capacity} power bank ekak hoyaganna bari una. Model eka kiyanna puluwanda?",
    "feature-matches": "Me models wala {feature} thiyenawa.",
    "power-compare": "Wadima output eka {product} eke ({watts}). Speed eka phone ekai cable ekai anuwa wenas wenawa.",
    "power-unknown": "Hariyatama compare karanna hama model ekema output watts sadahan wela na.",
    "cheaper-alternatives": "Eeta aduwen {product} eka {amount} ta thiyenawa. Wisthara balamuda?",
    "spec-pick": "Man meka recommend karanawa. Listing eke thiyenne {spec}.",
    "pick-priority": "Oyata wadipura one mona wage features da?",
    "budget-matches": "{amount} budget ekata mewa ganna puluwan.",
    "ask-seller": "Me prashne seller ta yawannada?",
    "sent-to-seller": "Oyage request eka seller ge inbox ekata damma.",
    "seller-handoff-unconfirmed": "Me prashne seller ge inbox ekata giya da kiyala thahawuru karanna ba.",
    "seller-handoff-expired": "E offer eka expire wela. Thama udaw ona nam seller ta katha karanna illanna.",
    "seller-handoff-explicit": "Seller ta katha karanna ‘ask the seller’ kiyala ewanna.",
    "declined": "Hari, wena monawada danaganna one?",
    "partial": "Ithuru tika thama hariyatama kiyanna ba.",
    "unknown": "E detail eka ape listing eke sadahan wela na.",
    "comparison-unresolved-listing": "Oya kiwwa models deka me shop eke listing wala thiyenawa. "
                                    "Anith model eke hari listing name eka hari code eka hari denna puluwanda?",
    "seller-specs": "Ape listing eke thiyenne mehemai.",
    "in-stock": "{product} eka stock thiyenawa.",
    "out-of-stock": "{product} eka dan stock na.",
    "price": "{product} eka {amount}.",
    "price-from": "{product} eka {amount} idan thiyenawa.",
    "parcel-estimate-weight": "Pack karapu bara kochcharada kiyala hithannada? 1 g idan {limit} kg wenakan ekama weight ekak ewanna.",
    "parcel-estimate-district": "{weight} kiyala hithuwoth mona district ekatada? Ekama district ekai parcel weight ekai ekata ewanna.",
    "parcel-estimate-unavailable": "{district} walata courier charge eka confirm karanna ba. Delivery estimate ekak kiyanna ba.",
    "parcel-estimate-amount": "Pack karapu parcel eka {weight} kiyala hithuwoth, {district} walata delivery estimate eka {amount}. Checkout eke shop eken dala thiyena weight eka use karana nisa final fee eka wenas wenna puluwan.",
    "warranty": "Listing eke masa {months}ka warranty ekak sadahan wela thiyenawa.",
}


def conversation_text(key, language, **values):
    if language == "si-Latn":
        return ROMANIZED_SHOP_TEXT.get(key, CONVERSATION_TEXT[key][1]).format(**values)
    return CONVERSATION_TEXT[key][{"en": 0, "si": 1, "ta": 2}.get(language, 0)].format(**values)


# Keep buttons usable in all three languages without calling the AI provider.
LABELS = {
    "Order this": ("ඇණවුම් කරන්න", "ஆர்டர் செய்ய"),
    "Add to cart": ("Cart එකට දාන්න", "கூடையில் சேர்க்க"),
    "More photos": ("තවත් ඡායාරූප", "மேலும் படங்கள்"),
    "View photo": ("ඡායාරූපය බලන්න", "படம் பார்க்க"),
    "More options": ("තවත් විකල්ප", "மேலும் தேர்வுகள்"),
    "Show similar": ("සමාන ඒවා", "ஒத்த பொருட்கள்"),
    "Compare similar": ("සසඳන්න", "ஒப்பிடவும்"),
    "Reviews": ("සමාලෝචන", "மதிப்புரைகள்"),
    "Delivery fee?": ("බෙදාහැරීමේ ගාස්තු", "விநியோகக் கட்டணம்"),
    "Browse products": ("නිෂ්පාදන බලන්න", "பொருட்கள் பார்க்க"),
    "Back to product": ("නිෂ්පාදනයට යන්න", "பொருளுக்குத் திரும்ப"),
    "Choose an action": ("විකල්පයක් තෝරන්න", "தேர்வை எடுக்கவும்"),
    "Choose product": ("නිෂ්පාදනය තෝරන්න", "பொருளைத் தேர்வு செய்"),
    "Browse categories": ("කාණ්ඩ බලන්න", "வகைகள் பார்க்க"),
    "Choose option": ("විකල්පයක් තෝරන්න", "தேர்வை எடுக்கவும்"),
    "Confirm order": ("ඇණවුම තහවුරු කරන්න", "ஆர்டரை உறுதிப்படுத்து"),
    "Change details": ("විස්තර වෙනස් කරන්න", "விவரங்களை மாற்று"),
    "Cash on delivery": ("ලැබුණු විට ගෙවන්න", "பெறும்போது செலுத்து"),
    "Full bank transfer": ("සම්පූර්ණ බැංකු ගෙවීම", "முழு வங்கி பரிமாற்றம்"),
    "Part bank transfer": ("අර්ධ බැංකු ගෙවීම", "பகுதி வங்கி பரிமாற்றம்"),
    "Checkout": ("ඇණවුම ඉදිරියට", "ஆர்டரை தொடரவும்"),
    "Cancel": ("අවලංගු කරන්න", "ரத்து செய்யவும்"),
    "Keep shopping": ("තව මිලදී ගන්න", "தொடர்ந்து வாங்கு"),
    "Skip": ("මඟ හරින්න", "தவிர்க்கவும்"),
    "Order status": ("ඇණවුමේ තත්ත්වය", "ஆர்டர் நிலை"),
    "Another order": ("තවත් ඇණවුමක්", "மற்றொரு ஆர்டர்"),
    "Cancel order": ("ඇණවුම අවලංගු කරන්න", "ஆர்டரை ரத்துசெய்"),
    "Add to my order": ("ඇණවුමට එක් කරන්න", "ஆர்டரில் சேர்க்க"),
    "Separate order": ("වෙනම ඇණවුමක්", "தனி ஆர்டர்"),
    "Ask seller": ("කඩෙන් අහන්න", "கடையிடம் கேள்"),
}


def language_prompt():
    return _buttons(
        "Choose your language.\nඔබේ භාෂාව තෝරන්න.\nஉங்கள் மொழியைத் தேர்ந்தெடுக்கவும்.",
        [(label, {"text": label, "language": code}) for code, label in LANGUAGES.items()],
    )


def _label(text, language):
    translations = LABELS.get(text)
    if translations and language in ("si", "ta"):
        return translations[language == "ta"]
    return text


def selected_action(message, menu):
    # Use the latest server-generated choices, never the customer-supplied title.
    interactive = message.get("interactive") or {}
    kind = interactive.get("type")
    if kind not in {"button_reply", "list_reply"}:
        return None
    action_id = (interactive.get(kind) or {}).get("id")
    return menu.get(action_id) if isinstance(action_id, str) else None


def product_photos(product):
    # Use seller-published images only. No file is downloaded by Vendly here.
    urls = [item.get("url") for item in product.get("media", []) if item.get("type", "image") == "image"]
    urls.extend(item.get("imageUrl") for item in product.get("variants", []))
    photos = []
    for url in dict.fromkeys(urls):
        if not isinstance(url, str) or not url:
            continue
        try:
            parts = urlsplit(url)
            if (parts.scheme != "https" or not parts.hostname or "." not in parts.hostname
                    or parts.username or parts.password or parts.hostname.endswith(".local")):
                continue
            try:
                if not ip_address(parts.hostname).is_global:
                    continue
            except ValueError:
                pass
        except ValueError:
            continue
        photos.append(url)
    return photos


def _money(minor):
    return f"LKR {minor // 100:,}.{minor % 100:02d}"


@lru_cache(maxsize=48)
def _comparison_font_path(script):
    font_root = Path("/usr/share/fonts")
    pattern = {
        "si": "NotoSansSinhala*.ttf",
        "ta": "NotoSansTamil*.ttf",
        "default": "DejaVuSans.ttf",
    }[script]
    paths = list(font_root.rglob(pattern)) if font_root.exists() else []
    return str(paths[0]) if paths else None


@lru_cache(maxsize=48)
def _comparison_font(size, script):
    paths = [_comparison_font_path(script)]
    if script != "default" and not paths[0]:
        paths = [_comparison_font_path("default")]
    for path in paths:
        if not path:
            continue
        try:
            return ImageFont.truetype(path, size=size, layout_engine=ImageFont.Layout.RAQM)
        except (OSError, ValueError):
            continue
    return ImageFont.load_default(size=size)


def _comparison_text_font(text, size):
    if any("\u0d80" <= char <= "\u0dff" for char in text):
        return _comparison_font(size, "si")
    if any("\u0b80" <= char <= "\u0bff" for char in text):
        return _comparison_font(size, "ta")
    return _comparison_font(size, "default")


def _comparison_cell_lines(draw, text, width, size):
    clean = " ".join(str(text or "-").replace("|", " ").split())[:220]
    font = _comparison_text_font(clean, size)
    lines, current = [], ""
    for word in clean.split():
        candidate = f"{current} {word}".strip()
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or ["-"], font


def comparison_grid(products, markdown):
    count = len(products)
    parsed_rows = []
    for line in str(markdown or "").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [re.sub(r"[*_`]", "", value.strip()) for value in line.strip().strip("|").split("|")]
        if len(cells) != count + 1 or all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells):
            continue
        parsed_rows.append(cells)
    # Match the source columns before attaching model values to catalogue products.
    def column_name(value):
        return " ".join(re.sub(r"[*_`]", "", value).casefold().split())

    names = [column_name(item.get("name", "")) for item in products]
    technical = []
    if parsed_rows and [column_name(cell) for cell in parsed_rows[0][1:]] == names:
        # Drop a generated row if a figure came from the wrong product column.
        figures = [numeric_values(f"{p.get('description') or ''} {p.get('aiDescription') or ''}") for p in products]
        technical = [
            row for row in parsed_rows[1:]
            if not re.search(
                r"\b(?:price|cost|warranty|stock|inventory|availability)\b|මිල|වගකීම|තොග|விலை|உத்தரவாதம்|கையிருப்பு",
                row[0], re.I,
            )
            and any(cell not in {"", "-", "—", "–"} for cell in row[1:])
            and all(numeric_values(cell) <= source for cell, source in zip(row[1:], figures))
        ]

    # Add clearly stated specs that a short AI response may have missed.
    labels = {row[0].casefold() for row in technical}
    for row in comparison_feature_rows(products):
        aliases = {row[0].casefold()}
        if row[0] == "Bluetooth connectivity":
            aliases.update(("bluetooth", "bluetooth version"))
        if row[0] == "Battery life":
            aliases.update(("playback time", "playback", "runtime"))
        if row[0] == "Water resistance":
            aliases.add("ip rating")
        if not aliases & labels:
            technical.append(row)

    prices = [_money(item["sellingPriceMinor"]) if item.get("sellingPriceMinor") is not None else "-" for item in products]
    warranties = []
    for item in products:
        months = item.get("warrantyPeriodMonths")
        warranties.append(f"{months} {'month' if months == 1 else 'months'}" if months else "-")

    return [["Price", *prices], ["Warranty", *warranties], *technical[:12]]


# shortcut: recognize explicit English spec phrases when AI is unavailable, extend when seller formats require it.
_COMPARISON_SPECS = {
    "Bluetooth connectivity": r"\bBluetooth(?:\s+(?:version\s*)?[:v]?\s*\d+(?:\.\d+){0,2})?",
    "Battery life": (
        r"\b(?:battery life|playback(?: time)?|runtime)\s*(?:of|:)?\s*(?:up to\s+)?"
        r"\d+(?:\.\d+)?\s*(?:hours?|hrs?|h)\b"
        r"(?: with ANC (?:on|off))?|\b(?:up to\s+)?\d+(?:\.\d+)?\s*(?:hours?|hrs?|h)\s+(?:of\s+)?(?:playback|battery life|runtime)\b"
    ),
    "Battery capacity": r"\b[\d,]+(?:\.\d+)?\s*mAh\b",
    "Charging power": r"\b\d+(?:\.\d+)?\s*W\b",
    "SIM": r"\b(?:nano[- ]?|micro[- ]?)?SIM (?:slot|card|support)\b",
    "Calling": r"\bBluetooth calling(?: requires a paired phone)?\b",
    "Charging time": (
        r"\b(?:full charge|charging time|recharge time|charges? fully)\s*(?:in|of|:)?\s*"
        r"(?:up to\s+|about\s+)?\d+(?:\.\d+)?\s*(?:minutes?|mins?|hours?|hrs?|h)\b"
    ),
    "Charging port": r"\b(?:USB[- ]?C|Micro[- ]?USB)\s+charg(?:ing|er)\b",
    "Water resistance": r"\bIP(?:[0-6]|X)[0-9]K?\b",
    "Technologies": r"\b(?:active noise cancellation|adaptive noise cancellation|ANC|ENC|LDAC|aptX|AAC|multipoint|touch controls)\b",
}


def comparison_feature_rows(products):
    """Extract short, explicit specs from each seller description."""
    descriptions = [
        "\n".join(str(item.get(field) or "") for field in ("description", "aiDescription"))
        for item in products
    ]
    rows = []
    for label, pattern in _COMPARISON_SPECS.items():
        values = []
        for description in descriptions:
            matches = []
            for clause in re.split(r"[;!?\n]+|\.\s+", description):
                # Keep claims with negation or conditions out of the simple fallback.
                if re.search(r"\b(?:no|not|without|unsupported|lacks?|only if|optional|except|sold separately)\b", clause, re.I):
                    continue
                matches.extend(match.group() for match in re.finditer(pattern, clause, re.I))
            values.append(", ".join(dict.fromkeys(matches[:3])) or "-")
        if any(value != "-" for value in values):
            rows.append([label, *values])
    return rows


def render_comparison_image(products, markdown="", language="en"):
    products = [item for item in (products or [])[:4] if item.get("name")]
    if len(products) < 2:
        return None
    image_text = " ".join([
        str(markdown or ""),
        *(str(item.get("name") or "") for item in products),
        *(str(item.get("description") or item.get("aiDescription") or "") for item in products),
    ])
    if language in {"si", "ta"} and not _comparison_font_path(language):
        return None
    if any("\u0d80" <= char <= "\u0dff" for char in image_text) and not _comparison_font_path("si"):
        return None
    if any("\u0b80" <= char <= "\u0bff" for char in image_text) and not _comparison_font_path("ta"):
        return None

    rows = comparison_grid(products, markdown)
    if not rows:
        return None
    margin, label_width = 36, 220
    product_width = 420 if len(products) == 2 else 315
    width = margin * 2 + label_width + product_width * len(products)
    padding, header_top = 20, 156
    probe = Image.new("RGB", (width, 1), "white")
    draw = ImageDraw.Draw(probe)
    prepared = []
    feature_label = {"si": "විශේෂාංග", "ta": "அம்சம்"}.get(language, "Feature")
    header_lines, _ = _comparison_cell_lines(draw, feature_label, label_width - padding * 2, 26)
    header_cells = [header_lines] + [
        _comparison_cell_lines(draw, item["name"], product_width - padding * 2, 25)[0]
        for item in products
    ]
    header_height = max(94, max(len(lines) for lines in header_cells) * 38 + padding * 2)
    for row in rows:
        cell_lines = [_comparison_cell_lines(draw, value, label_width - padding * 2, 23)[0]
                      for value in row]
        value_lines = [
            _comparison_cell_lines(draw, value, product_width - padding * 2, 22)[0]
            for value in row[1:]
        ]
        prepared.append((cell_lines, value_lines,
                         max(76, max(map(len, cell_lines + value_lines)) * 34 + padding * 2)))
    height = header_top + header_height + sum(item[2] for item in prepared) + 54
    image = Image.new("RGB", (width, height), "#f2f6fb")
    draw = ImageDraw.Draw(image)
    title = {"si": "නිෂ්පාදන සංසන්දනය", "ta": "தயாரிப்பு ஒப்பீடு"}.get(language, "Product comparison")
    title_font = _comparison_font(36, "si" if language == "si" else "ta" if language == "ta" else "default")
    draw.text((margin, 48), title, font=title_font, fill="#12324a")

    x0, y0 = margin, header_top
    columns = [label_width, *([product_width] * len(products))]
    draw.rectangle((x0, y0, x0 + sum(columns), y0 + header_height), fill="#0c4a6e")
    x = x0
    for index, column_width in enumerate(columns):
        text = feature_label if index == 0 else products[index - 1]["name"]
        lines, font = _comparison_cell_lines(draw, text, column_width - padding * 2, 26 if index == 0 else 25)
        for line_index, line in enumerate(lines):
            draw.text((x + padding, y0 + padding + line_index * 38), line, font=font, fill="white")
        x += column_width
    y = y0 + header_height
    for row_index, (labels, values, row_height) in enumerate(prepared):
        draw.rectangle((x0, y, x0 + sum(columns), y + row_height),
                       fill="white" if row_index % 2 == 0 else "#eaf1f8")
        x = x0
        for index, column_width in enumerate(columns):
            text_lines = labels[0] if index == 0 else values[index - 1]
            text = " ".join(text_lines)
            if index == 0:
                font = _comparison_text_font(text, 23)
                fill = "#17496b"
            else:
                font = _comparison_text_font(text, 22)
                fill = "#23384b"
            for line_index, line in enumerate(text_lines):
                draw.text((x + padding, y + padding + line_index * 34), line, font=font, fill=fill)
            x += column_width
        draw.line((x0, y + row_height, x0 + sum(columns), y + row_height), fill="#d2deea", width=2)
        y += row_height

    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def order_receipts(order, shop):
    # Only queue fields printed on the receipt. Checkout also holds bank and contact details.
    items = [
        {key: item[key] for key in ("name", "quantity", "unitPriceMinor", "lineTotalMinor")}
        | {"size": item.get("size", "")}
        for item in order["items"]
    ]
    summary = {key: order.get(key, 0) for key in (
        "subtotalMinor", "deliveryFeeMinor", "discountTotalMinor", "taxTotalMinor", "totalAmountMinor",
    )}
    pages = [items[i:i + 8] for i in range(0, len(items), 8)]
    return [{"receipt": {**summary, "shop": shop or "Vendly", "orderNumber": order["orderNumber"],
                         "method": order.get("paymentMethod", "cod"), "items": page,
                         "page": index, "pages": len(pages)}} for index, page in enumerate(pages, 1)]


def render_order_receipt(receipt):
    width = 1080
    probe = ImageDraw.Draw(Image.new("RGB", (width, 1)))
    rows = []
    for item in receipt["items"]:
        name = item["name"] + (f" · {item['size']}" if item["size"] else "")
        lines, font = _comparison_cell_lines(probe, name, 710, 30)
        rows.append((lines, font, item))
    height = 650 + sum(84 + 42 * len(lines) for lines, _, _ in rows)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    ink, muted, blue = "#102e42", "#49657a", "#085a64"

    def label(x, y, text, size=28, color=ink, right=False, font=None):
        font = font or _comparison_text_font(text, size)
        if right:
            x -= draw.textlength(text, font=font)
        draw.text((x, y), text, font=font, fill=color)

    draw.rectangle((0, 0, width, 200), fill=ink)
    label(50, 28, "ORDER RECEIPT", 27, "#88e7d5")
    label(1030, 28, f"{receipt['page']} / {receipt['pages']}", 25, "white", True)
    label(50, 75, receipt["orderNumber"], 48, "white")
    label(50, 145, receipt["shop"][:50], 26, "white")
    label(50, 228, "ITEM   /   QTY × UNIT PRICE", 23, muted)
    label(1030, 228, "AMOUNT", 23, muted, True)
    y = 280
    for lines, font, item in rows:
        label(1030, y, _money(item["lineTotalMinor"]), 27, ink, True)
        for line in lines:
            label(50, y, line, font=font)
            y += 42
        label(50, y, f"{item['quantity']} × {_money(item['unitPriceMinor'])}", 25, muted)
        draw.line((50, y + 56, 1030, y + 56), fill="#d4e1e6", width=2)
        y += 84
    for title, key in (("Order subtotal", "subtotalMinor"), ("Discount", "discountTotalMinor"),
                       ("Delivery", "deliveryFeeMinor"), ("Tax", "taxTotalMinor")):
        if not receipt[key] and title in {"Tax", "Discount"}:
            continue
        label(50, y, title, 26, muted)
        label(1030, y, ("− " if title == "Discount" else "") + _money(receipt[key]), 26, ink, True)
        y += 44
    draw.rounded_rectangle((34, y + 10, 1046, y + 92), radius=14, fill="#e0f6f1")
    label(50, y + 28, "Order total", 33, blue)
    label(1030, y + 28, _money(receipt["totalAmountMinor"]), 33, blue, True)
    method = {"cod": "Cash on delivery", "deposit": "Part bank transfer"}.get(receipt["method"], "Bank transfer")
    label(50, y + 120, f"{method}   ·   Order confirmation only. Payment is verified separately.", 23, muted)
    output = io.BytesIO()
    image.crop((0, 0, width, y + 190)).save(output, format="PNG")
    return output.getvalue()


def _interactive(kind, text, action, menu=None, header=None, fallback=None):
    message = {"type": kind, "body": {"text": text}, "action": action}
    if header:
        message["header"] = header
    return {"interactive": message, "menu": menu or {}, "fallback": fallback or text}


def _buttons(text, options, *, image="", fallback=None, language="en"):
    if not text or len(text) > 1024:
        return fallback or text
    choices = {secrets.token_hex(12): item for _, item in options}
    buttons = [
        {"type": "reply", "reply": {"id": key, "title": _label(title, language)[:20]}}
        for key, (title, _) in zip(choices, options)
    ]
    header = {"type": "image", "image": {"link": image}} if image else None
    return _interactive("button", text, {"buttons": buttons}, choices, header, fallback)


def _list(text, label, entries, fallback, *, language="en"):
    if not entries or not text or len(text) > 1024:
        return fallback
    choices = {secrets.token_hex(12): action for _, _, action in entries}
    rows = []
    for key, (title, detail, _) in zip(choices, entries):
        row = {"id": key, "title": _label(title, language)[:24]}
        if detail:
            row["description"] = detail[:72]
        rows.append(row)
    return _interactive("list", text, {"button": _label(label, language)[:20], "sections": [{"rows": rows}]},
                        choices, fallback=fallback)


def _review_text(response, language):
    reviews = response.get("reviews") or []
    if not reviews:
        return ""
    summary = response.get("reviewSummary") or {}
    rating = summary.get("averageRating", 0)
    count = summary.get("reviewCount", len(reviews))
    blocks = [f"*{_label('Reviews', language)}* · {rating:.1f}/5 ({count})"]
    # Use only approved review text from the shared bot response.
    blocks.extend(
        f"*{review['rating']}/5*\n{review.get('reviewText') or '★'}"
        for review in reviews
    )
    return "\n\n".join(blocks)


def _product_reply(response, text, storefront, action, language):
    product = response["product"]
    pick_product = {"text": "show selected product", "productId": product["id"]}
    order = {**pick_product, "text": "I want to order"}
    photos = product_photos(product)
    options = [
        ("Show similar", "", {**pick_product, "text": "show similar products"}),
        ("Compare similar", "", {**pick_product, "text": "compare similar products"}),
        ("Reviews", "", {**pick_product, "text": "show product reviews"}),
        ("Delivery fee?", "", {"text": "delivery fee"}),
    ]
    variants = product.get("variants") or []
    if variants:
        options.insert(0, ("Add to cart", "", order))
    if action.get("productOptions"):
        return _list(
            f"*{product['name']}*", "Choose an action",
            [*options, ("Browse products", "", {"text": "show products"}),
             ("Back to product", "", pick_product)],
            "Type 'show similar products', 'compare similar products', 'reviews', or 'delivery fee'.",
            language=language,
        )

    if (action.get("showPhotos") or "photoIndex" in action) and photos:
        # Keep the product card buttons usable after resending the gallery.
        return {"photos": photos, "preserveMenu": True}

    if response["action"] == "product-answer":
        if variants:
            options[0] = ("Order this", "", order)
        if response.get("handoffOfferId"):
            options.insert(0, ("Ask seller", "", {
                "text": "ask the seller", "sellerHandoff": response["handoffOfferId"],
            }))
        menu_text = text if len(text) <= 1024 else f"*{product['name']}*"
        reply = _list(menu_text, "Choose an action", options, text, language=language)
        if menu_text != text:
            reply["followups"] = [{"text": text}]
        return reply

    prices = {variant["sellingPriceMinor"] for variant in variants if variant.get("sellingPriceMinor")}
    price = min(prices) if prices else product.get("sellingPriceMinor", 0)
    price_label = ("From " if len(prices) > 1 else "") + _money(price)
    facts = ["In stock" if variants else "Out of stock"]
    warranty = product.get("warrantyPeriodMonths")
    if warranty:
        facts.append(f"Warranty: {warranty} {'month' if warranty == 1 else 'months'}")
    product_link = ""
    if product.get("shortCode"):
        product_link = f"{storefront.split('/s/', 1)[0]}/p/{quote(product['shortCode'], safe='')}"
    detail = f"*{product['name']}*\n*{price_label}*\n" + " · ".join(facts)
    if product_link:
        detail += f"\n\nFull details: {product_link}"

    buttons = [("Order this", order)] if variants else []
    if photos:
        buttons.append((
            "More photos" if len(photos) > 1 else "View photo", {**pick_product, "showPhotos": True},
        ))
    buttons.append(("More options", {**pick_product, "productOptions": True}))

    # Keep long seller descriptions and review text intact in ordinary WhatsApp messages.
    description = product.get("description") or product.get("aiDescription") or ""
    reviews = _review_text(response, language)
    reply = _buttons(detail, buttons, image=photos[0] if photos else "", language=language,
                     fallback=detail + (f"\n{photos[0]}" if photos else ""))
    if isinstance(reply, str):
        reply = {"fallback": reply}
    reply["followups"] = (
        [{"text": description}] if description else []
    ) + [{"photo": photo} for photo in photos[1:]] + ([{"text": reviews}] if reviews else [])
    return reply


def format_reply(response, text, body, storefront, action=None):
    # Keep checkout state and amount validation in the existing storefront bot.
    state = response.get("state")
    language = response.get("language", "en")
    product = response.get("product") or {}
    if response.get("action") == "checkout-delivery-unavailable":
        return text
    if state == "awaiting-confirmation" and response.get("action") == "confirm-order":
        return _buttons(text, [
            ("Confirm order", {"text": "confirm order"}),
            ("Change details", {"text": "change order"}),
        ], language=language)
    if state == "choosing-payment":
        options = [
            ("Cash on delivery", {"text": "cash on delivery"}),
            ("Full bank transfer", {"text": "full bank transfer"}),
            ("Part bank transfer", {"text": "half bank transfer"}),
        ]
        return _buttons(text, options[:1] if text.startswith("This store currently accepts cash on delivery.") else options, language=language)
    if state == "awaiting-item-quantity":
        return _list(text, "Choose option", [
            ("1", "", {"text": "1"}), ("2", "", {"text": "2"}), ("3", "", {"text": "3"}),
            ("Cancel", "", {"text": "cancel"}),
        ], text, language=language)
    if state == "awaiting-variant":
        variants = list(dict.fromkeys(
            str(variant.get("size") or variant.get("sku") or "") for variant in product.get("variants", [])
        ))
        entries = [(variant, "", {"text": variant}) for variant in variants if variant][:10]
        return _list(text, "Choose option", entries, text, language=language)
    if state == "choosing-order-merge":
        return _buttons(text, [
            ("Add to my order", {"text": "add to my order"}), ("Separate order", {"text": "separate order"}),
        ], language=language)
    if state == "completed" and "order-status" in response.get("suggestions", []):
        return _buttons(text, [
            ("Order status", {"text": "where is my order"}), ("Another order", {"text": "another order"}),
            ("Cancel order", {"text": "cancel my order"}),
        ], language=language)
    if state != "browsing":
        if "skip" in response.get("suggestions", []):
            return _buttons(text, [("Skip", {"text": "skip"})], language=language)
        return text

    if response.get("handoffOfferId") and not product:
        return _buttons(text, [
            ("Ask seller", {"text": "ask the seller", "sellerHandoff": response["handoffOfferId"]}),
        ], language=language)

    if response.get("action") in {"show-product", "product-answer"} and product.get("id"):
        return _product_reply(response, text, storefront, action or {}, language)

    if response.get("action") == "show-reviews" and product.get("id"):
        reviews = _review_text(response, language)
        reply = _buttons(text, [
            ("Back to product", {"text": "show selected product", "productId": product["id"]}),
        ], language=language)
        if reviews:
            if isinstance(reply, str):
                reply = {"fallback": reply}
            reply["followups"] = [{"text": reviews}]
        return reply


    if response.get("cartSummary") and response.get("action") in {"show-cart", "start-order"}:
        return _buttons(text, [
            ("Checkout", {"text": "that's all"}),
            ("Keep shopping", {"text": "show products"}),
        ], fallback=text + "\nReply 'that's all' to check out.", language=language)

    products = [item for item in response.get("products") or [] if item.get("id") and item.get("name")]
    categories = response.get("categories") or []
    greeting = body.casefold().strip(" !.") in GREETINGS
    if greeting:
        categories = categories or list(dict.fromkeys(item["categoryName"] for item in products if item.get("categoryName")))
        text = {
            "en": "What would you like to shop for?",
            "si": "ඔබට මිලදී ගැනීමට අවශ්‍ය මොනවාද?",
            "ta": "நீங்கள் என்ன வாங்க விரும்புகிறீர்கள்?",
        }.get(language, text)
    if categories or products:
        entries = (
            [(name, "", {"text": name}) for name in categories]
            if categories else [
                (item["name"], _money(item.get("sellingPriceMinor", 0)),
                 {"text": "show selected product", "productId": item["id"]}) for item in products
            ]
        )
        if len(entries) > 10:
            text += f"\nShowing 10 options. Type a name or browse all: {storefront}#catalog"
        entries = entries[:10]
        fallback = text + "\n\n" + "\n".join(f"• {title}" for title, _, _ in entries)
        menu_label = "Browse categories" if categories else "Choose product"
        if len(text) > 1024:
            reply = _list(_label(menu_label, language), menu_label, entries, fallback, language=language)
            reply["followups"] = [{"text": text}]
            return reply
        return _list(text, menu_label, entries, fallback, language=language)
    return text
