"""Streamlined inline keyboards and strongly-typed callback data for SmartShop AI."""

from __future__ import annotations

from typing import Sequence

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.models import (
    ORDER_STATUS_META,
    ORDER_STATUSES,
    PREORDER_STATUS_LABELS,
    CartItem,
    OrderRecord,
    Product,
)


# ---------------------------------------------------------------------------
# CallbackData definitions
# ---------------------------------------------------------------------------
class NavCallback(CallbackData, prefix="nav"):
    action: str  # main_menu


class ProductCallback(CallbackData, prefix="prod"):
    action: str  # menu, list, view, refresh
    product_id: str = ""
    page: int = 0
    sale_type: str = "ALL"  # ALL, READY, PREORDER


class CartCallback(CallbackData, prefix="cart"):
    action: str  # view, add, inc, dec, remove, clear, checkout
    product_id: str = ""
    sale_type: str = "ALL"


class PaymentCallback(CallbackData, prefix="pay"):
    method: str  # cash, card


class OrderCallback(CallbackData, prefix="ord"):
    action: str  # start, select, qty_inc, qty_dec, add_to_cart, confirm, submit, cancel, refresh, noop
    product_id: str = ""
    page: int = 0
    sale_type: str = "ALL"


class OrderStatusCallback(CallbackData, prefix="ost"):
    action: str  # list, view, set, pay_confirm
    order_id: str = ""
    status: str = "all"
    page: int = 0


class AICallback(CallbackData, prefix="ai"):
    action: str  # mode, reset, stop
    mode: str = ""


class AdCallback(CallbackData, prefix="ad"):
    action: str  # platform, tone, restart
    value: str = ""


class ReportCallback(CallbackData, prefix="rep"):
    period: str  # today, week, month, all


class AccountCallback(CallbackData, prefix="acc"):
    action: str  # orders, status, refresh


class AdminPhotoCallback(CallbackData, prefix="aph"):
    action: str  # start


class AdminProductCallback(CallbackData, prefix="aprd"):
    action: str  # start, sale_type, skip_photo
    value: str = ""


class SupportCallback(CallbackData, prefix="sup"):
    action: str  # faq, ticket, back
    topic: str = ""


# ---------------------------------------------------------------------------
# Products (READY / PREORDER) & Cart — Clean, minimal buttons
# ---------------------------------------------------------------------------
def catalog_type_menu_kb(
    ready_count: int = 0,
    preorder_count: int = 0,
    cart_count: int = 0,
) -> InlineKeyboardMarkup:
    """Clean catalog switcher separating READY and PREORDER catalogs."""
    builder = InlineKeyboardBuilder()
    builder.button(
        text=f"✅ Mavjud mahsulotlar ({ready_count})",
        callback_data=ProductCallback(action="list", sale_type="READY", page=0),
    )
    builder.button(
        text=f"🇨🇳 Oldindan buyurtma ({preorder_count})",
        callback_data=ProductCallback(action="list", sale_type="PREORDER", page=0),
    )
    cart_label = f"🧺 Savat ({cart_count})" if cart_count > 0 else "🧺 Savat"
    builder.button(text=cart_label, callback_data=CartCallback(action="view"))
    builder.button(text="🔄 Yangilash", callback_data=ProductCallback(action="menu"))
    builder.adjust(1, 1, 2)
    return builder.as_markup()


def products_list_kb(
    products: Sequence[Product],
    page: int = 0,
    page_size: int = 6,
    sale_type: str = "READY",
    cart_count: int = 0,
) -> InlineKeyboardMarkup:
    """Clean paginated product list with READY / PREORDER tabs."""
    builder = InlineKeyboardBuilder()

    tabs = InlineKeyboardBuilder()
    for code, label in [("READY", "✅ Mavjud"), ("PREORDER", "🇨🇳 Preorder")]:
        prefix = "• " if code == sale_type else ""
        tabs.button(
            text=f"{prefix}{label}",
            callback_data=ProductCallback(action="list", sale_type=code, page=0),
        )
    tabs.adjust(2)
    builder.attach(tabs)

    total = len(products)
    start = page * page_size
    end = start + page_size
    items_builder = InlineKeyboardBuilder()
    for product in products[start:end]:
        badge = "🇨🇳" if product.is_preorder else "✅"
        label = f"{badge} {product.name} — {product.formatted_price}"
        items_builder.button(
            text=label[:64],
            callback_data=ProductCallback(
                action="view",
                product_id=product.id,
                page=page,
                sale_type=sale_type,
            ),
        )
    if items_builder.export():
        items_builder.adjust(1)
        builder.attach(items_builder)

    nav_builder = InlineKeyboardBuilder()
    if page > 0:
        nav_builder.button(
            text="⬅️ Oldingi",
            callback_data=ProductCallback(action="list", page=page - 1, sale_type=sale_type),
        )
    if end < total:
        nav_builder.button(
            text="Keyingi ➡️",
            callback_data=ProductCallback(action="list", page=page + 1, sale_type=sale_type),
        )
    if nav_builder.export():
        nav_builder.adjust(2)
        builder.attach(nav_builder)

    footer = InlineKeyboardBuilder()
    cart_label = f"🧺 Savat ({cart_count})" if cart_count > 0 else "🧺 Savat"
    footer.button(text=cart_label, callback_data=CartCallback(action="view"))
    footer.button(
        text="🔄 Yangilash",
        callback_data=ProductCallback(action="refresh", page=0, sale_type=sale_type),
    )
    footer.adjust(2)
    builder.attach(footer)
    return builder.as_markup()


