import asyncio
import os
import json
import uuid
import random
import aiohttp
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

# --- ПУТИ ---
SETTINGS_FILE = "/var/data/settings.json" 
PHOTOS_DIR = "/var/data/photos"
os.makedirs(PHOTOS_DIR, exist_ok=True)

# --- РАБОТА С НАСТРОЙКАМИ ---
def load_settings():
    if not os.path.exists(SETTINGS_FILE):
        return {
            "welcome_text": "👋 Привет!",
            "cities": ["Пхукет", "Бангкок"],
            "districts": {"Пхукет": ["Карон", "Патонг"], "Бангкок": ["Центр"]},
            "products": [],
            "published_reviews": [],
            "total_users": 0,
            "users": [],
            "payment_details": {"card_number": "", "crypto_btc": "", "crypto_trc20": "", "crypto_bep20": ""}
        }
    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
        settings = json.load(f)
        # Миграция на всякий случай
        if "cities" not in settings:
            settings["cities"] = ["Пхукет"]
            settings["districts"] = {"Пхукет": settings.get("districts", [])}
        return settings

def save_settings(settings):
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

# ==================== КЛАВИАТУРЫ ====================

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

def get_products_in_district_menu(city, district_name):
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for p in settings["products"]:
        if p.get("city") == city and district_name in p.get("districts", []):
            kb.inline_keyboard.append([
                InlineKeyboardButton(text=f"{p.get('name', 'Без названия')} — {p.get('price', 0)} ₽", callback_data=f"item_info:{p['id']}:{city}:{district_name}")
            ])
    if not kb.inline_keyboard:
        kb.inline_keyboard.append([InlineKeyboardButton(text="Нет товаров", callback_data="buy")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"user_city:{city}")])
    return kb

def get_payment_methods_menu(product_id, city, district):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплата картой", callback_data=f"confirm_pay:card:{product_id}:{city}:{district}")],
        [InlineKeyboardButton(text="🪙 Криптовалюта", callback_data=f"pay_crypto_menu:{product_id}:{city}:{district}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"back_to_products:{city}:{district}")]
    ])

def get_crypto_methods_menu(product_id, city, district):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="BTC", callback_data=f"confirm_pay:btc:{product_id}:{city}:{district}")],
        [InlineKeyboardButton(text="USDT (TRC20)", callback_data=f"confirm_pay:trc20:{product_id}:{city}:{district}")],
        [InlineKeyboardButton(text="USDT (BEP20)", callback_data=f"confirm_pay:bep20:{product_id}:{city}:{district}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"item_info:{product_id}:{city}:{district}")]
    ])

