"""Finite State Machine (FSM) states for multi-step user flows."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class OrderStates(StatesGroup):
    choosing_product = State()
    choosing_quantity = State()
    entering_full_name = State()
    entering_phone = State()
    entering_address = State()
    choosing_payment = State()
    confirming = State()


class AIAssistantStates(StatesGroup):
    chatting = State()


class AdvertisementStates(StatesGroup):
    choosing_platform = State()
    entering_product_name = State()
    entering_offer_details = State()
    choosing_tone = State()


class SupportStates(StatesGroup):
    entering_message = State()


class AdminPhotoStates(StatesGroup):
    entering_product_id = State()
    uploading_photo = State()


class AdminProductStates(StatesGroup):
    choosing_sale_type = State()
    entering_name = State()
    entering_category = State()
    entering_price = State()
    entering_stock_or_eta = State()
    entering_description = State()
    uploading_photo = State()
