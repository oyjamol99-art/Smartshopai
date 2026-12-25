"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _parse_admin_ids(raw: str) -> tuple[int, ...]:
    ids: list[int] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if cleaned.isdigit():
            ids.append(int(cleaned))
    return tuple(ids)


@dataclass(frozen=True, slots=True)
class Settings:
    """Strongly-typed bot configuration."""

    bot_token: str
    google_sheets_id: str | None
    google_credentials_file: Path | None
    google_sheets_webapp_url: str | None
    google_sheets_webapp_secret: str | None
    products_sheet_name: str
    orders_sheet_name: str
    order_items_sheet_name: str
    users_sheet_name: str
    support_sheet_name: str
    default_currency: str
    payment_card_number: str | None
    payment_card_holder: str | None
    support_username: str | None
    support_phone: str | None
    admin_ids: tuple[int, ...]
    gemini_api_key: str | None
    gemini_model: str

    @property
    def is_service_account_configured(self) -> bool:
        return bool(
            self.google_sheets_id
            and self.google_credentials_file
            and self.google_credentials_file.is_file()
        )

    @property
    def is_webapp_configured(self) -> bool:
        return bool(self.google_sheets_webapp_url)

    @property
    def is_google_sheets_configured(self) -> bool:
        return self.is_service_account_configured or self.is_webapp_configured

    @property
    def is_ai_configured(self) -> bool:
        return bool(self.gemini_api_key)


def load_settings() -> Settings:
    """Load settings from `.env` and environment variables."""
    bot_token = (os.getenv("BOT_TOKEN") or os.getenv("bot_token") or "").strip()
    if not bot_token:
        raise ValueError(
            "BOT_TOKEN topilmadi. Iltimos, .env faylida BOT_TOKEN (yoki bot_token) ni kiriting."
        )

    raw_creds = os.getenv("GOOGLE_CREDENTIALS_FILE", "").strip()
    creds_path: Path | None = None
    if raw_creds:
        candidate = Path(raw_creds)
        creds_path = candidate if candidate.is_absolute() else (BASE_DIR / candidate)

    sheets_id = os.getenv("GOOGLE_SHEETS_ID", "").strip() or None
    webapp_url = os.getenv("GOOGLE_SHEETS_WEBAPP_URL", "").strip() or None
    webapp_secret = os.getenv("GOOGLE_SHEETS_WEBAPP_SECRET", "").strip() or None
    support_username = os.getenv("SUPPORT_USERNAME", "").strip().lstrip("@") or None
    support_phone = os.getenv("SUPPORT_PHONE", "").strip() or None
    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip() or None

    return Settings(
        bot_token=bot_token,
        google_sheets_id=sheets_id,
        google_credentials_file=creds_path,
        google_sheets_webapp_url=webapp_url,
        google_sheets_webapp_secret=webapp_secret,
        products_sheet_name=os.getenv("GSHEETS_PRODUCTS_TAB", "Products").strip() or "Products",
        orders_sheet_name=os.getenv("GSHEETS_ORDERS_TAB", "Orders").strip() or "Orders",
        order_items_sheet_name=os.getenv("GSHEETS_ORDER_ITEMS_TAB", "OrderItems").strip()
        or "OrderItems",
        users_sheet_name=os.getenv("GSHEETS_USERS_TAB", "Users").strip() or "Users",
        support_sheet_name=os.getenv("GSHEETS_SUPPORT_TAB", "SupportTickets").strip()
        or "SupportTickets",
        default_currency=os.getenv("DEFAULT_CURRENCY", "so'm").strip() or "so'm",
        payment_card_number=os.getenv("PAYMENT_CARD_NUMBER", "").strip() or None,
        payment_card_holder=os.getenv("PAYMENT_CARD_HOLDER", "").strip() or None,
        support_username=support_username,
        support_phone=support_phone,
        admin_ids=_parse_admin_ids(os.getenv("ADMIN_IDS", "")),
        gemini_api_key=gemini_api_key,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest").strip()
        or "gemini-flash-lite-latest",
    )