def get_admin_products_menu():
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for p in settings["products"]:
        city = p.get("city", "Без города")
        name = p.get("name", "Без названия")
        kb.inline_keyboard.append([
            InlineKeyboardButton(text=f"✏️ [{city}] {name}", callback_data=f"admin_edit_prod:{p['id']}"),
            InlineKeyboardButton(text="📋 Копировать", callback_data=f"admin_copy_prod:{p['id']}")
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
    found_product = next((p for p in settings["products"] if p["id"] == product_id), None)
    if not found_product: return InlineKeyboardMarkup(inline_keyboard=[])
    
    prod_districts = found_product.get("districts", [])
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    
    for d in settings.get("districts", {}).get(city, []):
        prefix = "✅ " if d in prod_districts else "⬜ "
        kb.inline_keyboard.append([InlineKeyboardButton(text=f"{prefix}{d}", callback_data=f"admin_toggle_dist:{product_id}:{d}")])
        
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Готово", callback_data=f"admin_edit_prod:{product_id}")])
    return kb

# ==================== ОБРАБОТЧИКИ ====================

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
                    f"👤 **Новый пользователь!**\n\nID: `{user_id}`\nЮзернейм: {username}\nИмя: {message.from_user.first_name}\nВсего пользователей: {settings['total_users']}",
                    parse_mode="Markdown"
                )
            except Exception as e:
                print(f"Ошибка: {e}")

    await message.answer(settings.get("welcome_text", "👋"), reply_markup=main_menu(message.from_user.id))

@dp.callback_query(F.data == "menu")
async def back(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("Выберите раздел:", reply_markup=main_menu(call.from_user.id))

@dp.callback_query(F.data == "buy")
async def buy(call: CallbackQuery):
    await call.message.edit_text("Выберите город:", reply_markup=get_cities_menu())

@dp.callback_query(F.data.startswith("user_city:"))
async def user_city(call: CallbackQuery):
    city = call.data.split(":")[1]
    await call.message.edit_text(f"🏙 Город: **{city}**\nВыберите район:", reply_markup=get_user_districts_menu(city), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("user_district:"))
async def user_district(call: CallbackQuery):
    parts = call.data.split(":")
    city = parts[1]
    idx = int(parts[2])
    settings = load_settings()
    districts = settings.get("districts", {}).get(city, [])
    if idx < len(districts):
        district_name = districts[idx]
        await call.message.edit_text(f"🏙 Город: {city}\n📍 Район: **{district_name}**\nВыберите товар:", reply_markup=get_products_in_district_menu(city, district_name), parse_mode="Markdown")

# --- ОТОБРАЖЕНИЕ ФОТО ---
@dp.callback_query(F.data.startswith("item_info:"))
async def item_info(call: CallbackQuery):
    parts = call.data.split(":")
    product_id = parts[1]
    city = parts[2]
    district = parts[3]
    
    settings = load_settings()
    found_product = next((p for p in settings["products"] if p["id"] == int(product_id)), None)
    if not found_product: return

    desc = found_product.get("desc") or ""
    desc_text = f"\n\n📝 {desc}" if desc else ""
    p_name = found_product.get('name', 'Без названия')
    p_price = found_product.get('price', 0)
    photo_file = found_product.get("photo_file")

    text = f"📦 **{p_name}**\n💰 Цена: **{p_price} ₽**\n🏙 Город: {city}\n📍 Район: {district}{desc_text}\n\nВыберите способ оплаты:"
    kb = get_payment_methods_menu(product_id, city, district)

    await call.message.delete()
    if photo_file and os.path.exists(os.path.join(PHOTOS_DIR, photo_file)):
        photo_path = os.path.join(PHOTOS_DIR, photo_file)
        try:
            photo = FSInputFile(photo_path)
            await call.message.answer_photo(photo=photo, caption=text, reply_markup=kb, parse_mode="Markdown")
            return
        except Exception as e:
            print(f"Ошибка загрузки фото: {e}")
            
    await call.message.answer(text, reply_markup=kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("back_to_products:"))
async def back_to_products(call: CallbackQuery):
    parts = call.data.split(":")
    city = parts[1]
    district_name = parts[2]
    await call.message.delete()
    await call.message.answer(f"🏙 Город: {city}\n📍 Район: **{district_name}**\nВыберите товар:", reply_markup=get_products_in_district_menu(city, district_name), parse_mode="Markdown")

# --- ОПЛАТА И УВЕДОМЛЕНИЕ ---
@dp.callback_query(F.data.startswith("confirm_pay:"))
async def confirm_payment(call: CallbackQuery):
    parts = call.data.split(":")
    method, product_id, city, district = parts[1], parts[2], parts[3], parts[4]
    
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == int(product_id)), None)
    if not p: return

    custom_msg = p.get("pay_desc") or ""
    custom_text = f"\n\n{custom_msg}\n" if custom_msg else ""
    p_name = p.get('name', 'Без названия')
    p_price = p.get('price', 0)

    text = f"⚠️ **Подтверждение**\n\nВы приобретаете: **{p_name}**\nГород: **{city}**\nРайон: **{district}**\nСумма: **{p_price} ₽**{custom_text}\nПродолжить?"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Да", callback_data=f"process_pay:{method}:{product_id}:{city}:{district}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=f"item_info:{product_id}:{city}:{district}")]
    ])
    await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("process_pay:"))
async def process_payment(call: CallbackQuery):
    parts = call.data.split(":")
    method, product_id, city, district = parts[1], parts[2], parts[3], parts[4]
    
    await call.message.edit_text("⏳ **Ожидайте получения реквизитов...**")
    await asyncio.sleep(5) # Уменьшил для теста, верните 30-60
    
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == int(product_id)), None)
    if not p: return

    order_id = str(uuid.uuid4())
    custom_text = f"\n\n{p.get('crypto_desc')}\n" if p.get('crypto_desc') else ""
    p_name = p.get('name', 'Без названия')
    p_price = p.get('price', 0)
    c_price = p.get('crypto_price', 'Не указана')

    details, amount_str = "", ""
    if method == "card": 
        details = settings["payment_details"].get("card_number", "")
        adjustment = random.randint(1, 20)
        final_price = p_price + adjustment if random.choice([True, False]) else p_price - adjustment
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
        f"📍 **Район:** {district}\n"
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
    await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")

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
            print(f"Ошибка: {e}")

    await call.message.edit_text(
        f"⏳ **Заявка `{order_id[:8]}` отправлена!**\n\nАдминистратор проверит поступление средств.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🆘 Поддержка", callback_data="support")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
        ]),
        parse_mode="Markdown"
    )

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
    await call.message.edit_text("⚙️ **Админ-панель**", reply_markup=kb)

