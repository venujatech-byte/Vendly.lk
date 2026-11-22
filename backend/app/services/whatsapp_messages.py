import secrets
from ipaddress import ip_address
from urllib.parse import quote, urlsplit

GREETINGS = {"hi", "hello", "hey", "good morning", "good afternoon", "good evening", "ayubowan", "vanakkam"}
LANGUAGES = {"en": "English", "si": "සිංහල", "ta": "தமிழ்"}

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
    if product.get("weightGrams"):
        facts.append(f"{product['weightGrams']} g")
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
