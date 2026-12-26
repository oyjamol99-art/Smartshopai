"""Central handler router registration."""

from __future__ import annotations

from aiogram import Dispatcher

from handlers import (
    account,
    admin_photos,
    admin_products,
    advertisement,
    ai_assistant,
    orders,
    products,
    reports,
    start,
    support,
)


def register_all_routers(dp: Dispatcher) -> None:
    """Register all feature routers in priority order."""
    dp.include_routers(
        start.router,
        admin_products.router,
        admin_photos.router,
        products.router,
        orders.router,
        ai_assistant.router,
        advertisement.router,
        reports.router,
        account.router,
        support.router,
    )