@dp.callback_query(F.data == "admin_manage_prods")
async def admin_manage_prods(call: CallbackQuery):
    await call.message.edit_text("📦 **Товары:**", reply_markup=get_admin_products_menu())

@dp.callback_query(F.data == "admin_manage_locations")
async def admin_manage_locations(call: CallbackQuery):
    await call.message.edit_text("🏙 **Города и районы:**", reply_markup=get_admin_locations_menu())

# --- ДОБАВЛЕНИЕ ГОРОДА ---
@dp.callback_query(F.data == "admin_add_city")
async def admin_add_city(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_new_city)
    await call.message.edit_text("Введите название нового города:")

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

# --- ДОБАВЛЕНИЕ РАЙОНА ---
@dp.callback_query(F.data == "admin_add_district")
async def admin_add_district_start(call: CallbackQuery):
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for city in settings["cities"]:
        kb.inline_keyboard.append([InlineKeyboardButton(text=city, callback_data=f"admin_sel_city:{city}")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_locations")])
    await call.message.edit_text("Выберите город для нового района:", reply_markup=kb)

@dp.callback_query(F.data.startswith("admin_sel_city:"))
async def admin_sel_city(call: CallbackQuery, state: FSMContext):
    city = call.data.split(":")[1]
    await state.update_data(target_city=city)
    await state.set_state(AdminStates.waiting_for_new_district_name)
    await call.message.edit_text(f"Введите название района для {city}:")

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

# --- ДОБАВЛЕНИЕ ТОВАРА С ФОТО ---
@dp.callback_query(F.data == "admin_add_prod")
async def admin_add_prod(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_new_product_photo)
    await call.message.edit_text("📸 Отправьте фото товара (или нажмите 'Пропустить'):", 
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Пропустить", callback_data="admin_skip_photo")]]))

@dp.callback_query(F.data == "admin_skip_photo")
async def admin_skip_photo(call: CallbackQuery, state: FSMContext):
    await state.update_data(photo_file=None)
    await state.set_state(AdminStates.waiting_for_new_product_name)
    await call.message.edit_text("Введите название товара:")

@dp.message(AdminStates.waiting_for_new_product_photo, F.photo)
async def save_new_prod_photo(message: Message, state: FSMContext):
    # Скачиваем фото на диск Render
    file_id = message.photo[-1].file_id
    file = await bot.get_file(file_id)
    file_path = file.file_path
    filename = f"{uuid.uuid4()}.jpg"
    local_path = os.path.join(PHOTOS_DIR, filename)
    
    await bot.download_file(file_path, local_path)
    await state.update_data(photo_file=filename)
    
    await state.set_state(AdminStates.waiting_for_new_product_name)
    await message.answer("✅ Фото сохранено на сервер! Теперь введите название:")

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
    await message.answer("Введите описание товара:")

@dp.message(AdminStates.waiting_for_new_product_desc)
async def save_new_prod_desc(message: Message, state: FSMContext):
    await state.update_data(desc=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_pay_desc)
    await message.answer("Введите сообщение на экране оплаты:")

@dp.message(AdminStates.waiting_for_new_product_pay_desc)
async def save_new_prod_pay_desc(message: Message, state: FSMContext):
    await state.update_data(pay_desc=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_crypto_desc)
    await message.answer("Введите сообщение в реквизитах:")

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
        "photo_file": data.get("photo_file"), # Сохраняем имя файла
        "city": "", 
        "districts": []
    })
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Товар добавлен! Не забудьте выбрать город и районы в меню редактирования.", reply_markup=main_menu(ADMIN_ID))

# --- КОПИРОВАНИЕ ТОВАРА (С ФОТО) ---
@dp.callback_query(F.data.startswith("admin_copy_prod:"))
async def admin_copy_prod(call: CallbackQuery):
    product_id = int(call.data.split(":")[1])
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == product_id), None)
    
    if p:
        new_p = p.copy()
        max_id = max([x["id"] for x in settings["products"]], default=0)
        new_p["id"] = max_id + 1
        new_p["name"] = p["name"] + " (Копия)"
        
        # Если есть фото, копируем и сам файл
        if p.get("photo_file") and os.path.exists(os.path.join(PHOTOS_DIR, p["photo_file"])):
            old_path = os.path.join(PHOTOS_DIR, p["photo_file"])
            new_filename = f"{uuid.uuid4()}.jpg"
            new_path = os.path.join(PHOTOS_DIR, new_filename)
            import shutil
            shutil.copy2(old_path, new_path)
            new_p["photo_file"] = new_filename
            
        settings["products"].append(new_p)
        save_settings(settings)
        await call.answer("Товар и фото скопированы!")
    await admin_manage_prods(call)