def products_empty_kb(sale_type: str = "READY") -> InlineKeyboardMarkup:
    """Clean empty catalog actions."""
    builder = InlineKeyboardBuilder()
    other_type = "PREORDER" if sale_type == "READY" else "READY"
    other_label = "🇨🇳 Oldindan buyurtma" if other_type == "PREORDER" else "✅ Mavjud mahsulotlar"
    builder.button(
        text=other_label,
        callback_data=ProductCallback(action="list", sale_type=other_type, page=0),
    )
    builder.button(
        text="🔄 Qayta tekshirish",
        callback_data=ProductCallback(action="refresh", sale_type=sale_type),
    )
    builder.adjust(2)
    return builder.as_markup()


def product_detail_kb(
    product_id: str,
    page: int = 0,
    in_stock: bool = True,
    cart_count: int = 0,
    sale_type: str = "READY",
) -> InlineKeyboardMarkup:
    """Clean product card keyboard."""
    builder = InlineKeyboardBuilder()
    if in_stock:
        builder.button(
            text="➕ Savatga qo‘shish",
            callback_data=CartCallback(action="add", product_id=product_id, sale_type=sale_type),
        )
        cart_label = f"🧺 Savat ({cart_count})" if cart_count > 0 else "🧺 Savat"
        builder.button(text=cart_label, callback_data=CartCallback(action="view"))
    builder.button(
        text="⬅️ Katalogga qaytish",
        callback_data=ProductCallback(action="list", page=page, sale_type=sale_type),
    )
    builder.adjust(2, 1) if in_stock else builder.adjust(1)
    return builder.as_markup()


def cart_kb(items: Sequence[CartItem]) -> InlineKeyboardMarkup:
    """Clean shopping cart keyboard with item +/- steppers and Checkout button."""
    builder = InlineKeyboardBuilder()
    for item in items:
        row = InlineKeyboardBuilder()
        badge = "🇨🇳" if item.is_preorder else "✅"
        short_name = item.product_name[:18] + ("…" if len(item.product_name) > 18 else "")
        row.button(text="➖", callback_data=CartCallback(action="dec", product_id=item.product_id))
        row.button(
            text=f"{badge} {short_name} ({item.quantity})",
            callback_data=OrderCallback(action="noop"),
        )
        row.button(text="➕", callback_data=CartCallback(action="inc", product_id=item.product_id))
        row.button(text="🗑", callback_data=CartCallback(action="remove", product_id=item.product_id))
        row.adjust(4)
        builder.attach(row)

    actions = InlineKeyboardBuilder()
    actions.button(
        text="✅ Buyurtmani rasmiylashtirish",
        callback_data=CartCallback(action="checkout"),
    )
    actions.button(
        text="🛍 Katalog",
        callback_data=ProductCallback(action="menu"),
    )
    actions.button(
        text="🗑 Tozalash",
        callback_data=CartCallback(action="clear"),
    )
    actions.adjust(1, 2)
    builder.attach(actions)
    return builder.as_markup()


def cart_empty_kb() -> InlineKeyboardMarkup:
    """Clean empty cart actions."""
    builder = InlineKeyboardBuilder()
    builder.button(
        text="✅ Mavjud mahsulotlar",
        callback_data=ProductCallback(action="list", sale_type="READY", page=0),
    )
    builder.button(
        text="🇨🇳 Oldindan buyurtma",
        callback_data=ProductCallback(action="list", sale_type="PREORDER", page=0),
    )
    builder.adjust(1, 1)
    return builder.as_markup()


