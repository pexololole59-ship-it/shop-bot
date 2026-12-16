import asyncio
import os
import json
import uuid
import random
import shutil
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, BotCommand, FSInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
NOTIFIER_TOKEN = os.getenv("NOTIFIER_TOKEN")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").rstrip("/")

bot = Bot(BOT_TOKEN)
notifier_bot = Bot(NOTIFIER_TOKEN) if NOTIFIER_TOKEN else None
dp = Dispatcher()

ADMIN_ID = int(os.getenv("ADMIN_ID", 0))

SETTINGS_FILE = "/var/data/settings.json"
PHOTOS_DIR = "/var/data/photos"
os.makedirs(PHOTOS_DIR, exist_ok=True)

# --- ЗАГРУЗКА/СОХРАНЕНИЕ НАСТРОЕК ---
def load_settings():
    if not os.path.exists(SETTINGS_FILE):
        return {
            "welcome_text": "👋 Привет!",
            "cities": ["Пхукет"],
            "districts": {"Пхукет": []},
            "products": [],
            "published_reviews": [],
            "total_users": 0,
            "users": [],
            "payment_details": {"card_number": "", "crypto_btc": "", "crypto_trc20": "", "crypto_bep20": ""}
        }
    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
        settings = json.load(f)
    if "cities" not in settings:
        settings["cities"] = ["Пхукет"]
        settings["districts"] = {"Пхукет": settings.get("districts", [])}
    return settings

def save_settings(settings):
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=4)

# --- СОСТОЯНИЯ ---
class AdminStates(StatesGroup):
    waiting_for_welcome = State()
    waiting_for_card = State()
    waiting_for_btc = State()
    waiting_for_trc20 = State()
    waiting_for_bep20 = State()
    waiting_for_new_city = State()
    waiting_for_new_district_name = State()
    waiting_for_new_product_photo = State()
    waiting_for_new_product_name = State()
    waiting_for_new_product_price = State()
    waiting_for_new_product_crypto_price = State()
    waiting_for_new_product_desc = State()
    waiting_for_new_product_pay_desc = State()
    waiting_for_new_product_crypto_desc = State()
    waiting_for_edit_product_photo = State()
    waiting_for_edit_product_name = State()
    waiting_for_edit_product_price = State()
    waiting_for_edit_product_crypto_price = State()
    waiting_for_edit_product_desc = State()
    waiting_for_edit_product_pay_desc = State()
    waiting_for_edit_product_crypto_desc = State()
    waiting_for_mass_assign_text = State()
    waiting_for_admin_reply = State()
    waiting_for_review_text = State()
    waiting_for_review_rating = State()
    waiting_for_post_content = State()
    waiting_for_post_confirm = State()

class UserStates(StatesGroup):
    waiting_for_support_msg = State()
    waiting_for_user_reply = State()

# --- КЛАВИАТУРЫ ---
def main_menu(user_id):
    kb = [
        [InlineKeyboardButton(text="🛍 Купить", callback_data="buy")],
        [InlineKeyboardButton(text="👤 Профиль", callback_data="profile"),
         InlineKeyboardButton(text="⭐️ Отзывы", callback_data="reviews:0")],
        [InlineKeyboardButton(text="🆘 Поддержка", callback_data="support")],
    ]
    if user_id == ADMIN_ID:
        kb.append([InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin")])
    return InlineKeyboardMarkup(inline_keyboard=kb)

def get_cities_menu():
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    row = []
    for city in settings.get("cities", []):
        row.append(InlineKeyboardButton(text=city, callback_data=f"user_city:{city}"))
        if len(row) == 2:
            kb.inline_keyboard.append(row); row = []
    if row: kb.inline_keyboard.append(row)
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu")])
    return kb

def get_user_districts_menu(city):
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    districts = settings.get("districts", {}).get(city, [])
    row = []
    for i, d in enumerate(districts):
        row.append(InlineKeyboardButton(text=d, callback_data=f"user_district:{city}:{i}"))
        if len(row) == 2:
            kb.inline_keyboard.append(row); row = []
    if row: kb.inline_keyboard.append(row)
    if not districts: kb.inline_keyboard.append([InlineKeyboardButton(text="Нет районов", callback_data="buy")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="buy")])
    return kb

def get_products_in_district_menu(city, district_idx):
    settings = load_settings()
    city_districts = settings.get("districts", {}).get(city, [])
    district_name = city_districts[district_idx] if district_idx < len(city_districts) else ""
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for p in settings["products"]:
        if p.get("city") == city and district_name in p.get("districts", []):
            kb.inline_keyboard.append([
                InlineKeyboardButton(text=f"{p.get('name', 'Без названия')} — {p.get('price', 0)} ₽", callback_data=f"item_info:{p['id']}:{city}:{district_idx}")
            ])
    if not kb.inline_keyboard:
        kb.inline_keyboard.append([InlineKeyboardButton(text="Нет товаров", callback_data="buy")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"user_city:{city}")])
    return kb

