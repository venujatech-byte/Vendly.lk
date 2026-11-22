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


def product_photo(product):
    # Use seller-published images only. No file is downloaded by Vendly here.
    urls = [item.get("url") for item in product.get("media", []) if item.get("type", "image") == "image"]
    urls.extend(item.get("imageUrl") for item in product.get("variants", []))
    for url in urls:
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
        return url
    return ""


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


def format_reply(response, text, body, storefront):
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
        photo = product_photo(product)
        variants = product.get("variants") or []
        prices = {variant["sellingPriceMinor"] for variant in variants if variant.get("sellingPriceMinor")}
        price = min(prices) if prices else product.get("sellingPriceMinor", 0)
        price_label = ("From " if len(prices) > 1 else "") + _money(price)
        description = " ".join(str(product.get("description") or product.get("aiDescription") or "").split())[:550]
        # Preserve the answer when a customer asks a specific product question.
        answer = "" if text.startswith("Here are the details for ") else text
        detail = "\n\n".join(filter(None, [f"*{product['name']}*\n{price_label}", answer, description]))
        if product.get("shortCode"):
            origin = storefront.split("/s/", 1)[0]
            detail += f"\nMore details: {origin}/p/{quote(product['shortCode'], safe='')}"
        order = [("Order now", {"text": "I want to order", "productId": product["id"]})] if variants else []
        options = order + [
            ("Compare similar", {"text": "show similar products"}),
            ("Browse products", {"text": "show products"}),
        ]
        fallback = detail + (f'\nReply "I want to order {product["name"]}" to choose a quantity.' if order else "")
        if photo:
            fallback = f"{fallback}\n\nProduct photo: {photo}"
        return _buttons(detail, options, image=photo, fallback=fallback)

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
