import re
import secrets
from ipaddress import ip_address
from urllib.parse import quote, urlsplit

GREETINGS = {"hi", "hello", "hey", "good morning", "good afternoon", "good evening", "ayubowan", "vanakkam"}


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


def _buttons(text, options, *, image="", fallback=None):
    if not text or len(text) > 1024:
        return fallback or text
    choices = {secrets.token_hex(12): item for _, item in options}
    buttons = [
        {"type": "reply", "reply": {"id": key, "title": title}}
        for key, (title, _) in zip(choices, options)
    ]
    header = {"type": "image", "image": {"link": image}} if image else None
    return _interactive("button", text, {"buttons": buttons}, choices, header, fallback)


def _list(text, label, entries, fallback):
    if not entries or not text or len(text) > 1024:
        return fallback
    choices = {secrets.token_hex(12): action for _, _, action in entries}
    rows = []
    for key, (title, detail, _) in zip(choices, entries):
        row = {"id": key, "title": title[:24]}
        if detail:
            row["description"] = detail[:72]
        rows.append(row)
    return _interactive("list", text, {"button": label, "sections": [{"rows": rows}]}, choices, fallback=fallback)


def _excerpt(text, limit):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return (text[:limit].rsplit(" ", 1)[0] or text[:limit]).rstrip(",;:") + "…"


def _product_reply(product, text, storefront, action):
    pick_product = {"text": "show selected product", "productId": product["id"]}
    link = f"{storefront.split('/s/', 1)[0]}/p/{quote(product['shortCode'], safe='')}" if product.get("shortCode") else ""
    photos = product_photos(product)
    if action.get("productOptions"):
        rows = [
            ("Show similar", "Browse alternatives", {**pick_product, "text": "show similar products"}),
            ("Compare similar", "Compare prices, warranty and stock", {**pick_product, "text": "compare similar products"}),
            ("Reviews", "Read approved buyer reviews", {**pick_product, "text": "show product reviews"}),
            ("Delivery fee?", "Check the courier charge for your district", {"text": "delivery fee"}),
            ("Browse products", "", {"text": "show products"}),
            ("Back to product", "", pick_product),
        ]
        return _list(f"*{product['name']}*\nChoose what you would like to see.", "Choose an action", rows,
                     "Type 'show similar products', 'compare similar products', 'reviews', or 'delivery fee'.")

    if "photoIndex" in action and photos:
        index = min(action["photoIndex"], len(photos) - 1)
        buttons = []
        if index > 0:
            buttons.append(("Previous photo", {**pick_product, "photoIndex": index - 1}))
        if index + 1 < len(photos):
            buttons.append(("Next photo", {**pick_product, "photoIndex": index + 1}))
        buttons.append(("Back to product", pick_product))
        title = f"*{product['name']}*\nPhoto {index + 1} of {len(photos)}"
        return _buttons(title, buttons, image=photos[index], fallback=f"{title}\n{photos[index]}")

    variants = product.get("variants") or []
    prices = {variant["sellingPriceMinor"] for variant in variants if variant.get("sellingPriceMinor")}
    price = min(prices) if prices else product.get("sellingPriceMinor", 0)
    price_label = ("From " if len(prices) > 1 else "") + _money(price)
    description = str(product.get("description") or product.get("aiDescription") or "")
    description = re.split(r"\bproduct overview\s*:\s*", description, maxsplit=1, flags=re.I)[-1]
    description = re.split(r"\b(?:key highlights|key features|specifications)\s*:", description, maxsplit=1, flags=re.I)[0].strip()
    first_sentence = re.split(r"(?<=[.!?])\s+", description, maxsplit=1)[0]

    facts = ["In stock" if variants else "Out of stock"]
    warranty = product.get("warrantyPeriodMonths")
    if warranty:
        facts.append(f"Warranty: {warranty} {'month' if warranty == 1 else 'months'}")
    # Keep the shop facts prominent and use the public product page for the full description.
    detail = f"*{product['name']}*\n*{price_label}*\n" + " · ".join(facts)
    answer = "" if text.startswith("Here are the details for ") else _excerpt(text, 250)
    for part in (answer, _excerpt(first_sentence, 175), f"Full details: {link}" if link else ""):
        if part and part not in detail:
            detail += f"\n\n{part}"

    options = []
    if variants:
        options.append(("Order this", {**pick_product, "text": "I want to order"}))
    if photos:
        options.append(("More photos" if len(photos) > 1 else "View photo",
                        {**pick_product, "photoIndex": 1 if len(photos) > 1 else 0}))
    options.append(("More options", {**pick_product, "productOptions": True}))
    fallback = detail + (f'\nReply "I want to order {product["name"]}" to choose a quantity.' if variants else "")
    if photos:
        fallback += f"\n\nProduct photo: {photos[0]}"
    return _buttons(detail, options, image=photos[0] if photos else "", fallback=fallback)


