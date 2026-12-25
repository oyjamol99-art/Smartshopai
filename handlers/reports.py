"""Sales Reports handlers backed by real Orders rows in Google Sheets."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Settings
from keyboards.inline import ReportCallback, reports_period_kb
from keyboards.menu_texts import BTN_SALES_REPORTS
from services.google_sheets import (
    GoogleSheetsError,
    GoogleSheetsService,
    SheetsNotConfiguredError,
)
from services.models import SalesSummary, format_amount

router = Router(name="reports")


def _format_report(summary: SalesSummary) -> str:
    lines = [
        f"📊 <b>{html.escape(summary.period_label)}</b>",
        "",
        f"🧾 <b>Buyurtmalar soni:</b> {summary.total_orders} ta",
        f"📦 <b>Sotilgan mahsulotlar:</b> {summary.total_units} dona",
        f"💰 <b>Umumiy tushum:</b> {html.escape(format_amount(summary.total_revenue, summary.currency))}",
        f"📈 <b>O‘rtacha chek:</b> {html.escape(format_amount(summary.average_order_value, summary.currency))}",
    ]

    if summary.top_products:
        lines.append("")
        lines.append("🏆 <b>Eng ko‘p sotilgan mahsulotlar:</b>")
        for idx, (name, qty, revenue) in enumerate(summary.top_products, start=1):
            lines.append(
                f"{idx}. {html.escape(name)} — {qty} dona "
                f"({html.escape(format_amount(revenue, summary.currency))})"
            )
    else:
        lines.append("")
        lines.append("<i>Ushbu davr uchun buyurtmalar qayd etilmagan.</i>")

    lines.append("")
    lines.append(f"🕒 Yangilangan: {summary.generated_at.strftime('%d.%m.%Y %H:%M')}")
    return "\n".join(lines)


async def _load_report_text(sheets_service: GoogleSheetsService, period: str) -> str:
    try:
        summary = await sheets_service.get_sales_summary(period=period)
        return _format_report(summary)
    except SheetsNotConfiguredError:
        return (
            "📊 <b>Sotuv hisobotlari</b>\n\n"
            "⚠️ Google Sheets integratsiyasi hali sozlanmagan.\n"
            "Real sotuv statistikasi Google Sheets jadvalidagi <code>Orders</code> "
            "varag‘i asosida avtomatik hisoblanadi.\n\n"
            "<i>Soxta statistika ko‘rsatilmaydi — .env faylida Google Sheets sozlamalarini kiriting.</i>"
        )
    except GoogleSheetsError as exc:
        return f"📊 <b>Sotuv hisobotlari</b>\n\n⚠️ {html.escape(str(exc))}"


@router.message(StateFilter("*"), F.text == BTN_SALES_REPORTS)
async def open_sales_reports(
    message: Message,
    state: FSMContext,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Open live sales reports for today (admin only)."""
    await state.clear()
    user_id = message.from_user.id if message.from_user else 0
    if user_id not in settings.admin_ids:
        await message.answer("🔒 Sotuv hisobotlari faqat administratorlar uchun.")
        return
    text = await _load_report_text(sheets_service, period="today")
    await message.answer(text, reply_markup=reports_period_kb(selected="today"))


@router.callback_query(ReportCallback.filter())
async def cb_sales_report_period(
    callback: CallbackQuery,
    callback_data: ReportCallback,
    settings: Settings,
    sheets_service: GoogleSheetsService,
) -> None:
    """Switch report timeframe (today, 7 days, 30 days, all)."""
    if callback.from_user.id not in settings.admin_ids:
        await callback.answer("Faqat administratorlar uchun!", show_alert=True)
        return
    period = callback_data.period or "today"
    text = await _load_report_text(sheets_service, period=period)
    if callback.message:
        try:
            await callback.message.edit_text(
                text,
                reply_markup=reports_period_kb(selected=period),
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                raise
    await callback.answer("Hisobot yangilandi")
