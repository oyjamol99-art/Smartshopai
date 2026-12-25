# SmartShop AI — Telegram Bot (Python + Aiogram 3)

**SmartShop AI** — o‘zbek tilidagi zamonaviy savdo, buyurtma boshqaruvi, AI sotuv yordamchisi va hisobotlar uchun Telegram bot.

## Asosiy menyu (har qatorda 2 ta tugma)

| Chap tugma | O‘ng tugma |
| --- | --- |
| 🛍 Mahsulotlar | 🛒 Buyurtma berish |
| 🤖 AI Sotuv Yordamchisi | 📢 Reklama yaratish |
| 📊 Sotuv hisobotlari | 👤 Mening hisobim |
| 🆘 Yordam va qo‘llab-quvvatlash | |

## Loyiha tuzilmasi

```text
smart shop ai/
├── bot.py                    # Botni ishga tushirish nuqtasi
├── config.py                 # .env dan konfiguratsiya yuklash
├── requirements.txt          # Python kutubxonalari
├── .env.example              # Konfiguratsiya namunasi
├── keyboards/
│   ├── menu_texts.py         # Tugma matnlari (yagona manba)
│   ├── reply.py              # Reply klaviaturalar (asosiy menyu 2 tadan)
│   └── inline.py             # Inline klaviaturalar va CallbackData
├── states/
│   └── forms.py              # FSM holatlari (buyurtma, AI, reklama, murojaat)
├── services/
│   ├── models.py             # Product, OrderRecord, SalesSummary modellari
│   ├── google_sheets.py      # Google Sheets bilan async-xavfsiz integratsiya
│   └── ai_service.py         # AI Sotuv Yordamchisi va reklama matnlari xizmati
└── handlers/
    ├── __init__.py           # Barcha routerlarni ro‘yxatdan o‘tkazish
    ├── start.py              # /start, /menu, /cancel
    ├── products.py           # 1. Mahsulotlar
    ├── orders.py             # 2. Buyurtma berish
    ├── ai_assistant.py       # 3. AI Sotuv Yordamchisi
    ├── advertisement.py      # 4. Reklama yaratish
    ├── reports.py            # 5. Sotuv hisobotlari
    ├── account.py            # 6. Mening hisobim
    └── support.py            # 7. Yordam va qo‘llab-quvvatlash
```

## Google Sheets integratsiyasi

Bot production rejimida **hech qanday soxta mahsulot yoki soxta statistika ishlatmaydi**. Barcha ma’lumotlar Google Sheets orqali o‘qiladi va yoziladi.

### Ulash bosqichlari
1. Google Cloud Console’da **Google Sheets API** ni yoqing va **Service Account** yarating.
2. Service Account JSON kalit faylini `credentials/google_service_account.json` ga joylashtiring.
3. Google Sheets jadvalini yaratib, uni Service Account email manziliga **Editor** huquqi bilan ulashing.
4. `.env` fayliga quyidagilarni qo‘shing (`.env.example` dan namuna oling):
   ```env
   BOT_TOKEN=...
   GOOGLE_SHEETS_ID=your_spreadsheet_id
   GOOGLE_CREDENTIALS_FILE=credentials/google_service_account.json
   ```
5. Bot ishga tushganda quyidagi 5 ta varaq qo‘llab-quvvatlanadi:
   - **`Products`**: `id`, `name`, `category`, `price`, `currency`, `stock`, `description`, `is_active`, `image_url`, `image_file_id`, `sale_type` (`READY` / `PREORDER`), `eta_days`
   - **`Orders`**: `order_id`, `created_at`, `user_id`, `username`, `customer_name`, `phone`, `product_id`, `product_name`, `quantity`, `unit_price`, `total_price`, `status` (`new`, `confirmed`, `preparing`, `shipping`, `arrived`, `delivered`, `cancelled`), `notes`, `address`, `order_type`, `payment_method` (`cash` / `card`), `payment_status` (`unpaid` / `pending_verification` / `paid`)
   - **`OrderItems`**: `order_id`, `product_id`, `product_name`, `sale_type`, `quantity`, `unit_price`, `subtotal`, `currency`
   - **`Users`**: `user_id`, `full_name`, `username`, `phone`, `registered_at`
   - **`SupportTickets`**: `ticket_id`, `created_at`, `user_id`, `full_name`, `message`, `status`

## Ishga tushirish (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python bot.py
```