def format_reply(response, text, body, storefront, action=None):
    # Keep checkout state and amount validation in the existing storefront bot.
    state = response.get("state")
    product = response.get("product") or {}
    if state == "awaiting-confirmation" and response.get("action") == "confirm-order":
        return _buttons(text, [
            ("Confirm order", {"text": "confirm order"}),
            ("Change details", {"text": "change order"}),
        ])
    if state == "choosing-payment":
        options = [
            ("Cash on delivery", {"text": "cash on delivery"}),
            ("Full bank transfer", {"text": "full bank transfer"}),
            ("Part bank transfer", {"text": "half bank transfer"}),
        ]
        return _buttons(text, options[:1] if text.startswith("This store currently accepts cash on delivery.") else options)
    if state == "awaiting-item-quantity":
        return _buttons(text, [
            ("1", {"text": "1"}), ("2", {"text": "2"}), ("Cancel", {"text": "cancel"}),
        ])
    if state == "awaiting-variant":
        variants = list(dict.fromkeys(
            str(variant.get("size") or variant.get("sku") or "") for variant in product.get("variants", [])
        ))
        entries = [(variant, "", {"text": variant}) for variant in variants if variant][:10]
        return _list(text, "Choose option", entries, text)
    if state != "browsing":
        return text

    if response.get("action") == "show-product" and product.get("id"):
        return _product_reply(product, text, storefront, action or {})

    if response.get("action") == "show-reviews" and product.get("id"):
        summary = response.get("reviewSummary") or {}
        count = summary.get("reviewCount", 0)
        if count:
            text += f"\n\n*{summary['averageRating']:.1f}/5* · {count} {'review' if count == 1 else 'reviews'}"
        for review in (response.get("reviews") or [])[:3]:
            comment = _excerpt(review.get("reviewText") or "Rating only.", 130)
            text += f"\n\n*{review['rating']}/5*\n{comment}"
        return _buttons(text, [
            ("Back to product", {"text": "show selected product", "productId": product["id"]}),
        ])

    if response.get("action") == "product-answer":
        # Separate the supplied product details from uncertainty and handoff copy.
        return (text.replace(" If that does not answer", "\n\nIf that does not answer")
                .replace(" One of our agents will contact", "\n\nOne of our agents will contact"))

    if response.get("cartSummary") and response.get("action") in {"show-cart", "start-order"}:
        return _buttons(text, [
            ("Checkout", {"text": "that's all"}),
            ("Keep shopping", {"text": "show products"}),
        ], fallback=text + "\nReply 'that's all' to check out.")

    products = [item for item in response.get("products") or [] if item.get("id") and item.get("name")]
    categories = response.get("categories") or []
    greeting = body.casefold().strip(" !.") in GREETINGS
    if greeting:
        categories = categories or list(dict.fromkeys(item["categoryName"] for item in products if item.get("categoryName")))
        text = "What would you like to shop for?"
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
        return _list(text, "Browse categories" if categories else "Choose product", entries, fallback)
    return text