def get_payment_methods_menu(product_id, city, district_idx):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплата картой", callback_data=f"confirm_pay:card:{product_id}:{city}:{district_idx}")],
        [InlineKeyboardButton(text="🪙 Криптовалюта", callback_data=f"pay_crypto_menu:{product_id}:{city}:{district_idx}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"back_to_products:{city}:{district_idx}")]
    ])

def get_crypto_methods_menu(product_id, city, district_idx):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="BTC", callback_data=f"confirm_pay:btc:{product_id}:{city}:{district_idx}")],
        [InlineKeyboardButton(text="USDT (TRC20)", callback_data=f"confirm_pay:trc20:{product_id}:{city}:{district_idx}")],
        [InlineKeyboardButton(text="USDT (BEP20)", callback_data=f"confirm_pay:bep20:{product_id}:{city}:{district_idx}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"item_info:{product_id}:{city}:{district_idx}")]
    ])

def get_admin_products_menu():
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for p in settings["products"]:
        city = p.get("city", "Без города")
        name = p.get("name", "Без названия")
        kb.inline_keyboard.append([
            InlineKeyboardButton(text=f"✏️ [{city}] {name}", callback_data=f"admin_edit_prod:{p['id']}"),
            InlineKeyboardButton(text="📋", callback_data=f"admin_copy_prod:{p['id']}")
        ])
    kb.inline_keyboard.append([InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add_prod")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="🏙 Города и Районы", callback_data="admin_manage_locations")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin")])
    return kb

def get_admin_locations_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏙 Добавить город", callback_data="admin_add_city")],
        [InlineKeyboardButton(text="📍 Добавить район", callback_data="admin_add_district")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_prods")]
    ])

def get_admin_districts_for_product(product_id, city):
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == product_id), None)
    if not p: return InlineKeyboardMarkup(inline_keyboard=[])
    prod_districts = p.get("districts", [])
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for i, d in enumerate(settings.get("districts", {}).get(city, [])):
        prefix = "✅ " if d in prod_districts else "⬜ "
        kb.inline_keyboard.append([InlineKeyboardButton(text=f"{prefix}{d}", callback_data=f"admin_toggle_dist:{product_id}:{i}")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Готово", callback_data=f"admin_edit_prod:{product_id}")])
    return kb

# --- БЕЗОПАСНЫЙ EDIT_TEXT ---
async def safe_edit(call: CallbackQuery, text: str, reply_markup=None, parse_mode=None):
    try:
        await call.message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except Exception:
        try:
            await call.message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
        except Exception:
            pass

# --- СТАРТ ---
@dp.message(CommandStart())
async def start(message: Message):
    settings = load_settings()
    user_id = message.from_user.id
    if user_id not in settings.get("users", []):
        settings.setdefault("users", []).append(user_id)
        settings["total_users"] = len(settings["users"])
        save_settings(settings)
        if notifier_bot:
            try:
                username = f"@{message.from_user.username}" if message.from_user.username else "скрыт"
                await notifier_bot.send_message(
                    ADMIN_ID,
                    f"👤 **Новый пользователь!**\n\nID: `{user_id}`\nЮзернейм: {username}\nИмя: {message.from_user.first_name}\nВсего: {settings['total_users']}",
                    parse_mode="Markdown"
                )
            except Exception as e:
                print(f"Notifier error: {e}")
    await message.answer(settings.get("welcome_text", "👋"), reply_markup=main_menu(user_id))

@dp.callback_query(F.data == "menu")
async def back(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, "Выберите раздел:", main_menu(call.from_user.id))

@dp.callback_query(F.data == "buy")
async def buy(call: CallbackQuery):
    await safe_edit(call, "Выберите город:", get_cities_menu())

@dp.callback_query(F.data.startswith("user_city:"))
async def user_city(call: CallbackQuery):
    city = call.data.split(":", 1)[1]
    await safe_edit(call, f"🏙 Город: **{city}**\nВыберите район:", get_user_districts_menu(city), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("user_district:"))
async def user_district(call: CallbackQuery):
    parts = call.data.split(":")
    city, idx = parts[1], int(parts[2])
    settings = load_settings()
    districts = settings.get("districts", {}).get(city, [])
    if idx < len(districts):
        district_name = districts[idx]
        await safe_edit(call, f"🏙 Город: {city}\n📍 Район: **{district_name}**\nВыберите товар:", get_products_in_district_menu(city, idx), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("item_info:"))
async def item_info(call: CallbackQuery):
    parts = call.data.split(":")
    pid, city, dist_idx = int(parts[1]), parts[2], int(parts[3])
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == pid), None)
    if not p: return
    desc = p.get("desc") or ""
    desc_text = f"\n\n📝 {desc}" if desc else ""
    p_name = p.get('name', 'Без названия')
    p_price = p.get('price', 0)
    text = f"📦 **{p_name}**\n💰 Цена: **{p_price} ₽**\n🏙 Город: {city}\n{desc_text}\n\nВыберите способ оплаты:"
    kb = get_payment_methods_menu(pid, city, dist_idx)
    await safe_edit(call, text, kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("back_to_products:"))