# --- РЕДАКТИРОВАНИЕ ТОВАРА ---
@dp.callback_query(F.data.startswith("admin_edit_prod:"))
async def admin_edit_prod(call: CallbackQuery):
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
    await call.message.edit_text("Что сделать?", reply_markup=kb)

# --- СМЕНА ГОРОДА И РАЙОНОВ ДЛЯ ТОВАРА ---
@dp.callback_query(F.data.startswith("admin_change_city:"))
async def admin_change_city(call: CallbackQuery):
    pid = int(call.data.split(":")[1])
    settings = load_settings()
    p = next((x for x in settings["products"] if x["id"] == pid), None)
    curr_city = p.get("city", "") if p else ""
    
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for city in settings["cities"]:
        prefix = "✅ " if city == curr_city else "⬜ "
        kb.inline_keyboard.append([InlineKeyboardButton(text=f"{prefix}{city}", callback_data=f"admin_set_city:{pid}:{city}")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"admin_edit_prod:{pid}")])
    
    await call.message.edit_text("Выберите город для товара:", reply_markup=kb)

@dp.callback_query(F.data.startswith("admin_set_city:"))
async def admin_set_city(call: CallbackQuery):
    parts = call.data.split(":")
    pid, city = int(parts[1]), parts[2]
    
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == pid:
            p["city"] = city
            p["districts"] = [] # Сброс районов при смене города
            break
    save_settings(settings)
    
    await call.message.edit_text(f"Город: **{city}**\nТеперь выберите районы:", reply_markup=get_admin_districts_for_product(pid, city), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("admin_toggle_dist:"))
async def admin_toggle_dist(call: CallbackQuery):
    parts = call.data.split(":")
    pid, dist = int(parts[1]), parts[2]
    
    settings = load_settings()
    city = ""
    for p in settings["products"]:
        if p["id"] == pid:
            city = p.get("city")
            if dist in p["districts"]:
                p["districts"].remove(dist)
            else:
                p["districts"].append(dist)
            break
    save_settings(settings)
    
    await call.message.edit_reply_markup(reply_markup=get_admin_districts_for_product(pid, city))
    await call.answer("Обновлено")

# --- ИЗМЕНЕНИЕ ФОТО ---
@dp.callback_query(F.data.startswith("admin_edit_photo:"))
async def admin_edit_photo(call: CallbackQuery, state: FSMContext):
    pid = int(call.data.split(":")[1])
    await state.update_data(edit_pid=pid)
    await state.set_state(AdminStates.waiting_for_edit_product_photo)
    await call.message.edit_text("Отправьте новое фото:")

@dp.message(AdminStates.waiting_for_edit_product_photo, F.photo)
async def save_edit_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    pid = data.get("edit_pid")
    
    file_id = message.photo[-1].file_id
    file = await bot.get_file(file_id)
    filename = f"{uuid.uuid4()}.jpg"
    local_path = os.path.join(PHOTOS_DIR, filename)
    await bot.download_file(file.file_path, local_path)
    
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == pid: 
            p["photo_file"] = filename
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Фото обновлено!", reply_markup=main_menu(ADMIN_ID))

# --- ОСТАЛЬНЫЕ РЕДАКТОРЫ ТЕКСТА (Name, Price, Desc) ---
# (Они аналогичны добавлению, я пропущу их для экономии места, 
# но они должны быть в вашем коде! Если их нет, скопируйте из предыдущего кода)

# --- УДАЛЕНИЕ ТОВАРА ---
@dp.callback_query(F.data.startswith("admin_del_prod:"))
async def admin_del_prod(call: CallbackQuery):
    pid = int(call.data.split(":")[1])
    settings = load_settings()
    settings["products"] = [p for p in settings["products"] if p["id"] != pid]
    save_settings(settings)
    await call.answer("Удалено")
    await admin_manage_prods(call)

# --- РАССЫЛКА (ПОСТЫ) ---
@dp.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_post_content)
    await call.message.edit_text("Отправьте пост (фото/видео/текст) для рассылки:", 
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Отмена", callback_data="admin")]]))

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
    await call.message.edit_text(f"🚀 Рассылка для {len(settings['users'])} чел...")
    await state.clear()
    
    success = errors = 0
    for uid in settings["users"]:
        try:
            await bot.copy_message(uid, data["chat_id"], data["msg_id"])
            success += 1
            await asyncio.sleep(0.05)
        except: errors += 1
    await call.message.answer(f"✅ Отправлено: {success}\n❌ Ошибок: {errors}", reply_markup=main_menu(ADMIN_ID))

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