# ---------------------------------------------------------------------------
# Order, Payment & Checkout — Clean, zero redundant buttons
# ---------------------------------------------------------------------------
def payment_method_kb() -> InlineKeyboardMarkup:
    """Choose cash or card transfer payment method during checkout."""
    builder = InlineKeyboardBuilder()
    builder.button(text="💵 Naqd pul", callback_data=PaymentCallback(method="cash"))
    builder.button(text="💳 Karta orqali o‘tkazma", callback_data=PaymentCallback(method="card"))
    builder.button(text="❌ Bekor qilish", callback_data=OrderCallback(action="cancel"))
    builder.adjust(2, 1)
    return builder.as_markup()


def order_product_select_kb(
    products: Sequence[Product],
    page: int = 0,
    page_size: int = 6,
    cart_count: int = 0,
    sale_type: str = "READY",
) -> InlineKeyboardMarkup:
    """Clean product picker for Place Order."""
    builder = InlineKeyboardBuilder()

    tabs = InlineKeyboardBuilder()
    for code, label in [("READY", "✅ Mavjud"), ("PREORDER", "🇨🇳 Preorder")]:
        prefix = "• " if code == sale_type else ""
        tabs.button(
            text=f"{prefix}{label}",
            callback_data=OrderCallback(action="start", sale_type=code, page=0),
        )
    tabs.adjust(2)
    builder.attach(tabs)

    total = len(products)
    start = page * page_size
    end = start + page_size
    items_builder = InlineKeyboardBuilder()
    for product in products[start:end]:
        badge = "🇨🇳" if product.is_preorder else "✅"
        label = f"{badge} {product.name} ({product.formatted_price})"
        items_builder.button(
            text=label[:64],
            callback_data=OrderCallback(action="select", product_id=product.id, sale_type=sale_type),
        )
    if items_builder.export():
        items_builder.adjust(1)
        builder.attach(items_builder)

    nav_builder = InlineKeyboardBuilder()
    if page > 0:
        nav_builder.button(
            text="⬅️ Oldingi",
            callback_data=OrderCallback(action="start", page=page - 1, sale_type=sale_type),
        )
    if end < total:
        nav_builder.button(
            text="Keyingi ➡️",
            callback_data=OrderCallback(action="start", page=page + 1, sale_type=sale_type),
        )
    if nav_builder.export():
        nav_builder.adjust(2)
        builder.attach(nav_builder)

    if cart_count > 0:
        cart_row = InlineKeyboardBuilder()
        cart_row.button(
            text=f"🧺 Savat ({cart_count}) — Rasmiylashtirish",
            callback_data=CartCallback(action="view"),
        )
        cart_row.adjust(1)
        builder.attach(cart_row)

    return builder.as_markup()


def order_quantity_kb(product_id: str, quantity: int) -> InlineKeyboardMarkup:
    """Clean quantity stepper with Add-to-Cart and Checkout actions."""
    builder = InlineKeyboardBuilder()
    builder.button(text="➖", callback_data=OrderCallback(action="qty_dec", product_id=product_id))
    builder.button(text=f"{quantity} dona", callback_data=OrderCallback(action="noop"))
    builder.button(text="➕", callback_data=OrderCallback(action="qty_inc", product_id=product_id))
    builder.button(
        text="🧺 Savatga qo‘shish",
        callback_data=OrderCallback(action="add_to_cart", product_id=product_id),
    )
    builder.button(
        text="✅ Rasmiylashtirish",
        callback_data=OrderCallback(action="confirm", product_id=product_id),
    )
    builder.adjust(3, 2)
    return builder.as_markup()


def order_final_confirm_kb() -> InlineKeyboardMarkup:
    """Clean final confirmation buttons."""
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Buyurtmani tasdiqlash", callback_data=OrderCallback(action="submit"))
    builder.button(text="❌ Bekor qilish", callback_data=OrderCallback(action="cancel"))
    builder.adjust(2)
    return builder.as_markup()