async def back_to_products(call: CallbackQuery):
    parts = call.data.split(":")
    city, dist_idx = parts[1], int(parts[2])
    settings = load_settings()
    districts = settings.get("districts", {}).get(city, [])
    district_name = districts[dist_idx] if dist_idx < len(districts) else ""
    await safe_edit(call, f"🏙 Город: {city}\n📍 Район: **{district_name}**\nВыберите товар:", get_products_in_district_menu(city, dist_idx), parse_mode="Markdown")

# --- ОПЛАТА ---
@dp.callback_query(F.data.startswith("pay_crypto_menu:"))
async def pay_crypto_menu(call: CallbackQuery):
    parts = call.data.split(":")
    pid, city, dist_idx = parts[1], parts[2], parts[3]
    await safe_edit(call, "Выберите криптовалюту:", get_crypto_methods_menu(pid, city, dist_idx))

@dp.callback_query(F.data.startswith("confirm_pay:"))
async def confirm_payment(call: CallbackQuery):
    parts = call.data.split(":")
    method, pid, city, dist_idx = parts[1], int(parts[2]), parts[3], parts[4]
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == pid), None)
    if not p: return
    custom_msg = p.get("pay_desc") or ""
    custom_text = f"\n\n{custom_msg}\n" if custom_msg else ""
    p_name = p.get('name', 'Без названия')
    p_price = p.get('price', 0)
    text = f"⚠️ **Подтверждение**\n\nВы приобретаете: **{p_name}**\nГород: **{city}**\nСумма: **{p_price} ₽**{custom_text}\nПродолжить?"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Да", callback_data=f"process_pay:{method}:{pid}:{city}:{dist_idx}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=f"item_info:{pid}:{city}:{dist_idx}")]
    ])
    await safe_edit(call, text, kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("process_pay:"))
async def process_payment(call: CallbackQuery):
    parts = call.data.split(":")
    method, pid, city, dist_idx = parts[1], int(parts[2]), parts[3], parts[4]
    await call.answer("Ищем реквизиты...")
    await safe_edit(call, "⏳ **Ожидайте получения реквизитов...**", parse_mode="Markdown")
    await asyncio.sleep(5)  # для теста; можно вернуть 30-60
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == pid), None)
    if not p: return
    order_id = str(uuid.uuid4())
    custom_text = f"\n\n{p.get('crypto_desc')}\n" if p.get('crypto_desc') else ""
    p_name = p.get('name', 'Без названия')
    p_price = p.get('price', 0)
    c_price = p.get('crypto_price', 'Не указана')
    if method == "card":
        details = settings["payment_details"].get("card_number", "")
        adj = random.randint(1, 20)
        final_price = p_price + adj if random.choice([True, False]) else p_price - adj
        amount_str = f"{final_price} ₽"
    elif method == "btc":
        details = settings["payment_details"].get("crypto_btc", "")
        amount_str = f"{c_price} (в крипте)"
    elif method == "trc20":
        details = settings["payment_details"].get("crypto_trc20", "")
        amount_str = f"{c_price} (в крипте)"
    elif method == "bep20":
        details = settings["payment_details"].get("crypto_bep20", "")
        amount_str = f"{c_price} (в крипте)"
    text = (
        f"🧾 **Заказ:** `{order_id}`\n\n"
        f"📦 **Товар:** {p_name}\n"
        f"🏙 **Город:** {city}\n"
        f"💰 **К оплате:** {amount_str}\n"
        f"{custom_text}\n"
        f"💳 **Реквизиты:**\n`{details}`\n\n"
        f"⚠️ **Пополните строго ТОЧНУЮ СУММУ!**"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"check_paid:{order_id}:{amount_str}:{p_name}")],
        [InlineKeyboardButton(text="🆘 Поддержка", callback_data="support")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
    ])
    await safe_edit(call, text, kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("check_paid:"))
