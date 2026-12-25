"""Per-user shopping cart service supporting READY and PREORDER items."""

from __future__ import annotations

from collections import defaultdict

from services.models import CartItem, Product, format_amount, normalize_sale_type

MAX_PREORDER_QTY = 999


class CartService:
    """In-memory multi-item shopping cart keyed by Telegram user ID."""

    def __init__(self) -> None:
        self._carts: dict[int, dict[str, CartItem]] = defaultdict(dict)

    def add_product(
        self, user_id: int, product: Product, quantity: int = 1
    ) -> tuple[bool, str, CartItem | None]:
        """Add a READY or PREORDER product to the user's cart."""
        sale_type = normalize_sale_type(product.sale_type)
        if sale_type == "READY" and product.stock <= 0:
            return False, "Bu mahsulot hozircha omborda mavjud emas.", None

        limit = MAX_PREORDER_QTY if sale_type == "PREORDER" else product.stock
        user_cart = self._carts[user_id]
        existing = user_cart.get(product.id)

        if existing is not None:
            new_qty = existing.quantity + quantity
            if new_qty > limit:
                existing.max_stock = limit
                return (
                    False,
                    f"Omborda maksimal {limit} dona mavjud (savatda: {existing.quantity} dona).",
                    existing,
                )
            existing.quantity = new_qty
            existing.unit_price = product.price
            existing.product_name = product.name
            existing.currency = product.currency
            existing.max_stock = limit
            existing.sale_type = sale_type
            existing.eta_days = product.eta_days
            return True, f"Savatda: {product.name} ({existing.quantity} dona)", existing

        clamped_qty = min(max(1, quantity), limit)
        item = CartItem(
            product_id=product.id,
            product_name=product.name,
            unit_price=product.price,
            currency=product.currency,
            quantity=clamped_qty,
            max_stock=limit,
            sale_type=sale_type,
            eta_days=product.eta_days,
        )
        user_cart[product.id] = item
        return True, f"«{product.name}» savatga qo‘shildi!", item

    def increment(
        self, user_id: int, product_id: str, max_stock: int | None = None
    ) -> tuple[bool, str]:
        """Increase item quantity by 1 (stock-checked for READY, open for PREORDER)."""
        item = self._carts.get(user_id, {}).get(product_id)
        if item is None:
            return False, "Mahsulot savatda topilmadi."

        if item.is_preorder:
            limit = MAX_PREORDER_QTY
        else:
            limit = max_stock if max_stock is not None else item.max_stock
        item.max_stock = limit

        if item.quantity >= limit:
            return False, f"Omborda maksimal {limit} dona mavjud."
        item.quantity += 1
        return True, f"{item.product_name}: {item.quantity} dona"

    def decrement(self, user_id: int, product_id: str) -> tuple[bool, str]:
        """Decrease item quantity by 1, removing it when reaching 0."""
        user_cart = self._carts.get(user_id)
        if not user_cart or product_id not in user_cart:
            return False, "Mahsulot savatda topilmadi."
        item = user_cart[product_id]
        if item.quantity <= 1:
            del user_cart[product_id]
            return True, f"«{item.product_name}» savatdan olib tashlandi."
        item.quantity -= 1
        return True, f"{item.product_name}: {item.quantity} dona"

    def remove_item(self, user_id: int, product_id: str) -> bool:
        user_cart = self._carts.get(user_id)
        if user_cart and product_id in user_cart:
            del user_cart[product_id]
            return True
        return False

    def clear(self, user_id: int) -> None:
        self._carts.pop(user_id, None)

    def get_items(self, user_id: int) -> list[CartItem]:
        return list(self._carts.get(user_id, {}).values())

    def is_empty(self, user_id: int) -> bool:
        return not bool(self._carts.get(user_id))

    def total_quantity(self, user_id: int) -> int:
        return sum(item.quantity for item in self.get_items(user_id))

    def total_price(self, user_id: int) -> float:
        return round(sum(item.subtotal for item in self.get_items(user_id)), 2)

    def order_type(self, user_id: int) -> str:
        """Compute READY, PREORDER, or MIXED from current cart items."""
        types = {normalize_sale_type(item.sale_type) for item in self.get_items(user_id)}
        if types == {"PREORDER"}:
            return "PREORDER"
        if types == {"READY", "PREORDER"}:
            return "MIXED"
        return "READY"

    def currency(self, user_id: int, default: str = "so'm") -> str:
        items = self.get_items(user_id)
        return items[0].currency if items else default

    def formatted_total(self, user_id: int, default_currency: str = "so'm") -> str:
        return format_amount(self.total_price(user_id), self.currency(user_id, default_currency))
