"""Domain data models for SmartShop AI (READY + PREORDER, Orders + OrderItems)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import re

_GDRIVE_FILE_RE = re.compile(
    r"(?:drive\.google\.com/file/d/|drive\.google\.com/open\?id=|drive\.google\.com/uc\?[^#]*id=)([a-zA-Z0-9_-]+)"
)

SALE_TYPES: tuple[str, ...] = ("READY", "PREORDER")

ORDER_STATUSES: tuple[str, ...] = (
    "new",
    "confirmed",
    "preparing",
    "shipping",
    "arrived",
    "delivered",
    "cancelled",
)

READY_ORDER_STATUSES: tuple[str, ...] = (
    "new",
    "confirmed",
    "preparing",
    "shipping",
    "delivered",
    "cancelled",
)

PREORDER_ORDER_STATUSES: tuple[str, ...] = (
    "new",
    "confirmed",
    "preparing",
    "shipping",
    "arrived",
    "delivered",
    "cancelled",
)

ORDER_STATUS_META: dict[str, tuple[str, str]] = {
    "new": ("🆕", "Yangi"),
    "confirmed": ("✅", "Tasdiqlangan"),
    "preparing": ("📦", "Tayyorlanmoqda"),
    "shipping": ("🚚", "Yo‘lda"),
    "arrived": ("📍", "Yetib keldi"),
    "delivered": ("🎉", "Yetkazildi"),
    "cancelled": ("❌", "Bekor qilingan"),
}

PREORDER_STATUS_LABELS: dict[str, tuple[str, str]] = {
    "new": ("🆕", "Yangi (oldindan buyurtma)"),
    "confirmed": ("✅", "Tasdiqlangan (Xitoyga buyurtma)"),
    "preparing": ("📦", "Xitoyda tayyorlanmoqda"),
    "shipping": ("✈️", "Xitoydan yo‘lda"),
    "arrived": ("📍", "O‘zbekistonga yetib keldi"),
    "delivered": ("🎉", "Mijozga yetkazildi"),
    "cancelled": ("❌", "Bekor qilingan"),
}

PAYMENT_METHODS: dict[str, str] = {
    "cash": "💵 Naqd pul",
    "card": "💳 Karta orqali o‘tkazma",
}

PAYMENT_STATUSES: dict[str, str] = {
    "unpaid": "⏳ To‘lanmagan (unpaid)",
    "pending_verification": "🕒 Karta tekshirilmoqda (pending)",
    "paid": "✅ To‘langan (paid)",
}


def normalize_sale_type(raw: str) -> str:
    value = (raw or "").strip().upper()
    if value in {"PREORDER", "PRE-ORDER", "CHINA", "XITOY", "BUYURTMA"}:
        return "PREORDER"
    return "READY"


def normalize_status(raw: str) -> str:
    value = (raw or "new").strip().lower()
    mapping = {
        "yangi": "new",
        "tasdiqlangan": "confirmed",
        "tayyorlanmoqda": "preparing",
        "yetkazilmoqda": "shipping",
        "delivering": "shipping",
        "yo'lda": "shipping",
        "yetib keldi": "arrived",
        "yetkazildi": "delivered",
        "bekor qilingan": "cancelled",
        "canceled": "cancelled",
    }
    normalized = mapping.get(value, value)
    return normalized if normalized in ORDER_STATUSES else "new"


def format_sale_type(sale_type: str) -> str:
    if normalize_sale_type(sale_type) == "PREORDER":
        return "🇨🇳 Oldindan buyurtma (PREORDER)"
    return "✅ Mavjud (READY)"


def format_order_type(order_type: str) -> str:
    kind = (order_type or "READY").strip().upper()
    if kind == "PREORDER":
        return "🇨🇳 Oldindan buyurtma (PREORDER)"
    if kind == "MIXED":
        return "🔀 Aralash (READY + PREORDER)"
    return "✅ Mavjud (READY)"


def format_order_status(status: str, order_type: str = "READY") -> str:
    """Format an order status with icon and clear label."""
    key = normalize_status(status)
    kind = (order_type or "READY").strip().upper()
    meta_map = PREORDER_STATUS_LABELS if kind in {"PREORDER", "MIXED"} else ORDER_STATUS_META
    icon, uz_label = meta_map.get(key, ("📌", key))
    return f"{icon} {key} — {uz_label}"


def format_payment_method(method: str) -> str:
    return PAYMENT_METHODS.get((method or "cash").strip().lower(), "💵 Naqd pul")


def format_payment_status(status: str) -> str:
    return PAYMENT_STATUSES.get((status or "unpaid").strip().lower(), f"📌 {status}")


def normalize_image_source(raw: str) -> str | None:
    """Normalize an image URL, Google Drive share link, or Telegram file_id."""
    value = (raw or "").strip()
    if not value:
        return None
    match = _GDRIVE_FILE_RE.search(value)
    if match:
        return f"https://drive.google.com/uc?export=view&id={match.group(1)}"
    return value


def format_amount(value: float, currency: str = "so'm") -> str:
    """Format numeric currency values cleanly with space thousand separators."""
    if float(value).is_integer():
        formatted = f"{int(value):,}".replace(",", " ")
    else:
        formatted = f"{value:,.2f}".replace(",", " ")
    return f"{formatted} {currency}"


@dataclass(frozen=True, slots=True)
class Product:
    """A real product row loaded from Google Sheets."""

    id: str
    name: str
    category: str
    price: float
    currency: str
    stock: int
    description: str = ""
    is_active: bool = True
    image_url: str = ""
    image_file_id: str = ""
    sale_type: str = "READY"
    eta_days: str = ""

    @property
    def is_preorder(self) -> bool:
        return normalize_sale_type(self.sale_type) == "PREORDER"

    @property
    def is_ready(self) -> bool:
        return not self.is_preorder

    @property
    def formatted_price(self) -> str:
        return format_amount(self.price, self.currency)

    @property
    def in_stock(self) -> bool:
        return True if self.is_preorder else self.stock > 0

    @property
    def resolved_image(self) -> str | None:
        if self.image_file_id.strip():
            return self.image_file_id.strip()
        return normalize_image_source(self.image_url)


@dataclass(slots=True)
class CartItem:
    """An item placed inside a customer's shopping cart."""

    product_id: str
    product_name: str
    unit_price: float
    currency: str
    quantity: int
    max_stock: int
    sale_type: str = "READY"
    eta_days: str = ""

    @property
    def is_preorder(self) -> bool:
        return normalize_sale_type(self.sale_type) == "PREORDER"

    @property
    def subtotal(self) -> float:
        return round(self.unit_price * self.quantity, 2)

    @property
    def formatted_unit_price(self) -> str:
        return format_amount(self.unit_price, self.currency)

    @property
    def formatted_subtotal(self) -> str:
        return format_amount(self.subtotal, self.currency)