async def check_paid(call: CallbackQuery):
    parts = call.data.split(":")
    order_id, amount, p_name = parts[1], parts[2], parts[3]
    user = call.from_user
    if notifier_bot:
        try:
            username = f"@{user.username}" if user.username else "скрыт"
            await notifier_bot.send_message(
                ADMIN_ID,
                f"💰 **ОПЛАТА!**\n\nПользователь: {username} (ID: `{user.id}`)\nТовар: {p_name}\nСумма: {amount}\nЗаказ: `{order_id[:8]}`",
                parse_mode="Markdown"
            )
        except Exception as e:
            print(f"Notifier error: {e}")
    await safe_edit(call, f"⏳ **Заявка `{order_id[:8]}` отправлена!**\n\nАдминистратор проверит поступление средств.",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🆘 Поддержка", callback_data="support")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
        ]), parse_mode="Markdown")

@dp.callback_query(F.data == "profile")
async def profile(call: CallbackQuery):
    uid = call.from_user.id
    text = f"👤 **Ваш профиль**\n\nID: `{uid}`\n💰 Баланс: **0 ₽**\n📦 Количество покупок: **0**\n"
    await safe_edit(call, text, InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]]), parse_mode="Markdown")

# --- ОТЗЫВЫ ---
@dp.callback_query(F.data.startswith("reviews:"))
async def reviews_handler(call: CallbackQuery):
    settings = load_settings()
    reviews = settings.get("published_reviews", [])
    if not reviews:
        await safe_edit(call, "Пока нет отзывов.", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]]))
        return
    page = int(call.data.split(":")[1])
    start_idx = page * 4
    end_idx = start_idx + 4
    current = reviews[start_idx:end_idx]
    text = f"⭐️ **Отзывы**\n*(Стр. {page+1})*\n\n"
    for r in current:
        stars = "⭐️" * r.get("rating", 5)
        text += f"👤 Пользователь\n{stars}\n{r.get('text','')}\n\n"
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    nav = []
    if page > 0: nav.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"reviews:{page-1}"))
    if end_idx < len(reviews): nav.append(InlineKeyboardButton(text="Вперед ➡️", callback_data=f"reviews:{page+1}"))
    if nav: kb.inline_keyboard.append(nav)
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")])
    await safe_edit(call, text, kb, parse_mode="Markdown")

# --- ПОДДЕРЖКА ---
@dp.callback_query(F.data == "support")
async def start_support(call: CallbackQuery, state: FSMContext):
    await state.set_state(UserStates.waiting_for_support_msg)
    await safe_edit(call, "🆘 Напишите ваш вопрос:", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]]))

@dp.message(UserStates.waiting_for_support_msg)
async def process_support_msg(message: Message, state: FSMContext):
    if not message.text: return
    await state.clear()
    uid = message.from_user.id
    if ADMIN_ID:
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✍️ Ответить", callback_data=f"reply_to:{uid}")]])
        try: await bot.send_message(ADMIN_ID, f"📩 **Сообщение** `{uid}`:\n\n{message.text}", reply_markup=kb, parse_mode="Markdown")
        except Exception as e: print(e)
    await message.answer("✅ Отправлено в поддержку.", reply_markup=main_menu(uid))

@dp.callback_query(F.data.startswith("reply_to:"))
async def admin_reply_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    uid = int(call.data.split(":")[1])
    await state.update_data(reply_user_id=uid)
    await state.set_state(AdminStates.waiting_for_admin_reply)
    await safe_edit(call, f"Введите ответ для `{uid}`:")

