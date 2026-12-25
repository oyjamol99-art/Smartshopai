"""AI Sales Assistant and Advertisement Copywriting service for SmartShop AI.

Uses Google Gemini API via aiohttp when `GEMINI_API_KEY` is configured.
When no AI key is configured yet, it clearly states the configuration status
and builds structured Uzbek responses strictly from user-provided or real
Google Sheets data (never fake products).
"""

from __future__ import annotations

import logging
from typing import Sequence

import aiohttp

from config import Settings
from services.models import Product

logger = logging.getLogger(__name__)

MODE_TITLES = {
    "recommend": "Mahsulot tavsiyasi",
    "objection": "Mijoz e’tiroziga javob",
    "script": "Sotuv skripti",
    "general": "Erkin sotuv maslahati",
}

PLATFORM_LABELS = {
    "telegram": "Telegram kanal / guruh posti",
    "instagram": "Instagram post / Reels tavsifi",
    "short": "Qisqa sotuv e’loni",
}

TONE_LABELS = {
    "professional": "Rasmiy va ishonchli",
    "persuasive": "Faol va sotuvchan",
    "friendly": "Samimiy va sodda",
}


class AIService:
    """Async AI helper for sales consulting and advertisement creation."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def is_configured(self) -> bool:
        return self._settings.is_ai_configured

    async def _call_gemini(self, system_prompt: str, user_prompt: str) -> str | None:
        if not self._settings.gemini_api_key:
            return None

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._settings.gemini_model}:generateContent"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.6, "maxOutputTokens": 900},
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._settings.gemini_api_key,
        }

        timeout = aiohttp.ClientTimeout(total=25)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload, headers=headers) as response:
                    if response.status != 200:
                        body = await response.text()
                        logger.warning("Gemini API xatosi (%s): %s", response.status, body[:300])
                        return None
                    data = await response.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        return None
                    parts = candidates[0].get("content", {}).get("parts") or []
                    text = "".join(
                        part.get("text", "")
                        for part in parts
                        if not part.get("thought")
                    ).strip()
                    return text or None
        except Exception:
            logger.exception("Gemini API so‘rovida xatolik")
            return None

    async def answer_sales_query(
        self,
        *,
        query: str,
        mode: str,
        products: Sequence[Product] | None = None,
    ) -> str:
        """Respond to a user's sales assistant prompt in Uzbek."""
        catalog_context = ""
        if products:
            lines = [
                f"- {p.name} | Kategoriya: {p.category} | Narx: {p.formatted_price} | Qoldiq: {p.stock}"
                for p in products[:30]
            ]
            catalog_context = "Do‘konning real mahsulotlar katalogi:\n" + "\n".join(lines)
        else:
            catalog_context = (
                "Hozircha ulangan Google Sheets katalogida faol mahsulotlar yo‘q. "
                "Hech qanday soxta mahsulot yoki narx to‘qib chiqarma."
            )

        if self.is_configured:
            system_prompt = (
                "Siz SmartShop AI tizimining professional o‘zbek tilidagi AI Sotuv Yordamchisisiz. "
                "Javoblaringiz qisqa, aniq, amaliy va mijozga yo‘naltirilgan bo‘lsin. "
                "Hech qachon mavjud bo‘lmagan soxta mahsulot yoki narxlarni o‘ylab topmang. "
                "Matnni faqat Telegram HTML formatida yozing (faqat <b>, <i> teglari va oddiy ro‘yxatlar; "
                "Markdown belgilarini — **, ##, > — ishlatmang).\n\n"
                f"Faol rejim: {MODE_TITLES.get(mode, 'Erkin sotuv maslahati')}\n"
                f"{catalog_context}"
            )
            generated = await self._call_gemini(system_prompt, query)
            if generated:
                return generated

        # Clean structured fallback without fabricating fake products
        mode_name = MODE_TITLES.get(mode, "Erkin sotuv maslahati")
        catalog_note = (
            f"📦 Katalogda {len(products)} ta faol mahsulot mavjud."
            if products
            else "📦 Katalog hozircha bo‘sh yoki Google Sheets ulanmagan."
        )
        return (
            f"🤖 <b>AI Sotuv Yordamchisi — {mode_name}</b>\n\n"
            f"So‘rovingiz qabul qilindi: <i>{query}</i>\n\n"
            "📌 <b>Tavsiya etilgan sotuv tuzilmasi:</b>\n"
            "1. Mijozning asosiy ehtiyojini 1–2 ta aniqlashtiruvchi savol bilan aniqlang.\n"
            "2. Faqat katalogdagi real mahsulotning foydasi va afzalliklarini aniq ko‘rsating.\n"
            "3. Yakunda aniq harakatga chaqiruv (buyurtma berish yoki maslahat olish) taklif qiling.\n\n"
            f"{catalog_note}\n"
            "ℹ️ <i>To‘liq generativ AI javoblari uchun .env faylida GEMINI_API_KEY ni kiriting.</i>"
        )

    async def generate_advertisement(
        self,
        *,
        platform: str,
        product_name: str,
        offer_details: str,
        tone: str,
    ) -> str:
        """Generate a clean Uzbek advertisement strictly from user-provided details."""
        platform_label = PLATFORM_LABELS.get(platform, "Ijtimoiy tarmoq posti")
        tone_label = TONE_LABELS.get(tone, "Rasmiy va ishonchli")

        if self.is_configured:
            system_prompt = (
                "Siz professional o‘zbek tilidagi marketing va kopirayting mutaxassisisiz. "
                "Faqat foydalanuvchi bergan ma’lumotlar asosida toza, sotuvchan reklama matni yozing. "
                "Soxta chegirma, soxta narx yoki berilmagan faktlarni qo‘shmang. "
                "Matnni faqat Telegram HTML formatida yozing (faqat <b>, <i> teglari; "
                "Markdown belgilarini — **, ## — ishlatmang)."
            )
            user_prompt = (
                f"Platforma: {platform_label}\n"
                f"Uslub: {tone_label}\n"
                f"Mahsulot / xizmat nomi: {product_name}\n"
                f"Asosiy tafsilotlar va afzalliklar: {offer_details}\n\n"
                "Tayyor reklama matnini o‘zbek tilida yozing."
            )
            generated = await self._call_gemini(system_prompt, user_prompt)
            if generated:
                return generated

        # Deterministic template strictly using user-entered real inputs
        header = {
            "professional": f"✨ <b>{product_name}</b>",
            "persuasive": f"🔥 <b>{product_name} — bugunoq buyurtma bering!</b>",
            "friendly": f"👋 <b>{product_name} siz uchun tayyor!</b>",
        }.get(tone, f"✨ <b>{product_name}</b>")

        cta = {
            "telegram": "🛒 Buyurtma berish uchun botdagi «Buyurtma berish» bo‘limidan foydalaning.",
            "instagram": "📩 Buyurtma va batafsil ma’lumot uchun Direct orqali yozing yoki profil havolasiga o‘ting.",
            "short": "🛒 Hoziroq buyurtma bering!",
        }.get(platform, "🛒 Buyurtma berish uchun biz bilan bog‘laning.")

        return (
            f"{header}\n\n"
            f"📌 <b>Asosiy tafsilotlar:</b>\n"
            f"{offer_details}\n\n"
            f"{cta}\n\n"
            f"🏷 Format: <i>{platform_label}</i> | Uslub: <i>{tone_label}</i>"
        )
