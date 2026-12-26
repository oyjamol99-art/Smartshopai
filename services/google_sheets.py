"""Production-ready Google Sheets integration for SmartShop AI.

Supports READY + PREORDER catalog, normalized Orders + OrderItems storage,
payment verification status, READY stock validation & deduction on admin
confirmation, and 7-stage order lifecycle management.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence
from uuid import uuid4

import aiohttp
import gspread
from google.oauth2.service_account import Credentials

from config import Settings
from services.models import (
    ORDER_STATUSES,
    PAYMENT_STATUSES,
    CartItem,
    OrderItemRecord,
    OrderRecord,
    Product,
    SalesSummary,
    normalize_sale_type,
    normalize_status,
)

logger = logging.getLogger(__name__)

SCOPES = ("https://www.googleapis.com/auth/spreadsheets",)

PRODUCTS_HEADERS = [
    "id",
    "name",
    "category",
    "price",
    "currency",
    "stock",
    "description",
    "is_active",
    "image_url",
    "image_file_id",
    "sale_type",
    "eta_days",
]

ORDERS_HEADERS = [
    "order_id",
    "created_at",
    "user_id",
    "username",
    "customer_name",
    "phone",
    "product_id",
    "product_name",
    "quantity",
    "unit_price",
    "total_price",
    "status",
    "notes",
    "address",
    "order_type",
    "payment_method",
    "payment_status",
]

ORDER_ITEMS_HEADERS = [
    "order_id",
    "product_id",
    "product_name",
    "sale_type",
    "quantity",
    "unit_price",
    "subtotal",
    "currency",
]

USERS_HEADERS = [
    "user_id",
    "full_name",
    "username",
    "phone",
    "registered_at",
]

SUPPORT_HEADERS = [
    "ticket_id",
    "created_at",
    "user_id",
    "full_name",
    "message",
    "status",
]


class GoogleSheetsError(Exception):
    """Base error for Google Sheets service."""


class SheetsNotConfiguredError(GoogleSheetsError):
    """Raised when neither Service Account nor Apps Script Web App is configured."""


class SheetsConnectionError(GoogleSheetsError):
    """Raised when the spreadsheet cannot be accessed."""


class InsufficientStockError(GoogleSheetsError):
    """Raised when READY product stock is insufficient to confirm an order."""


def _parse_float(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = str(value).replace(" ", "").replace(",", ".").strip()
    try:
        return float(cleaned)
    except ValueError:
        return default


def _parse_int(value: Any, default: int = 0) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, int):
        return value
    try:
        return int(float(str(value).replace(" ", "").strip()))
    except ValueError:
        return default


def _parse_bool(value: Any, default: bool = True) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "ha", "active", "faol"}:
        return True
    if normalized in {"false", "0", "no", "yo'q", "yoq", "inactive", "nofaol"}:
        return False
    return default


UZ_TZ = timezone(timedelta(hours=5))


def _parse_datetime(raw: str) -> datetime | None:
    """Parse local or ISO-8601 UTC ('Z') sheet timestamps into naive Tashkent (UTC+5) datetime."""
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%d.%m.%Y",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
        dt = datetime.fromisoformat(iso_text)
        if dt.tzinfo is not None:
            dt = dt.astimezone(UZ_TZ).replace(tzinfo=None)
        return dt
    except ValueError:
        return None


def _format_sheet_timestamp(raw: str) -> str:
    """Render raw Google Sheets timestamps cleanly for Telegram messages."""
    parsed = _parse_datetime(raw)
    if parsed is None:
        return (raw or "").strip()
    return parsed.strftime("%d.%m.%Y %H:%M")


class GoogleSheetsService:
    """Async-safe Google Sheets backend supporting Service Account and Apps Script Web App."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: gspread.Client | None = None
        self._spreadsheet: gspread.Spreadsheet | None = None
        self._lock = asyncio.Lock()

    @property
    def is_configured(self) -> bool:
        return self._settings.is_google_sheets_configured

    @property
    def _use_webapp(self) -> bool:
        return (
            not self._settings.is_service_account_configured
            and self._settings.is_webapp_configured
        )

    # ------------------------------------------------------------------
    # Apps Script Web App helpers (with full HTTP status & API error logging)
    # ------------------------------------------------------------------
    async def _webapp_get(self, params: dict[str, str]) -> dict[str, Any]:
        url = self._settings.google_sheets_webapp_url
        if not url:
            raise SheetsNotConfiguredError("GOOGLE_SHEETS_WEBAPP_URL sozlanmagan.")
        action = params.get("action", "?")
        sheet = params.get("sheet", "-")
        query = dict(params)
        if self._settings.google_sheets_webapp_secret:
            query["secret"] = self._settings.google_sheets_webapp_secret
        timeout = aiohttp.ClientTimeout(total=20)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url, params=query) as response:
                    status_code = response.status
                    content_type = (response.headers.get("Content-Type") or "").lower()
                    body_text = await response.text()
                    redirects = [h.status for h in response.history]
                    logger.info(
                        "Apps Script GET action=%s sheet=%s status=%s redirects=%s ct=%s",
                        action,
                        sheet,
                        status_code,
                        redirects,
                        content_type,
                    )
                    if status_code != 200:
                        logger.error(
                            "Apps Script GET failed action=%s sheet=%s status=%s body=%s",
                            action,
                            sheet,
                            status_code,
                            body_text[:300],
                        )
                        raise SheetsConnectionError(
                            f"Apps Script Web App xatosi (HTTP {status_code})."
                        )
                    if "accounts.google.com" in str(response.url):
                        logger.error("Apps Script GET redirected to Google Sign-In")
                        raise SheetsConnectionError(
                            "Apps Script Web App kirish huquqi «Anyone» (Har kim) ga sozlanmagan."
                        )
                    if "json" not in content_type:
                        logger.error(
                            "Apps Script GET returned non-JSON action=%s body=%s",
                            action,
                            body_text[:300],
                        )
                        raise SheetsConnectionError(
                            "Apps Script Web App JSON o‘rniga HTML qaytardi."
                        )
                    data = await response.json(content_type=None)
        except GoogleSheetsError:
            raise
        except Exception as exc:
            logger.exception("Apps Script GET exception action=%s sheet=%s", action, sheet)
            raise SheetsConnectionError(
                "Google Sheets Web App bilan ulanib bo‘lmadi. Havolani tekshiring."
            ) from exc

        if not data.get("ok"):
            logger.error(
                "Apps Script GET API error action=%s sheet=%s response=%s",
                action,
                sheet,
                str(data)[:300],
            )
            raise SheetsConnectionError(
                f"Google Sheets Web App xatosi: {data.get('error', 'Noma’lum xato')}"
            )
        return data

    async def _webapp_post(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = self._settings.google_sheets_webapp_url
        if not url:
            raise SheetsNotConfiguredError("GOOGLE_SHEETS_WEBAPP_URL sozlanmagan.")
        action = str(payload.get("action", "?"))
        sheet = str(payload.get("sheet", "-"))
        body = dict(payload)
        if self._settings.google_sheets_webapp_secret:
            body["secret"] = self._settings.google_sheets_webapp_secret
        timeout = aiohttp.ClientTimeout(total=20)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=body) as response:
                    status_code = response.status
                    content_type = (response.headers.get("Content-Type") or "").lower()
                    body_text = await response.text()
                    redirects = [h.status for h in response.history]
                    logger.info(
                        "Apps Script POST action=%s sheet=%s status=%s redirects=%s ct=%s body=%s",
                        action,
                        sheet,
                        status_code,
                        redirects,
                        content_type,
                        body_text[:200],
                    )
                    if status_code != 200:
                        logger.error(
                            "Apps Script POST failed action=%s sheet=%s status=%s body=%s",
                            action,
                            sheet,
                            status_code,
                            body_text[:300],
                        )
                        raise SheetsConnectionError(
                            f"Apps Script Web App xatosi (HTTP {status_code})."
                        )
                    if "accounts.google.com" in str(response.url):
                        logger.error("Apps Script POST redirected to Google Sign-In")
                        raise SheetsConnectionError(
                            "Apps Script Web App kirish huquqi «Anyone» (Har kim) ga sozlanmagan."
                        )
                    if "json" not in content_type:
                        logger.error(
                            "Apps Script POST returned non-JSON action=%s sheet=%s body=%s",
                            action,
                            sheet,
                            body_text[:300],
                        )
                        raise SheetsConnectionError(
                            "Apps Script Web App JSON o‘rniga HTML qaytardi."
                        )
                    data = await response.json(content_type=None)
        except GoogleSheetsError:
            raise
        except Exception as exc:
            logger.exception("Apps Script POST exception action=%s sheet=%s", action, sheet)
            raise SheetsConnectionError(
                "Google Sheets Web App ga yozib bo‘lmadi. Havolani tekshiring."
            ) from exc

        if not data.get("ok"):
            logger.error(
                "Apps Script POST API error action=%s sheet=%s response=%s",
                action,
                sheet,
                str(data)[:300],
            )
            raise SheetsConnectionError(
                f"Google Sheets Web App xatosi: {data.get('error', 'Noma’lum xato')}"
            )
        return data

    # ------------------------------------------------------------------
    # Service Account (gspread) helpers
    # ------------------------------------------------------------------
    def _get_spreadsheet_sync(self) -> gspread.Spreadsheet:
        if not self._settings.is_service_account_configured:
            raise SheetsNotConfiguredError(
                "Google Sheets sozlanmagan. .env faylida GOOGLE_CREDENTIALS_FILE "
                "yoki GOOGLE_SHEETS_WEBAPP_URL qiymatini kiriting."
            )

        if self._spreadsheet is None:
            try:
                assert self._settings.google_credentials_file is not None
                assert self._settings.google_sheets_id is not None
                credentials = Credentials.from_service_account_file(
                    str(self._settings.google_credentials_file),
                    scopes=list(SCOPES),
                )
                self._client = gspread.authorize(credentials)
                self._spreadsheet = self._client.open_by_key(self._settings.google_sheets_id)
            except Exception as exc:
                self._spreadsheet = None
                logger.exception("Google Sheets bilan ulanishda xatolik yuz berdi")
                raise SheetsConnectionError(
                    "Google Sheets jadvaliga ulanib bo‘lmadi. Servis hisob "
                    "huquqlari va jadval ID sini tekshiring."
                ) from exc

        return self._spreadsheet

    def _get_or_create_worksheet_sync(
        self, title: str, headers: list[str]
    ) -> gspread.Worksheet:
        spreadsheet = self._get_spreadsheet_sync()
        try:
            worksheet = spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            worksheet = spreadsheet.add_worksheet(title=title, rows=200, cols=max(len(headers), 10))
            worksheet.append_row(headers, value_input_option="USER_ENTERED")
            return worksheet

        first_row = worksheet.row_values(1)
        if not first_row:
            worksheet.append_row(headers, value_input_option="USER_ENTERED")
        return worksheet

    async def ensure_worksheets(self) -> None:
        """Create required worksheets and header rows when using Service Account."""
        if not self._settings.is_service_account_configured:
            return

        def _sync() -> None:
            self._get_or_create_worksheet_sync(
                self._settings.products_sheet_name, PRODUCTS_HEADERS
            )
            self._get_or_create_worksheet_sync(self._settings.orders_sheet_name, ORDERS_HEADERS)
            self._get_or_create_worksheet_sync(
                self._settings.order_items_sheet_name, ORDER_ITEMS_HEADERS
            )
            self._get_or_create_worksheet_sync(self._settings.users_sheet_name, USERS_HEADERS)
            self._get_or_create_worksheet_sync(self._settings.support_sheet_name, SUPPORT_HEADERS)

        async with self._lock:
            await asyncio.to_thread(_sync)

    async def health_check(self) -> tuple[bool, str]:
        """Return (connected, human-readable Uzbek status)."""
        if not self.is_configured:
            return (
                False,
                "Sozlanmagan (.env faylida GOOGLE_CREDENTIALS_FILE yoki GOOGLE_SHEETS_WEBAPP_URL kerak)",
            )

        if self._use_webapp:
            try:
                data = await self._webapp_get({"action": "health"})
                title = str(data.get("title", "Google Sheets"))
                return True, f"Ulangan (Web App: «{title}»)"
            except GoogleSheetsError as exc:
                return False, str(exc)

        def _sync() -> str:
            sheet = self._get_spreadsheet_sync()
            return sheet.title

        try:
            title = await asyncio.to_thread(_sync)
            return True, f"Ulangan («{title}»)"
        except GoogleSheetsError as exc:
            return False, str(exc)

    # ------------------------------------------------------------------
    # Row parsers
    # ------------------------------------------------------------------
    def _parse_product_rows(
        self, rows: list[dict[str, Any]], *, include_inactive: bool = False
    ) -> list[Product]:
        products: list[Product] = []
        for row in rows:
            product_id = str(row.get("id", "")).strip()
            name = str(row.get("name", "")).strip()
            if not product_id or not name:
                continue
            is_active = _parse_bool(row.get("is_active", True), default=True)
            if not include_inactive and not is_active:
                continue
            products.append(
                Product(
                    id=product_id,
                    name=name,
                    category=str(row.get("category", "Umumiy")).strip() or "Umumiy",
                    price=_parse_float(row.get("price", 0)),
                    currency=str(row.get("currency", "")).strip()
                    or self._settings.default_currency,
                    stock=_parse_int(row.get("stock", 0)),
                    description=str(row.get("description", "")).strip(),
                    is_active=is_active,
                    image_url=str(row.get("image_url", "")).strip(),
                    image_file_id=str(row.get("image_file_id", "")).strip(),
                    sale_type=normalize_sale_type(str(row.get("sale_type", "READY"))),
                    eta_days=str(row.get("eta_days", "")).strip(),
                )
            )
        return products

    def _parse_order_rows(self, rows: list[dict[str, Any]]) -> list[OrderRecord]:
        orders: list[OrderRecord] = []
        for row in rows:
            order_id = str(row.get("order_id", "")).strip()
            if not order_id:
                continue
            raw_type = str(row.get("order_type", "")).strip().upper()
            order_type = raw_type if raw_type in {"READY", "PREORDER", "MIXED"} else "READY"
            pay_method = (str(row.get("payment_method", "cash")).strip().lower() or "cash")
            pay_status = (str(row.get("payment_status", "unpaid")).strip().lower() or "unpaid")
            orders.append(
                OrderRecord(
                    order_id=order_id,
                    created_at=_format_sheet_timestamp(str(row.get("created_at", ""))),
                    user_id=_parse_int(row.get("user_id", 0)),
                    username=str(row.get("username", "")).strip(),
                    customer_name=str(row.get("customer_name", "")).strip(),
                    phone=str(row.get("phone", "")).strip(),
                    product_id=str(row.get("product_id", "")).strip(),
                    product_name=str(row.get("product_name", "")).strip(),
                    quantity=_parse_int(row.get("quantity", 0)),
                    unit_price=_parse_float(row.get("unit_price", 0)),
                    total_price=_parse_float(row.get("total_price", 0)),
                    status=normalize_status(str(row.get("status", "new"))),
                    notes=str(row.get("notes", "")).strip(),
                    address=str(row.get("address", "")).strip(),
                    order_type=order_type,
                    payment_method=pay_method,
                    payment_status=pay_status,
                    currency=self._settings.default_currency,
                )
            )
        return orders

    def _parse_order_item_rows(self, rows: list[dict[str, Any]]) -> list[OrderItemRecord]:
        items: list[OrderItemRecord] = []
        for row in rows:
            order_id = str(row.get("order_id", "")).strip()
            product_id = str(row.get("product_id", "")).strip()
            if not order_id or not product_id:
                continue
            items.append(
                OrderItemRecord(
                    order_id=order_id,
                    product_id=product_id,
                    product_name=str(row.get("product_name", "")).strip(),
                    sale_type=normalize_sale_type(str(row.get("sale_type", "READY"))),
                    quantity=_parse_int(row.get("quantity", 0)),
                    unit_price=_parse_float(row.get("unit_price", 0)),
                    subtotal=_parse_float(row.get("subtotal", 0)),
                    currency=str(row.get("currency", "")).strip()
                    or self._settings.default_currency,
                )
            )
        return items

    # ------------------------------------------------------------------
    # Products & Stock
    # ------------------------------------------------------------------
    async def get_active_products(self, sale_type: str | None = None) -> list[Product]:
        """Fetch real active products, optionally filtered by READY or PREORDER."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")

        if self._use_webapp:
            data = await self._webapp_get(
                {"action": "list", "sheet": self._settings.products_sheet_name}
            )
            products = self._parse_product_rows(data.get("rows", []))
        else:
            def _sync() -> list[dict[str, Any]]:
                ws = self._get_or_create_worksheet_sync(
                    self._settings.products_sheet_name, PRODUCTS_HEADERS
                )
                return ws.get_all_records()

            rows = await asyncio.to_thread(_sync)
            products = self._parse_product_rows(rows)

        if sale_type and sale_type.upper() in {"READY", "PREORDER"}:
            target = sale_type.upper()
            return [p for p in products if normalize_sale_type(p.sale_type) == target]
        return products

    async def get_all_products(self) -> list[Product]:
        """Fetch all products (active and inactive) from the Products worksheet."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")

        if self._use_webapp:
            data = await self._webapp_get(
                {"action": "list", "sheet": self._settings.products_sheet_name}
            )
            return self._parse_product_rows(data.get("rows", []), include_inactive=True)

        def _sync() -> list[dict[str, Any]]:
            ws = self._get_or_create_worksheet_sync(
                self._settings.products_sheet_name, PRODUCTS_HEADERS
            )
            return ws.get_all_records()

        rows = await asyncio.to_thread(_sync)
        return self._parse_product_rows(rows, include_inactive=True)

    async def get_product_by_id(self, product_id: str) -> Product | None:
        """Find a single active product by its ID."""
        products = await self.get_active_products()
        for product in products:
            if product.id == product_id:
                return product
        return None

    async def get_any_product_by_id(self, product_id: str) -> Product | None:
        """Find any product (active or inactive) by its ID for admin operations."""
        target = product_id.strip()
        products = await self.get_all_products()
        for product in products:
            if product.id == target:
                return product
        return None

    async def add_product(
        self,
        *,
        name: str,
        category: str,
        price: float,
        sale_type: str = "READY",
        stock: int = 0,
        eta_days: str = "",
        description: str = "",
        image_file_id: str = "",
        currency: str | None = None,
    ) -> Product:
        """Create a new real product row in the Google Sheets `Products` tab."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")

        existing = await self.get_all_products()
        numeric_ids = [int(p.id) for p in existing if p.id.isdigit()]
        next_id = str((max(numeric_ids) + 1) if numeric_ids else (len(existing) + 1))

        clean_sale_type = normalize_sale_type(sale_type)
        clean_currency = (currency or self._settings.default_currency or "UZS").strip()
        clean_stock = 0 if clean_sale_type == "PREORDER" else max(0, int(stock))
        clean_eta = eta_days.strip() if clean_sale_type == "PREORDER" else ""

        product = Product(
            id=next_id,
            name=name.strip(),
            category=category.strip() or "Umumiy",
            price=round(float(price), 2),
            currency=clean_currency,
            stock=clean_stock,
            description=description.strip(),
            is_active=True,
            image_url="",
            image_file_id=image_file_id.strip(),
            sale_type=clean_sale_type,
            eta_days=clean_eta,
        )

        row_values = [
            product.id,
            product.name,
            product.category,
            product.price,
            product.currency,
            product.stock,
            product.description,
            "TRUE",
            product.image_url,
            product.image_file_id,
            product.sale_type,
            product.eta_days,
        ]

        if self._use_webapp:
            resp = await self._webapp_post(
                {
                    "action": "append",
                    "sheet": self._settings.products_sheet_name,
                    "row": row_values,
                }
            )
            if not resp.get("ok"):
                raise SheetsConnectionError("Mahsulotni Products varag‘iga yozish tasdiqlanmadi.")
        else:
            def _sync() -> None:
                ws = self._get_or_create_worksheet_sync(
                    self._settings.products_sheet_name, PRODUCTS_HEADERS
                )
                ws.append_row(row_values, value_input_option="USER_ENTERED")

            async with self._lock:
                await asyncio.to_thread(_sync)

        logger.info(
            "New product added to Google Sheets: id=%s name=%s sale_type=%s price=%s has_photo=%s",
            product.id,
            product.name,
            product.sale_type,
            product.price,
            bool(product.image_file_id),
        )
        return product

    async def update_product_image_file_id(
        self, product_id: str, image_file_id: str
    ) -> None:
        """Write a Telegram file_id into the Products sheet `image_file_id` column."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")
        pid = product_id.strip()
        fid = image_file_id.strip()
        if not pid or not fid:
            raise GoogleSheetsError("Mahsulot ID va rasm file_id bo‘sh bo‘lishi mumkin emas.")

        if self._use_webapp:
            await self._webapp_post(
                {
                    "action": "update_product_image",
                    "sheet": self._settings.products_sheet_name,
                    "product_id": pid,
                    "image_file_id": fid,
                }
            )
            return

        def _sync() -> None:
            ws = self._get_or_create_worksheet_sync(
                self._settings.products_sheet_name, PRODUCTS_HEADERS
            )
            values = ws.get_all_values()
            if len(values) < 2:
                raise GoogleSheetsError("Products varag‘i bo‘sh.")
            headers = [h.strip().lower() for h in values[0]]
            if "id" not in headers:
                raise GoogleSheetsError("Products varag‘ida 'id' ustuni topilmadi.")
            id_col = headers.index("id")
            if "image_file_id" in headers:
                img_col = headers.index("image_file_id")
            else:
                img_col = len(headers)
                ws.update_cell(1, img_col + 1, "image_file_id")

            for row_idx in range(1, len(values)):
                row = values[row_idx]
                if id_col < len(row) and row[id_col].strip() == pid:
                    ws.update_cell(row_idx + 1, img_col + 1, fid)
                    return
            raise GoogleSheetsError(f"Mahsulot topilmadi: ID={pid}")

        async with self._lock:
            await asyncio.to_thread(_sync)

    async def decrement_products_stock(
        self, items: Sequence[tuple[str, int]]
    ) -> tuple[bool, str]:
        """Decrease real stock quantities in the Products sheet for READY items."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")
        normalized = [
            {"product_id": str(pid), "quantity": int(qty)}
            for pid, qty in items
            if int(qty) > 0
        ]
        if not normalized:
            return True, "OK"

        if self._use_webapp:
            try:
                await self._webapp_post(
                    {
                        "action": "decrement_stock",
                        "sheet": self._settings.products_sheet_name,
                        "items": normalized,
                    }
                )
                return True, "Stock yangilandi"
            except GoogleSheetsError as exc:
                logger.warning("Web App orqali stock kamaytirib bo‘lmadi: %s", exc)
                return False, str(exc)

        def _sync() -> None:
            ws = self._get_or_create_worksheet_sync(
                self._settings.products_sheet_name, PRODUCTS_HEADERS
            )
            values = ws.get_all_values()
            if len(values) < 2:
                return
            headers = [h.strip().lower() for h in values[0]]
            if "id" not in headers or "stock" not in headers:
                return
            id_col = headers.index("id")
            stock_col = headers.index("stock")
            qty_by_id: dict[str, int] = defaultdict(int)
            for item in normalized:
                qty_by_id[item["product_id"]] += item["quantity"]

            for row_idx in range(1, len(values)):
                row = values[row_idx]
                if id_col >= len(row):
                    continue
                pid = row[id_col].strip()
                if pid in qty_by_id:
                    current = _parse_int(row[stock_col] if stock_col < len(row) else 0)
                    updated = max(0, current - qty_by_id[pid])
                    ws.update_cell(row_idx + 1, stock_col + 1, updated)

        async with self._lock:
            await asyncio.to_thread(_sync)
        return True, "Stock yangilandi"

    # ------------------------------------------------------------------
    # Orders & OrderItems
    # ------------------------------------------------------------------
    async def create_cart_order(
        self,
        *,
        user_id: int,
        username: str,
        customer_name: str,
        phone: str,
        address: str,
        items: Sequence[CartItem],
        payment_method: str = "cash",
        notes: str = "",
    ) -> tuple[OrderRecord, list[OrderItemRecord]]:
        """Persist a new multi-item order into BOTH `Orders` and `OrderItems`.

        - Initial order status is `new`.
        - Card payments always start as `pending_verification` (never `paid` until admin approves).
        - Cash payments start as `unpaid`.
        - READY stock is validated before submission and deducted when admin confirms the order.
        """
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")
        if not items:
            raise GoogleSheetsError("Buyurtma tarkibi bo‘sh.")

        now_uz = datetime.now(UZ_TZ)
        order_id = f"ORD-{now_uz.strftime('%Y%m%d')}-{uuid4().hex[:5].upper()}"
        created_at = now_uz.strftime("%Y-%m-%d %H:%M:%S")
        total_quantity = sum(item.quantity for item in items)
        total_price = round(sum(item.subtotal for item in items), 2)
        currency = items[0].currency or self._settings.default_currency

        sale_types = {normalize_sale_type(item.sale_type) for item in items}
        if sale_types == {"PREORDER"}:
            order_type = "PREORDER"
        elif sale_types == {"READY", "PREORDER"}:
            order_type = "MIXED"
        else:
            order_type = "READY"

        clean_payment_method = "card" if payment_method.strip().lower() == "card" else "cash"
        payment_status = "pending_verification" if clean_payment_method == "card" else "unpaid"

        if len(items) == 1:
            single = items[0]
            product_id_str = single.product_id
            product_name_str = single.product_name
            unit_price_val = single.unit_price
        else:
            product_id_str = ", ".join(f"{item.product_id}×{item.quantity}" for item in items)
            product_name_str = "; ".join(
                f"{item.product_name} × {item.quantity}" for item in items
            )
            unit_price_val = 0.0

        order = OrderRecord(
            order_id=order_id,
            created_at=created_at,
            user_id=user_id,
            username=username,
            customer_name=customer_name,
            phone=phone,
            product_id=product_id_str,
            product_name=product_name_str,
            quantity=total_quantity,
            unit_price=unit_price_val,
            total_price=total_price,
            status="new",
            notes=notes,
            address=address,
            order_type=order_type,
            payment_method=clean_payment_method,
            payment_status=payment_status,
            currency=currency,
        )

        order_row = [
            order.order_id,
            order.created_at,
            str(order.user_id),
            order.username,
            order.customer_name,
            order.phone,
            order.product_id,
            order.product_name,
            order.quantity,
            order.unit_price,
            order.total_price,
            order.status,
            order.notes,
            order.address,
            order.order_type,
            order.payment_method,
            order.payment_status,
        ]

        order_items = [
            OrderItemRecord(
                order_id=order.order_id,
                product_id=item.product_id,
                product_name=item.product_name,
                sale_type=normalize_sale_type(item.sale_type),
                quantity=item.quantity,
                unit_price=item.unit_price,
                subtotal=item.subtotal,
                currency=item.currency or currency,
            )
            for item in items
        ]

        item_rows = [
            [
                oi.order_id,
                oi.product_id,
                oi.product_name,
                oi.sale_type,
                oi.quantity,
                oi.unit_price,
                oi.subtotal,
                oi.currency,
            ]
            for oi in order_items
        ]

        if self._use_webapp:
            order_resp = await self._webapp_post(
                {
                    "action": "append",
                    "sheet": self._settings.orders_sheet_name,
                    "row": order_row,
                }
            )
            if not order_resp.get("ok"):
                raise SheetsConnectionError("Orders varag‘iga yozish tasdiqlanmadi.")

            try:
                items_resp = await self._webapp_post(
                    {
                        "action": "append_rows",
                        "sheet": self._settings.order_items_sheet_name,
                        "rows": item_rows,
                    }
                )
                if not items_resp.get("ok"):
                    raise SheetsConnectionError("OrderItems varag‘iga yozish tasdiqlanmadi.")
            except GoogleSheetsError:
                logger.warning(
                    "append_rows failed for %s, retrying row-by-row append into %s",
                    order.order_id,
                    self._settings.order_items_sheet_name,
                )
                for row in item_rows:
                    row_resp = await self._webapp_post(
                        {
                            "action": "append",
                            "sheet": self._settings.order_items_sheet_name,
                            "row": row,
                        }
                    )
                    if not row_resp.get("ok"):
                        raise SheetsConnectionError("OrderItems qatorini yozish tasdiqlanmadi.")
            logger.info(
                "Order persisted to Google Sheets: order_id=%s user_id=%s items=%d total=%s",
                order.order_id,
                order.user_id,
                len(order_items),
                order.total_price,
            )
        else:
            def _sync() -> None:
                ws_orders = self._get_or_create_worksheet_sync(
                    self._settings.orders_sheet_name, ORDERS_HEADERS
                )
                ws_orders.append_row(order_row, value_input_option="USER_ENTERED")
                ws_items = self._get_or_create_worksheet_sync(
                    self._settings.order_items_sheet_name, ORDER_ITEMS_HEADERS
                )
                ws_items.append_rows(item_rows, value_input_option="USER_ENTERED")

            async with self._lock:
                await asyncio.to_thread(_sync)
            logger.info(
                "Order persisted via Service Account: order_id=%s user_id=%s items=%d total=%s",
                order.order_id,
                order.user_id,
                len(order_items),
                order.total_price,
            )

        return order, order_items

    async def get_all_orders(self) -> list[OrderRecord]:
        """Fetch all orders stored in Google Sheets."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")

        if self._use_webapp:
            data = await self._webapp_get(
                {"action": "list", "sheet": self._settings.orders_sheet_name}
            )
            return self._parse_order_rows(data.get("rows", []))

        def _sync() -> list[dict[str, Any]]:
            ws = self._get_or_create_worksheet_sync(self._settings.orders_sheet_name, ORDERS_HEADERS)
            return ws.get_all_records()

        rows = await asyncio.to_thread(_sync)
        return self._parse_order_rows(rows)

    async def get_order_by_id(self, order_id: str) -> OrderRecord | None:
        """Find a specific order by its order_id."""
        orders = await self.get_all_orders()
        for order in orders:
            if order.order_id == order_id:
                return order
        return None

    async def get_order_items(self, order_id: str) -> list[OrderItemRecord]:
        """Fetch all normalized line items for an order from the OrderItems sheet."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")

        if self._use_webapp:
            try:
                data = await self._webapp_get(
                    {"action": "list", "sheet": self._settings.order_items_sheet_name}
                )
                all_items = self._parse_order_item_rows(data.get("rows", []))
            except GoogleSheetsError:
                all_items = []
        else:
            def _sync() -> list[dict[str, Any]]:
                ws = self._get_or_create_worksheet_sync(
                    self._settings.order_items_sheet_name, ORDER_ITEMS_HEADERS
                )
                return ws.get_all_records()

            rows = await asyncio.to_thread(_sync)
            all_items = self._parse_order_item_rows(rows)

        return [item for item in all_items if item.order_id == order_id]

    async def get_user_orders(self, user_id: int) -> list[OrderRecord]:
        """Fetch real orders belonging to a specific Telegram user."""
        orders = await self.get_all_orders()
        user_orders = [order for order in orders if order.user_id == user_id]
        return list(reversed(user_orders))

    async def confirm_order_and_check_stock(self, order_id: str) -> tuple[OrderRecord, bool]:
        """Confirm an order: check live READY stock, deduct READY stock, and set status='confirmed'.

        PREORDER items are not blocked by local stock and do not deduct local stock.
        """
        order = await self.get_order_by_id(order_id)
        if order is None:
            raise GoogleSheetsError(f"Buyurtma topilmadi: {order_id}")

        previous_status = order.normalized_status
        should_deduct_stock = previous_status in {"new", "cancelled"}

        items = await self.get_order_items(order_id)
        ready_deductions: list[tuple[str, int]] = []

        if should_deduct_stock:
            if items:
                ready_items = [item for item in items if not item.is_preorder]
            elif order.order_type == "READY" and order.product_id and "×" not in order.product_id:
                ready_items = [
                    OrderItemRecord(
                        order_id=order.order_id,
                        product_id=order.product_id,
                        product_name=order.product_name,
                        sale_type="READY",
                        quantity=order.quantity,
                        unit_price=order.unit_price,
                        subtotal=order.total_price,
                        currency=order.currency,
                    )
                ]
            else:
                ready_items = []

            if ready_items:
                live_products = {p.id: p for p in await self.get_all_products()}
                shortages: list[str] = []
                for item in ready_items:
                    live = live_products.get(item.product_id)
                    avail = live.stock if live else 0
                    if live is None or avail < item.quantity:
                        shortages.append(
                            f"{item.product_name} (kerak: {item.quantity}, omborda: {avail})"
                        )
                    else:
                        ready_deductions.append((item.product_id, item.quantity))

                if shortages:
                    raise InsufficientStockError(
                        "Omborda qoldiq yetarli emas:\n• " + "\n• ".join(shortages)
                    )

        stock_ok = True
        if ready_deductions:
            stock_ok, _ = await self.decrement_products_stock(ready_deductions)

        updated_order = await self.update_order_status(order_id, "confirmed")
        return updated_order, stock_ok

    async def update_order_status(self, order_id: str, new_status: str) -> OrderRecord:
        """Update an order's status in Google Sheets and return the updated OrderRecord."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")
        target_status = normalize_status(new_status)
        if target_status not in ORDER_STATUSES:
            raise GoogleSheetsError(f"Noto‘g‘ri buyurtma holati: {new_status}")

        if self._use_webapp:
            await self._webapp_post(
                {
                    "action": "update_order_status",
                    "sheet": self._settings.orders_sheet_name,
                    "order_id": order_id,
                    "status": target_status,
                }
            )
        else:
            def _sync() -> None:
                ws = self._get_or_create_worksheet_sync(
                    self._settings.orders_sheet_name, ORDERS_HEADERS
                )
                values = ws.get_all_values()
                if len(values) < 2:
                    raise GoogleSheetsError("Orders varag‘i bo‘sh.")
                headers = [h.strip().lower() for h in values[0]]
                if "order_id" not in headers or "status" not in headers:
                    raise GoogleSheetsError("Orders sarlavhalari noto‘g‘ri.")
                oid_col = headers.index("order_id")
                status_col = headers.index("status")
                for row_idx in range(1, len(values)):
                    row = values[row_idx]
                    if oid_col < len(row) and row[oid_col].strip() == order_id:
                        ws.update_cell(row_idx + 1, status_col + 1, target_status)
                        return
                raise GoogleSheetsError(f"Buyurtma topilmadi: {order_id}")

            async with self._lock:
                await asyncio.to_thread(_sync)

        updated = await self.get_order_by_id(order_id)
        if updated is None:
            raise GoogleSheetsError(f"Buyurtma topilmadi: {order_id}")
        return updated

    async def update_payment_status(self, order_id: str, payment_status: str) -> OrderRecord:
        """Update payment_status (`unpaid`, `pending_verification`, `paid`) in Orders."""
        if not self.is_configured:
            raise SheetsNotConfiguredError("Google Sheets ulanmagan.")
        clean_status = (payment_status or "").strip().lower()
        if clean_status not in PAYMENT_STATUSES:
            raise GoogleSheetsError(f"Noto‘g‘ri to‘lov holati: {payment_status}")

        if self._use_webapp:
            await self._webapp_post(
                {
                    "action": "update_payment_status",
                    "sheet": self._settings.orders_sheet_name,
                    "order_id": order_id,
                    "payment_status": clean_status,
                }
            )
        else:
            def _sync() -> None:
                ws = self._get_or_create_worksheet_sync(
                    self._settings.orders_sheet_name, ORDERS_HEADERS
                )
                values = ws.get_all_values()
                if len(values) < 2:
                    raise GoogleSheetsError("Orders varag‘i bo‘sh.")
                headers = [h.strip().lower() for h in values[0]]
                if "order_id" not in headers:
                    raise GoogleSheetsError("Orders sarlavhalari noto‘g‘ri.")
                oid_col = headers.index("order_id")
                if "payment_status" in headers:
                    pay_col = headers.index("payment_status")
                else:
                    pay_col = len(headers)
                    ws.update_cell(1, pay_col + 1, "payment_status")
                for row_idx in range(1, len(values)):
                    row = values[row_idx]
                    if oid_col < len(row) and row[oid_col].strip() == order_id:
                        ws.update_cell(row_idx + 1, pay_col + 1, clean_status)
                        return
                raise GoogleSheetsError(f"Buyurtma topilmadi: {order_id}")

            async with self._lock:
                await asyncio.to_thread(_sync)

        updated = await self.get_order_by_id(order_id)
        if updated is None:
            raise GoogleSheetsError(f"Buyurtma topilmadi: {order_id}")
        return updated

    # ------------------------------------------------------------------
    # Sales Reports
    # ------------------------------------------------------------------
    async def get_sales_summary(self, period: str = "today") -> SalesSummary:
        """Compute live sales report metrics from the Orders worksheet."""
        period_labels = {
            "today": "Bugungi hisobot",
            "week": "Oxirgi 7 kunlik hisobot",
            "month": "Oxirgi 30 kunlik hisobot",
            "all": "Umumiy sotuv hisoboti",
        }
        now = datetime.now(UZ_TZ).replace(tzinfo=None)
        cutoff: datetime | None = None
        if period == "today":
            cutoff = now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "week":
            cutoff = now - timedelta(days=7)
        elif period == "month":
            cutoff = now - timedelta(days=30)

        orders = await self.get_all_orders()
        filtered: list[OrderRecord] = []
        for order in orders:
            if order.normalized_status == "cancelled":
                continue
            if cutoff is not None:
                parsed_dt = _parse_datetime(order.created_at)
                if parsed_dt is None or parsed_dt < cutoff:
                    continue
            filtered.append(order)

        total_orders = len(filtered)
        total_units = sum(item.quantity for item in filtered)
        total_revenue = sum(item.total_price for item in filtered)
        avg_order = (total_revenue / total_orders) if total_orders else 0.0

        product_stats: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for item in filtered:
            key = item.product_name or item.product_id or "Noma’lum"
            product_stats[key][0] += item.quantity
            product_stats[key][1] += item.total_price

        top_products = sorted(
            ((name, int(vals[0]), vals[1]) for name, vals in product_stats.items()),
            key=lambda x: x[2],
            reverse=True,
        )[:5]

        return SalesSummary(
            period_key=period,
            period_label=period_labels.get(period, "Sotuv hisoboti"),
            total_orders=total_orders,
            total_units=total_units,
            total_revenue=total_revenue,
            average_order_value=avg_order,
            currency=self._settings.default_currency,
            top_products=top_products,
            generated_at=now,
        )

    # ------------------------------------------------------------------
    # Users & Support Tickets
    # ------------------------------------------------------------------
    async def register_user_if_needed(
        self,
        *,
        user_id: int,
        full_name: str,
        username: str = "",
        phone: str = "",
    ) -> None:
        """Record a Telegram user in the Users worksheet if Sheets is configured."""
        if not self.is_configured:
            return

        row_values = [
            str(user_id),
            full_name,
            username,
            phone,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ]

        if self._use_webapp:
            try:
                await self._webapp_post(
                    {
                        "action": "upsert_user",
                        "sheet": self._settings.users_sheet_name,
                        "user_id": str(user_id),
                        "row": row_values,
                    }
                )
            except Exception:
                logger.warning("Foydalanuvchini Web App orqali yozishda xatolik", exc_info=True)
            return

        def _sync() -> None:
            ws = self._get_or_create_worksheet_sync(self._settings.users_sheet_name, USERS_HEADERS)
            existing_ids = set(ws.col_values(1)[1:])
            if str(user_id) in existing_ids:
                return
            ws.append_row(row_values, value_input_option="USER_ENTERED")

        try:
            async with self._lock:
                await asyncio.to_thread(_sync)
        except Exception:
            logger.warning("Foydalanuvchini Google Sheets ga yozishda xatolik", exc_info=True)

    async def create_support_ticket(
        self,
        *,
        user_id: int,
        full_name: str,
        message_text: str,
    ) -> str:
        """Save a support ticket to Google Sheets (if configured) and return ticket ID."""
        ticket_id = f"SUP-{datetime.now().strftime('%Y%m%d')}-{uuid4().hex[:4].upper()}"
        if not self.is_configured:
            return ticket_id

        row_values = [
            ticket_id,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            str(user_id),
            full_name,
            message_text,
            "new",
        ]

        if self._use_webapp:
            await self._webapp_post(
                {
                    "action": "append",
                    "sheet": self._settings.support_sheet_name,
                    "row": row_values,
                }
            )
            return ticket_id

        def _sync() -> None:
            ws = self._get_or_create_worksheet_sync(
                self._settings.support_sheet_name, SUPPORT_HEADERS
            )
            ws.append_row(row_values, value_input_option="USER_ENTERED")

        async with self._lock:
            await asyncio.to_thread(_sync)
        return ticket_id