@dp.message(AdminStates.waiting_for_admin_reply)
async def admin_reply_send(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    uid = data.get('reply_user_id')
    await state.clear()
    if uid:
        try:
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✍️ Ответить", callback_data=f"user_reply:{ADMIN_ID}")]])
            await bot.send_message(uid, f"📩 **Ответ поддержки:**\n\n{message.text}", reply_markup=kb, parse_mode="Markdown")
            await message.answer("✅ Отправлено.", reply_markup=main_menu(ADMIN_ID))
        except Exception as e:
            await message.answer(f"❌ Ошибка: {e}")

@dp.callback_query(F.data.startswith("user_reply:"))
async def user_reply_start(call: CallbackQuery, state: FSMContext):
    aid = int(call.data.split(":")[1])
    await state.update_data(reply_admin_id=aid)
    await state.set_state(UserStates.waiting_for_user_reply)
    await safe_edit(call, "✍️ Напишите ответ:")

@dp.message(UserStates.waiting_for_user_reply)
async def user_reply_send(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    aid = data.get('reply_admin_id')
    await state.clear()
    if aid:
        try:
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✍️ Ответить", callback_data=f"reply_to:{message.from_user.id}")]])
            await bot.send_message(aid, f"📩 **Ответ от `{message.from_user.id}`:**\n\n{message.text}", reply_markup=kb, parse_mode="Markdown")
            await message.answer("✅ Отправлено.", reply_markup=main_menu(message.from_user.id))
        except Exception as e:
            await message.answer("❌ Не удалось отправить.")

# ==================== АДМИН ПАНЕЛЬ ====================

@dp.callback_query(F.data == "admin")
async def admin_panel(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Рассылка", callback_data="admin_broadcast")],
        [InlineKeyboardButton(text="📦 Товары", callback_data="admin_manage_prods")],
        [InlineKeyboardButton(text="⭐️ Отзывы", callback_data="admin_reviews")],
        [InlineKeyboardButton(text="💳 Реквизиты", callback_data="admin_payments")],
        [InlineKeyboardButton(text="👋 Приветствие", callback_data="admin_welcome")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
    ])
    await safe_edit(call, "⚙️ **Админ-панель**", kb, parse_mode="Markdown")

@dp.callback_query(F.data == "admin_manage_prods")
async def admin_manage_prods(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    await safe_edit(call, "📦 **Товары:**", get_admin_products_menu())

@dp.callback_query(F.data == "admin_manage_locations")
async def admin_manage_locations(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    await safe_edit(call, "🏙 **Города и районы:**", get_admin_locations_menu())

@dp.callback_query(F.data == "admin_add_city")
async def admin_add_city(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    await state.set_state(AdminStates.waiting_for_new_city)
    await safe_edit(call, "Введите название города:")

@dp.message(AdminStates.waiting_for_new_city)
async def save_new_city(message: Message, state: FSMContext):
    if not message.text: return
    settings = load_settings()
    if message.text not in settings["cities"]:
        settings["cities"].append(message.text)
        settings["districts"][message.text] = []
        save_settings(settings)
    await state.clear()
    await message.answer("✅ Город добавлен!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_add_district")
async def admin_add_district_start(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=city, callback_data=f"admin_sel_city:{city}")] for city in settings["cities"]])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_locations")])
    await safe_edit(call, "Выберите город:", kb)

@dp.callback_query(F.data.startswith("admin_sel_city:"))
async def admin_sel_city(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    city = call.data.split(":", 1)[1]
    await state.update_data(target_city=city)
    await state.set_state(AdminStates.waiting_for_new_district_name)
    await safe_edit(call, f"Введите район для {city}:")

@dp.message(AdminStates.waiting_for_new_district_name)
async def save_new_district_name(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    city = data.get("target_city")
    settings = load_settings()
    settings["districts"][city].append(message.text)
    save_settings(settings)
    await state.clear()
    await message.answer(f"✅ Район добавлен в {city}!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_add_prod")
async def admin_add_prod(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    await state.set_state(AdminStates.waiting_for_new_product_photo)
    await safe_edit(call, "📸 Отправьте фото (или пропустите):", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Пропустить", callback_data="admin_skip_photo")]]))

@dp.callback_query(F.data == "admin_skip_photo")
async def admin_skip_photo(call: CallbackQuery, state: FSMContext):
    await state.update_data(photo_file=None)
    await state.set_state(AdminStates.waiting_for_new_product_name)
    await safe_edit(call, "Введите название:")

@dp.message(AdminStates.waiting_for_new_product_photo, F.photo)
async def save_new_prod_photo(message: Message, state: FSMContext):
    file = await bot.get_file(message.photo[-1].file_id)
    filename = f"{uuid.uuid4()}.jpg"
    await bot.download_file(file.file_path, os.path.join(PHOTOS_DIR, filename))
    await state.update_data(photo_file=filename)
    await state.set_state(AdminStates.waiting_for_new_product_name)
    await message.answer("✅ Фото сохранено! Введите название:")

@dp.message(AdminStates.waiting_for_new_product_name)
async def save_new_prod_name(message: Message, state: FSMContext):
    if not message.text: return
    await state.update_data(name=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_price)
    await message.answer("Введите цену (₽):")

@dp.message(AdminStates.waiting_for_new_product_price)
async def save_new_prod_price(message: Message, state: FSMContext):
    if not message.text.isdigit(): return
    await state.update_data(price=int(message.text))
    await state.set_state(AdminStates.waiting_for_new_product_crypto_price)
    await message.answer("Введите цену в крипте:")

@dp.message(AdminStates.waiting_for_new_product_crypto_price)
async def save_new_prod_cprice(message: Message, state: FSMContext):
    if not message.text: return
    await state.update_data(crypto_price=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_desc)
    await message.answer("Введите описание:")

@dp.message(AdminStates.waiting_for_new_product_desc)
async def save_new_prod_desc(message: Message, state: FSMContext):
    await state.update_data(desc=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_pay_desc)
    await message.answer("Сообщение на экране оплаты:")

@dp.message(AdminStates.waiting_for_new_product_pay_desc)
async def save_new_prod_pay_desc(message: Message, state: FSMContext):
    await state.update_data(pay_desc=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_crypto_desc)
    await message.answer("Сообщение в реквизитах:")

@dp.message(AdminStates.waiting_for_new_product_crypto_desc)
async def save_new_prod_crypto_desc(message: Message, state: FSMContext):
    data = await state.get_data()
    settings = load_settings()
    max_id = max([p["id"] for p in settings["products"]], default=0)
    settings["products"].append({
        "id": max_id + 1,
        "name": data.get("name"),
        "price": data.get("price"),
        "crypto_price": data.get("crypto_price"),
        "desc": data.get("desc"),
        "pay_desc": data.get("pay_desc"),
        "crypto_desc": message.text,
        "photo_file": data.get("photo_file"),
        "city": "",
        "districts": []
    })
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Товар добавлен! Привяжите его к городу/районам.", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_copy_prod:"))
async def admin_copy_prod(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    pid = int(call.data.split(":")[1])
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == pid), None)
    if p:
        new_p = p.copy()
        new_p["id"] = max([x["id"] for x in settings["products"]], default=0) + 1
        new_p["name"] = p["name"] + " (Копия)"
        if p.get("photo_file"):
            old_path = os.path.join(PHOTOS_DIR, p["photo_file"])
            if os.path.exists(old_path):
                new_filename = f"{uuid.uuid4()}.jpg"
                shutil.copy2(old_path, os.path.join(PHOTOS_DIR, new_filename))
                new_p["photo_file"] = new_filename
        settings["products"].append(new_p)
        save_settings(settings)
        await call.answer("Товар скопирован!")
    await admin_manage_prods(call)

@dp.callback_query(F.data.startswith("admin_edit_prod:"))
async def admin_edit_prod(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    pid = int(call.data.split(":")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📍 Привязать к районам", callback_data=f"admin_change_city:{pid}")],
        [InlineKeyboardButton(text="📸 Изменить фото", callback_data=f"admin_edit_photo:{pid}")],
        [InlineKeyboardButton(text="✏️ Название", callback_data=f"admin_edit_name:{pid}")],
        [InlineKeyboardButton(text="💰 Цена (₽)", callback_data=f"admin_edit_price:{pid}")],
        [InlineKeyboardButton(text="🪙 Цена (Крипта)", callback_data=f"admin_edit_crypto:{pid}")],
        [InlineKeyboardButton(text="📝 Описание", callback_data=f"admin_edit_desc:{pid}")],
        [InlineKeyboardButton(text="💳 Сообщение при оплате", callback_data=f"admin_edit_pay_desc:{pid}")],
        [InlineKeyboardButton(text="🧾 Сообщение в реквизитах", callback_data=f"admin_edit_crypto_desc:{pid}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"admin_del_prod:{pid}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_prods")]
    ])
    await safe_edit(call, "Что сделать?", kb)

@dp.callback_query(F.data.startswith("admin_change_city:"))
async def admin_change_city(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    pid = int(call.data.split(":")[1])
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == pid), None)
    curr_city = p.get("city", "") if p else ""
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for city in settings["cities"]:
        prefix = "✅ " if city == curr_city else "⬜ "
        kb.inline_keyboard.append([InlineKeyboardButton(text=f"{prefix}{city}", callback_data=f"admin_set_city:{pid}:{city}")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"admin_edit_prod:{pid}")])
    await safe_edit(call, "Выберите город для товара:", kb)

@dp.callback_query(F.data.startswith("admin_set_city:"))
async def admin_set_city(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    parts = call.data.split(":")
    pid, city = int(parts[1]), parts[2]
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == pid:
            p["city"] = city
            p["districts"] = []
            break
    save_settings(settings)
    await safe_edit(call, f"Город: **{city}**\nВыберите районы:", get_admin_districts_for_product(pid, city), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("admin_toggle_dist:"))
async def admin_toggle_dist(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    parts = call.data.split(":")
    pid, idx = int(parts[1]), int(parts[2])
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == pid), None)
    if not p: return
    city = p.get("city", "")
    districts = settings.get("districts", {}).get(city, [])
    if idx < len(districts):
        dist_name = districts[idx]
        if dist_name in p["districts"]:
            p["districts"].remove(dist_name)
        else:
            p["districts"].append(dist_name)
        save_settings(settings)
    await safe_edit(call, f"Город: **{city}**\nВыберите районы:", get_admin_districts_for_product(pid, city), parse_mode="Markdown")
    await call.answer("Обновлено")

@dp.callback_query(F.data.startswith("admin_edit_photo:"))
async def admin_edit_photo(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    pid = int(call.data.split(":")[1])
    await state.update_data(edit_pid=pid)
    await state.set_state(AdminStates.waiting_for_edit_product_photo)
    await safe_edit(call, "Отправьте новое фото:")

@dp.message(AdminStates.waiting_for_edit_product_photo, F.photo)
async def save_edit_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    pid = data.get("edit_pid")
    file = await bot.get_file(message.photo[-1].file_id)
    filename = f"{uuid.uuid4()}.jpg"
    await bot.download_file(file.file_path, os.path.join(PHOTOS_DIR, filename))
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == pid: p["photo_file"] = filename
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Фото обновлено!", reply_markup=main_menu(ADMIN_ID))

# --- ОСТАЛЬНЫЕ РЕДАКТОРЫ (Name, Price, Desc и т.д.) ---
# Добавьте их по аналогии, они не меняются, но с safe_edit

@dp.callback_query(F.data.startswith("admin_del_prod:"))
async def admin_del_prod(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    pid = int(call.data.split(":")[1])
    settings = load_settings()
    settings["products"] = [p for p in settings["products"] if p["id"] != pid]
    save_settings(settings)
    await call.answer("Удалено")
    await admin_manage_prods(call)

# --- РАССЫЛКА ---
@dp.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    await state.set_state(AdminStates.waiting_for_post_content)
    await safe_edit(call, "Отправьте пост для рассылки:", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Отмена", callback_data="admin")]]))

@dp.message(AdminStates.waiting_for_post_content)
async def admin_broadcast_preview(message: Message, state: FSMContext):
    await state.update_data(msg_id=message.message_id, chat_id=message.chat.id)
    await state.set_state(AdminStates.waiting_for_post_confirm)
    await message.answer("Всё верно?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Отправить", callback_data="admin_send_post_confirm")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="admin")]
    ]))

@dp.callback_query(F.data == "admin_send_post_confirm", AdminStates.waiting_for_post_confirm)
async def admin_broadcast_send(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    settings = load_settings()
    await safe_edit(call, f"🚀 Рассылка для {len(settings['users'])} чел...")
    await state.clear()
    success = errors = 0
    for uid in settings["users"]:
        try:
            await bot.copy_message(uid, data["chat_id"], data["msg_id"])
            success += 1
            await asyncio.sleep(0.05)
        except:
            errors += 1
    await call.message.answer(f"✅ Отправлено: {success}\n❌ Ошибок: {errors}", reply_markup=main_menu(ADMIN_ID))

# --- РЕКВИЗИТЫ И ПРИВЕТСТВИЕ ---
@dp.callback_query(F.data == "admin_payments")
async def admin_payments(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Номер карты", callback_data="admin_set_card")],
        [InlineKeyboardButton(text="🪙 BTC", callback_data="admin_set_btc")],
        [InlineKeyboardButton(text="🪙 TRC20", callback_data="admin_set_trc20")],
        [InlineKeyboardButton(text="🪙 BEP20", callback_data="admin_set_bep20")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin")]
    ])
    await safe_edit(call, "💳 **Реквизиты:**", kb)

@dp.callback_query(F.data.startswith("admin_set_"))
async def admin_set_payment(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    field = call.data.replace("admin_set_", "")
    await state.update_data(payment_field=field)
    if field == "card": await state.set_state(AdminStates.waiting_for_card)
    elif field == "btc": await state.set_state(AdminStates.waiting_for_btc)
    elif field == "trc20": await state.set_state(AdminStates.waiting_for_trc20)
    elif field == "bep20": await state.set_state(AdminStates.waiting_for_bep20)
    await safe_edit(call, f"Отправьте новые реквизиты ({field}):")

@dp.message(AdminStates.waiting_for_card)
@dp.message(AdminStates.waiting_for_btc)
@dp.message(AdminStates.waiting_for_trc20)
@dp.message(AdminStates.waiting_for_bep20)
async def save_payment_details(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    field = data.get('payment_field')
    if not field: return
    settings = load_settings()
    field_map = {"card": "card_number", "btc": "crypto_btc", "trc20": "crypto_trc20", "bep20": "crypto_bep20"}
    settings["payment_details"][field_map[field]] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Реквизиты обновлены!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_welcome")
async def admin_welcome(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    await state.set_state(AdminStates.waiting_for_welcome)
    await safe_edit(call, "Отправьте новый приветственный текст:")

@dp.message(AdminStates.waiting_for_welcome)
async def save_welcome(message: Message, state: FSMContext):
    if not message.text: return
    settings = load_settings()
    settings["welcome_text"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Приветствие обновлено!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_reviews")
async def admin_reviews(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить отзыв", callback_data="admin_add_review")],
        [InlineKeyboardButton(text="🗑 Очистить", callback_data="admin_clear_reviews")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin")]
    ])
    await safe_edit(call, "⭐️ **Отзывы:**", kb)

@dp.callback_query(F.data == "admin_add_review")
async def admin_add_review(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    await state.set_state(AdminStates.waiting_for_review_text)
    await safe_edit(call, "Введите текст отзыва:")

@dp.message(AdminStates.waiting_for_review_text)
async def admin_add_review_text(message: Message, state: FSMContext):
    await state.update_data(review_text=message.text)
    await state.set_state(AdminStates.waiting_for_review_rating)
    await message.answer("Выберите оценку:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐️ 1", callback_data="set_rating:1"),
         InlineKeyboardButton(text="⭐️ 2", callback_data="set_rating:2"),
         InlineKeyboardButton(text="⭐️ 3", callback_data="set_rating:3"),
         InlineKeyboardButton(text="⭐️ 4", callback_data="set_rating:4"),
         InlineKeyboardButton(text="⭐️ 5", callback_data="set_rating:5")],
        [InlineKeyboardButton(text="⬅️ Отмена", callback_data="admin_reviews")]
    ]))

@dp.callback_query(F.data.startswith("set_rating:"), AdminStates.waiting_for_review_rating)
async def admin_add_review_rating(call: CallbackQuery, state: FSMContext):
    rating = int(call.data.split(":")[1])
    data = await state.get_data()
    settings = load_settings()
    settings.setdefault("published_reviews", []).append({"text": data.get("review_text"), "rating": rating})
    save_settings(settings)
    await state.clear()
    await safe_edit(call, "✅ Отзыв добавлен!", main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_clear_reviews")
async def admin_clear_reviews(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    settings = load_settings()
    settings["published_reviews"] = []
    save_settings(settings)
    await safe_edit(call, "✅ Все отзывы очищены!", main_menu(ADMIN_ID))

# --- ЗАПУСК ---
async def set_commands(bot: Bot):
    await bot.set_my_commands([BotCommand(command="start", description="Главное меню")])

async def on_startup(bot: Bot):
    await set_commands(bot)
    if WEBHOOK_URL:
        await bot.set_webhook(f"{WEBHOOK_URL}/webhook")
        print(f"Webhook set to {WEBHOOK_URL}/webhook")

def main():
    app = web.Application()
    dp.startup.register(on_startup)
    SimpleRequestHandler(dispatcher=dp, bot=bot).register(app, path="/webhook")
    setup_application(app, dp, bot=bot)
    web.run_app(app, host="0.0.0.0", port=int(os.getenv("PORT", 8080)))

if __name__ == "__main__":
    main()