# ---------------------------------------------------------------------------
# Admin Order & Payment Management — Zero duplicate buttons
# ---------------------------------------------------------------------------
def admin_order_status_kb(
    order: OrderRecord,
    include_back: bool = False,
) -> InlineKeyboardMarkup:
    """Clean admin order controls with zero duplicated status buttons."""
    builder = InlineKeyboardBuilder()
    current = order.normalized_status

    # Payment approval button (card is NEVER marked paid automatically)
    if not order.is_paid and current != "cancelled":
        pay_row = InlineKeyboardBuilder()
        pay_label = (
            "💳 Karta to‘lovini tasdiqlash (paid)"
            if order.payment_method == "card"
            else "💵 Naqd to‘lov olindi (paid)"
        )
        pay_row.button(
            text=pay_label,
            callback_data=OrderStatusCallback(
                action="pay_confirm",
                order_id=order.order_id,
                status="paid",
            ),
        )
        pay_row.adjust(1)
        builder.attach(pay_row)

    # Distinct status transitions (no duplicate confirmed/cancelled buttons)
    is_preorder_flow = order.order_type in {"PREORDER", "MIXED"}
    statuses_to_show = (
        ("confirmed", "preparing", "shipping", "arrived", "delivered", "cancelled")
        if is_preorder_flow
        else ("confirmed", "preparing", "shipping", "delivered", "cancelled")
    )
    meta = PREORDER_STATUS_LABELS if is_preorder_flow else ORDER_STATUS_META

    status_grid = InlineKeyboardBuilder()
    for st in statuses_to_show:
        icon, _ = meta[st]
        mark = "• " if st == current else ""
        status_grid.button(
            text=f"{mark}{icon} {st}",
            callback_data=OrderStatusCallback(action="set", order_id=order.order_id, status=st),
        )
    status_grid.adjust(2)
    builder.attach(status_grid)

    if include_back:
        footer = InlineKeyboardBuilder()
        footer.button(
            text="⬅️ Buyurtmalar ro‘yxati",
            callback_data=OrderStatusCallback(action="list", status="all", page=0),
        )
        footer.adjust(1)
        builder.attach(footer)
    return builder.as_markup()


def admin_orders_list_kb(
    orders: Sequence[OrderRecord],
    status_filter: str = "all",
    page: int = 0,
    page_size: int = 6,
) -> InlineKeyboardMarkup:
    """Admin orders list with compact status filter row and pagination."""
    builder = InlineKeyboardBuilder()

    filter_row = InlineKeyboardBuilder()
    filter_options = [("all", "📋 Barchasi")] + [
        (s, f"{ORDER_STATUS_META[s][0]} {s}") for s in ORDER_STATUSES
    ]
    for code, label in filter_options:
        prefix = "• " if code == status_filter else ""
        filter_row.button(
            text=f"{prefix}{label}",
            callback_data=OrderStatusCallback(action="list", status=code, page=0),
        )
    filter_row.adjust(4, 4)
    builder.attach(filter_row)

    total = len(orders)
    start = page * page_size
    end = start + page_size
    items_builder = InlineKeyboardBuilder()
    for order in orders[start:end]:
        icon = ORDER_STATUS_META.get(order.normalized_status, ("📌", ""))[0]
        kind = "🇨🇳" if order.order_type == "PREORDER" else ("🔀" if order.order_type == "MIXED" else "✅")
        label = f"{icon}{kind} {order.order_id} | {order.customer_name[:14]} ({order.formatted_total})"
        items_builder.button(
            text=label[:64],
            callback_data=OrderStatusCallback(
                action="view",
                order_id=order.order_id,
                status=status_filter,
                page=page,
            ),
        )
    if items_builder.export():
        items_builder.adjust(1)
        builder.attach(items_builder)

    nav = InlineKeyboardBuilder()
    if page > 0:
        nav.button(
            text="⬅️ Oldingi",
            callback_data=OrderStatusCallback(action="list", status=status_filter, page=page - 1),
        )
    if end < total:
        nav.button(
            text="Keyingi ➡️",
            callback_data=OrderStatusCallback(action="list", status=status_filter, page=page + 1),
        )
    if nav.export():
        nav.adjust(2)
        builder.attach(nav)

    footer = InlineKeyboardBuilder()
    footer.button(
        text="🔄 Yangilash",
        callback_data=OrderStatusCallback(action="list", status=status_filter, page=page),
    )
    footer.adjust(1)
    builder.attach(footer)
    return builder.as_markup()


