"""Entry point for the SmartShop AI Telegram bot (Aiogram 3)."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from config import load_settings
from handlers import register_all_routers
from services.ai_service import AIService
from services.cart_service import CartService
from services.google_sheets import GoogleSheetsError, GoogleSheetsService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("smartshop_ai")


async def _configure_bot_commands(bot: Bot) -> None:
    commands = [
        BotCommand(command="start", description="Botni ishga tushirish"),
        BotCommand(command="menu", description="Asosiy menyuni ochish"),
        BotCommand(command="savat", description="Savatni ko‘rish"),
        BotCommand(command="orders", description="Buyurtmalarni boshqarish (Admin)"),
        BotCommand(command="add_product", description="Yangi mahsulot qo‘shish (Admin)"),
        BotCommand(command="upload_photo", description="Mahsulot rasmini yuklash (Admin)"),
        BotCommand(command="cancel", description="Joriy amalni bekor qilish"),
    ]
    await bot.set_my_commands(commands)


async def main() -> None:
    settings = load_settings()
    sheets_service = GoogleSheetsService(settings)
    ai_service = AIService(settings)
    cart_service = CartService()

    if sheets_service.is_configured:
        try:
            await sheets_service.ensure_worksheets()
            logger.info("Google Sheets varaqlari tayyor holatda.")
        except GoogleSheetsError as exc:
            logger.warning("Google Sheets boshlang‘ich tekshiruvida xatolik: %s", exc)
    else:
        logger.info(
            "Google Sheets hali sozlanmagan (.env da GOOGLE_SHEETS_ID va GOOGLE_CREDENTIALS_FILE)."
        )

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(
        storage=MemoryStorage(),
        settings=settings,
        sheets_service=sheets_service,
        ai_service=ai_service,
        cart_service=cart_service,
    )
    register_all_routers(dp)

    await _configure_bot_commands(bot)
    logger.info("SmartShop AI bot ishga tushirildi.")

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("SmartShop AI bot to‘xtatildi.")