@dataclass(frozen=True, slots=True)
class OrderItemRecord:
    """A normalized line item stored in the Google Sheets `OrderItems` tab."""

    order_id: str
    product_id: str
    product_name: str
    sale_type: str
    quantity: int
    unit_price: float
    subtotal: float
    currency: str = "so'm"

    @property
    def is_preorder(self) -> bool:
        return normalize_sale_type(self.sale_type) == "PREORDER"

    @property
    def formatted_subtotal(self) -> str:
        return format_amount(self.subtotal, self.currency)


@dataclass(frozen=True, slots=True)
class OrderRecord:
    """An order stored in the Google Sheets `Orders` tab."""

    order_id: str
    created_at: str
    user_id: int
    username: str
    customer_name: str
    phone: str
    product_id: str
    product_name: str
    quantity: int
    unit_price: float
    total_price: float
    status: str = "new"
    notes: str = ""
    address: str = ""
    order_type: str = "READY"
    payment_method: str = "cash"
    payment_status: str = "unpaid"
    currency: str = "so'm"

    @property
    def formatted_total(self) -> str:
        return format_amount(self.total_price, self.currency)

    @property
    def display_address(self) -> str:
        return self.address or self.notes or "Kiritilmagan"

    @property
    def normalized_status(self) -> str:
        return normalize_status(self.status)

    @property
    def is_paid(self) -> bool:
        return (self.payment_status or "").strip().lower() == "paid"


@dataclass(frozen=True, slots=True)
class SalesSummary:
    """Aggregated sales report computed from real Orders rows."""

    period_key: str
    period_label: str
    total_orders: int
    total_units: int
    total_revenue: float
    average_order_value: float
    currency: str
    top_products: list[tuple[str, int, float]] = field(default_factory=list)
    generated_at: datetime = field(default_factory=datetime.now)