# ---------------------------------------------------------------------------
# AI, Ads, Reports, Account, Support — Streamlined
# ---------------------------------------------------------------------------
def ai_assistant_kb(active_mode: str = "general") -> InlineKeyboardMarkup:
    """Clean AI Sales Assistant quick modes."""
    modes = [
        ("recommend", "🎯 Tavsiya"),
        ("objection", "💬 E’tiroz"),
        ("script", "📝 Skript"),
        ("general", "💡 Erkin"),
    ]
    builder = InlineKeyboardBuilder()
    for code, title in modes:
        prefix = "✅ " if code == active_mode else ""
        builder.button(text=f"{prefix}{title}", callback_data=AICallback(action="mode", mode=code))
    builder.button(text="❌ Suhbatni yopish", callback_data=AICallback(action="stop"))
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def ad_platform_kb() -> InlineKeyboardMarkup:
    """Platform selector for Create Advertisement flow."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📣 Telegram", callback_data=AdCallback(action="platform", value="telegram"))
    builder.button(text="📸 Instagram", callback_data=AdCallback(action="platform", value="instagram"))
    builder.button(text="⚡ Qisqa e’lon", callback_data=AdCallback(action="platform", value="short"))
    builder.adjust(3)
    return builder.as_markup()


def ad_tone_kb() -> InlineKeyboardMarkup:
    """Tone selector for advertisement generation."""
    builder = InlineKeyboardBuilder()
    builder.button(text="💼 Rasmiy", callback_data=AdCallback(action="tone", value="professional"))
    builder.button(text="🔥 Sotuvchan", callback_data=AdCallback(action="tone", value="persuasive"))
    builder.button(text="🤝 Samimiy", callback_data=AdCallback(action="tone", value="friendly"))
    builder.adjust(3)
    return builder.as_markup()


def ad_result_kb() -> InlineKeyboardMarkup:
    """Post-generation inline action."""
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Yangi reklama yaratish", callback_data=AdCallback(action="restart"))
    builder.adjust(1)
    return builder.as_markup()


def reports_period_kb(selected: str = "today") -> InlineKeyboardMarkup:
    """Clean period selector for live Google Sheets sales reports."""
    periods = [
        ("today", "Bugun"),
        ("week", "7 kun"),
        ("month", "30 kun"),
        ("all", "Umumiy"),
    ]
    builder = InlineKeyboardBuilder()
    for key, label in periods:
        mark = "• " if key == selected else ""
        builder.button(text=f"{mark}{label}", callback_data=ReportCallback(period=key))
    builder.button(text="🔄 Yangilash", callback_data=ReportCallback(period=selected))
    builder.adjust(4, 1)
    return builder.as_markup()


def admin_product_sale_type_kb() -> InlineKeyboardMarkup:
    """Choose READY or PREORDER when admin adds a new product."""
    builder = InlineKeyboardBuilder()
    builder.button(
        text="✅ Mavjud mahsulot (READY)",
        callback_data=AdminProductCallback(action="sale_type", value="READY"),
    )
    builder.button(
        text="🇨🇳 Oldindan buyurtma (PREORDER)",
        callback_data=AdminProductCallback(action="sale_type", value="PREORDER"),
    )
    builder.adjust(1, 1)
    return builder.as_markup()


def admin_product_skip_photo_kb() -> InlineKeyboardMarkup:
    """Allow admin to save a new product without a photo if desired."""
    builder = InlineKeyboardBuilder()
    builder.button(
        text="⏭ Rasmsiz saqlash",
        callback_data=AdminProductCallback(action="skip_photo"),
    )
    builder.adjust(1)
    return builder.as_markup()


def account_kb(is_admin: bool = False) -> InlineKeyboardMarkup:
    """Clean inline controls for My Account section."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📦 Buyurtmalarim", callback_data=AccountCallback(action="orders"))
    builder.button(text="🧺 Savatim", callback_data=CartCallback(action="view"))
    if is_admin:
        builder.button(
            text="➕ Mahsulot qo‘shish",
            callback_data=AdminProductCallback(action="start"),
        )
        builder.button(
            text="🖼 Rasm yuklash",
            callback_data=AdminPhotoCallback(action="start"),
        )
        builder.button(
            text="🛠 Buyurtmalarni boshqarish",
            callback_data=OrderStatusCallback(action="list", status="all", page=0),
        )
        builder.button(text="🔗 Tizim holati", callback_data=AccountCallback(action="status"))
        builder.adjust(2, 2, 2)
    else:
        builder.adjust(2)
    return builder.as_markup()


def support_kb(support_username: str | None = None) -> InlineKeyboardMarkup:
    """Clean inline controls for Help and Support section."""
    builder = InlineKeyboardBuilder()
    builder.button(text="✉️ Murojaat qoldirish", callback_data=SupportCallback(action="ticket"))
    if support_username:
        builder.button(text="👨‍💻 Operator", url=f"https://t.me/{support_username}")
    builder.button(text="❓ Buyurtma haqida", callback_data=SupportCallback(action="faq", topic="order"))
    builder.adjust(2, 1) if support_username else builder.adjust(2)
    return builder.as_markup()


def support_back_kb() -> InlineKeyboardMarkup:
    """Return button from FAQ details back to Help and Support."""
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ Orqaga", callback_data=SupportCallback(action="back"))
    builder.adjust(1)
    return builder.as_markup()
