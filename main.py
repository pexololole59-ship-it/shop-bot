import asyncio
import os
import json
import uuid
import random
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, BotCommand
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
NOTIFIER_TOKEN = os.getenv("NOTIFIER_TOKEN")
bot = Bot(BOT_TOKEN)
notifier_bot = Bot(NOTIFIER_TOKEN) if NOTIFIER_TOKEN else None
dp = Dispatcher()

ADMIN_ID = int(os.getenv("ADMIN_ID", 0)) 

# --- ВАЖНО: ПУТЬ К ДИСКУ RENDER ---
SETTINGS_FILE = "/var/data/settings.json" 

# --- РАБОТА С НАСТРОЙКАМИ (JSON) ---
def load_settings():
    if not os.path.exists(os.path.dirname(SETTINGS_FILE)):
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        
    if not os.path.exists(SETTINGS_FILE):
        return {
            "welcome_text": "👋 Привет!",
            "districts": ["Карон", "Патонг", "Чалонг"],
            "products": [],
            "published_reviews": [],
            "total_users": 0,
            "users": [],
            "payment_details": {"card_number": "", "crypto_btc": "", "crypto_trc20": "", "crypto_bep20": ""}
        }
        
    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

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
    
    waiting_for_new_product_name = State()
    waiting_for_new_product_price = State()
    waiting_for_new_product_crypto_price = State()
    waiting_for_new_product_desc = State()
    waiting_for_new_product_pay_desc = State()
    waiting_for_new_product_crypto_desc = State()
    
    waiting_for_edit_product_name = State()
    waiting_for_edit_product_price = State()
    waiting_for_edit_product_crypto_price = State()
    waiting_for_edit_product_desc = State()
    waiting_for_edit_product_pay_desc = State()
    waiting_for_edit_product_crypto_desc = State()
    
    waiting_for_new_district = State()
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

def get_districts_menu():
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    row = []
    for i, d in enumerate(settings.get("districts", [])):
        row.append(InlineKeyboardButton(text=d, callback_data=f"user_district:{i}"))
        if len(row) == 2:
            kb.inline_keyboard.append(row)
            row = []
    if row: kb.inline_keyboard.append(row)
    
    if not settings.get("districts"):
        kb.inline_keyboard.append([InlineKeyboardButton(text="Нет доступных районов", callback_data="menu")])
        
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu")])
    return kb

def get_products_in_district_menu(district_name):
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for p in settings["products"]:
        if district_name in p.get("districts", []):
            kb.inline_keyboard.append([
                InlineKeyboardButton(text=f"{p.get('name', 'Без названия')} — {p.get('price', 0)} ₽", callback_data=f"item_info:{p['id']}:{district_name}")
            ])
    
    if not kb.inline_keyboard:
        kb.inline_keyboard.append([InlineKeyboardButton(text="В этом районе пока нет товаров", callback_data="menu")])
        
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="buy")])
    return kb

def get_payment_methods_menu(product_id, district):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплата картой", callback_data=f"confirm_pay:card:{product_id}:{district}")],
        [InlineKeyboardButton(text="🪙 Криптовалюта", callback_data=f"pay_crypto_menu:{product_id}:{district}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"back_to_products:{district}")]
    ])

def get_crypto_methods_menu(product_id, district):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="BTC (Bitcoin)", callback_data=f"confirm_pay:btc:{product_id}:{district}")],
        [InlineKeyboardButton(text="USDT (TRC20)", callback_data=f"confirm_pay:trc20:{product_id}:{district}")],
        [InlineKeyboardButton(text="USDT (BEP20)", callback_data=f"confirm_pay:bep20:{product_id}:{district}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"item_info:{product_id}:{district}")]
    ])

def get_admin_payment_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Номер карты", callback_data="admin_set_card")],
        [InlineKeyboardButton(text="🪙 BTC Кошелек", callback_data="admin_set_btc")],
        [InlineKeyboardButton(text="🪙 TRC20 Кошелек", callback_data="admin_set_trc20")],
        [InlineKeyboardButton(text="🪙 BEP20 Кошелек", callback_data="admin_set_bep20")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin")]
    ])

def get_admin_districts_menu():
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for i, d in enumerate(settings.get("districts", [])):
        kb.inline_keyboard.append([
            InlineKeyboardButton(text=f"❌ Удалить {d}", callback_data=f"admin_del_district:{i}")
        ])
    kb.inline_keyboard.append([InlineKeyboardButton(text="➕ Добавить район", callback_data="admin_add_district")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_prods")])
    return kb

def get_admin_edit_districts_menu(product_id):
    settings = load_settings()
    found_product = next((p for p in settings["products"] if p["id"] == product_id), None)
    if not found_product:
        return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Ошибка", callback_data="admin_manage_prods")]])
        
    product_districts = found_product.get("districts", [])
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    
    for i, d in enumerate(settings.get("districts", [])):
        prefix = "✅ " if d in product_districts else "⬜ "
        kb.inline_keyboard.append([
            InlineKeyboardButton(text=f"{prefix}{d}", callback_data=f"admin_toggle_district:{product_id}:{d}")
        ])
        
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Готово", callback_data=f"admin_edit_prod:{product_id}")])
    return kb

def get_admin_products_menu():
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for p in settings["products"]:
        district_count = len(p.get("districts", []))
        name = p.get('name', 'Без названия')
        kb.inline_keyboard.append([
            InlineKeyboardButton(text=f"✏️ {name} (в {district_count} районах)", callback_data=f"admin_edit_prod:{p['id']}")
        ])
    kb.inline_keyboard.append([InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add_prod")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="📝 Массовое заполнение", callback_data="admin_mass_edit")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="📍 Управление районами", callback_data="admin_manage_districts")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin")])
    return kb

def get_admin_mass_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📝 Описание товара", callback_data="mass_desc")],
        [InlineKeyboardButton(text="💳 Сообщение на экране оплаты", callback_data="mass_pay_desc")],
        [InlineKeyboardButton(text="🧾 Сообщение в реквизитах", callback_data="mass_crypto_desc")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_prods")]
    ])

def get_rating_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐️ 1", callback_data="set_rating:1"),
         InlineKeyboardButton(text="⭐️ 2", callback_data="set_rating:2"),
         InlineKeyboardButton(text="⭐️ 3", callback_data="set_rating:3"),
         InlineKeyboardButton(text="⭐️ 4", callback_data="set_rating:4"),
         InlineKeyboardButton(text="⭐️ 5", callback_data="set_rating:5")],
        [InlineKeyboardButton(text="⬅️ Отмена", callback_data="admin_reviews")]
    ])

def get_admin_reviews_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить отзыв", callback_data="admin_add_review")],
        [InlineKeyboardButton(text="🗑 Очистить все отзывы", callback_data="admin_clear_reviews")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin")]
    ])

def get_post_confirm_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Отправить всем", callback_data="admin_send_post_confirm")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="admin")]
    ])

# --- ОБРАБОТЧИКИ ПОЛЬЗОВАТЕЛЯ ---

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
                await notifier_bot.send_message(
                    ADMIN_ID, 
                    f"👤 **Новый пользователь!**\n\nID: `{user_id}`\nИмя: {message.from_user.first_name}\nВсего пользователей: {settings['total_users']}",
                    parse_mode="Markdown"
                )
            except Exception as e:
                print(f"Не удалось отправить уведомление: {e}")

    welcome_text = settings.get("welcome_text") or "👋 Привет!"
    await message.answer(welcome_text, reply_markup=main_menu(message.from_user.id))

@dp.callback_query(F.data == "menu")
async def back(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("Выберите раздел:", reply_markup=main_menu(call.from_user.id))

@dp.callback_query(F.data == "buy")
async def buy(call: CallbackQuery):
    await call.message.edit_text("Выберите район:", reply_markup=get_districts_menu())

@dp.callback_query(F.data.startswith("user_district:"))
async def user_district(call: CallbackQuery):
    idx = int(call.data.split(":")[1])
    settings = load_settings()
    districts = settings.get("districts", [])
    if idx < len(districts):
        district_name = districts[idx]
        await call.message.edit_text(f"📍 Район: **{district_name}**\nВыберите товар:", reply_markup=get_products_in_district_menu(district_name), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("back_to_products:"))
async def back_to_products(call: CallbackQuery):
    district_name = call.data.split(":")[1]
    await call.message.edit_text(f"📍 Район: **{district_name}**\nВыберите товар:", reply_markup=get_products_in_district_menu(district_name), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("item_info:"))
async def item_info(call: CallbackQuery):
    parts = call.data.split(":")
    product_id = parts[1]
    district = parts[2] if len(parts) > 2 else ""
    
    settings = load_settings()
    found_product = next((p for p in settings["products"] if p["id"] == int(product_id)), None)

    if not found_product:
        await call.answer("Товар не найден", show_alert=True)
        return

    desc = found_product.get("desc") or ""
    desc_text = f"\n\n📝 {desc}" if desc else ""
    p_name = found_product.get('name', 'Без названия')
    p_price = found_product.get('price', 0)

    text = f"📦 **{p_name}**\n💰 Цена: **{p_price} ₽**\n📍 Район: {district}{desc_text}\n\nВыберите способ оплаты:"
    await call.message.edit_text(text, reply_markup=get_payment_methods_menu(product_id, district), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("pay_crypto_menu:"))
async def pay_crypto_menu(call: CallbackQuery):
    parts = call.data.split(":")
    product_id = parts[1]
    district = parts[2]
    await call.message.edit_text("Выберите криптовалюту для оплаты:", reply_markup=get_crypto_methods_menu(product_id, district))

@dp.callback_query(F.data.startswith("confirm_pay:"))
async def confirm_payment(call: CallbackQuery):
    parts = call.data.split(":")
    method = parts[1]
    product_id = parts[2]
    district = parts[3]
    
    settings = load_settings()
    found_product = next((p for p in settings["products"] if p["id"] == int(product_id)), None)
    
    if not found_product: return

    custom_msg = found_product.get("pay_desc") or ""
    custom_text = f"\n\n{custom_msg}\n" if custom_msg else ""
    p_name = found_product.get('name', 'Без названия')
    p_price = found_product.get('price', 0)

    text = (
        f"⚠️ **Подтверждение покупки**\n\n"
        f"Вы приобретаете: **{p_name}**\n"
        f"Район: **{district}**\n"
        f"Сумма: **{p_price} ₽**{custom_text}\n"
        f"Продолжить?"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Да, продолжить", callback_data=f"process_pay:{method}:{product_id}:{district}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=f"item_info:{product_id}:{district}")]
    ])
    await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("process_pay:"))
async def process_payment(call: CallbackQuery):
    parts = call.data.split(":")
    method = parts[1]
    product_id = parts[2]
    district = parts[3]
    
    await call.message.edit_text("⏳ **Ожидайте получения реквизитов...**\n\nПроцедура поиска может занять до 1 минуты.")
    
    delay = random.randint(30, 60)
    await asyncio.sleep(delay)
    
    settings = load_settings()
    found_product = next((p for p in settings["products"] if p["id"] == int(product_id)), None)
    if not found_product: return

    order_id = str(uuid.uuid4())
    
    custom_crypto_msg = found_product.get("crypto_desc") or ""
    custom_text = f"\n\n{custom_crypto_msg}\n" if custom_crypto_msg else ""
    p_name = found_product.get('name', 'Без названия')
    p_price = found_product.get('price', 0)
    c_price = found_product.get('crypto_price', 'Не указана')

    details = ""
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
        f"📍 **Локация:** {district}\n"
        f"💰 **К оплате:** {amount_str}\n"
        f"{custom_text}\n"
        f"💳 **Реквизиты:**\n`{details}`\n\n"
        f"⚠️ **Пополните строго ТОЧНУЮ СУММУ (ОДНИМ ПЕРЕВОДОМ!!)**\n\n"
        f"После оплаты нажмите кнопку ниже."
    )
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"check_paid:{order_id}")],
        [InlineKeyboardButton(text="🆘 Поддержка", callback_data="support")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
    ])
    
    await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("check_paid:"))
async def check_paid(call: CallbackQuery):
    order_id = call.data.split(":")[1]
    await call.message.edit_text(
        f"⏳ **Заявка по заказу `{order_id[:8]}` отправлена!**\n\nАдминистратор проверит поступление средств и свяжется с вами.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🆘 Поддержка", callback_data="support")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
        ]),
        parse_mode="Markdown"
    )

@dp.callback_query(F.data == "profile")
async def profile(call: CallbackQuery):
    user_id = call.from_user.id
    text = f"👤 **Ваш профиль**\n\nID: `{user_id}`\n💰 Баланс: **0 ₽**\n📦 Количество покупок: **0**\n"
    await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]]), parse_mode="Markdown")

# --- ОТЗЫВЫ ---
@dp.callback_query(F.data.startswith("reviews:"))
async def reviews_handler(call: CallbackQuery):
    settings = load_settings()
    published_reviews = settings.get("published_reviews", [])
    
    if not published_reviews:
        await call.message.edit_text("Пока нет отзывов. Загляните позже!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]]))
        return
        
    page = int(call.data.split(":")[1])
    start_idx = page * 4
    end_idx = start_idx + 4
    current_reviews = published_reviews[start_idx:end_idx]
    
    text = f"⭐️ **Отзывы наших клиентов**\n*(Страница {page + 1})*\n\n"
    for review in current_reviews:
        stars = "⭐️" * review.get("rating", 5)
        r_text = review.get("text", "")
        text += f"👤 **Пользователь**\n{stars}\n{r_text}\n\n"
        
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    nav_buttons = []
    if page > 0: nav_buttons.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"reviews:{page - 1}"))
    if end_idx < len(published_reviews): nav_buttons.append(InlineKeyboardButton(text="Вперед ➡️", callback_data=f"reviews:{page + 1}"))
    if nav_buttons: kb.inline_keyboard.append(nav_buttons)
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")])
    
    await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")

# --- ПОДДЕРЖКА ---
@dp.callback_query(F.data == "support")
async def start_support(call: CallbackQuery, state: FSMContext):
    await state.set_state(UserStates.waiting_for_support_msg)
    await call.message.edit_text("🆘 Напишите ваш вопрос или сообщение для поддержки. Администратор ответит вам в ближайшее время.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]]))

@dp.message(UserStates.waiting_for_support_msg)
async def process_support_msg(message: Message, state: FSMContext):
    if not message.text: return
    await state.clear()
    user_id = message.from_user.id
    
    if ADMIN_ID:
        admin_text = f"📩 **Сообщение от пользователя** `{user_id}`:\n\n{message.text}"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✍️ Ответить", callback_data=f"reply_to:{user_id}")]
        ])
        try: await bot.send_message(ADMIN_ID, admin_text, reply_markup=kb, parse_mode="Markdown")
        except Exception as e: print(f"Ошибка отправки админу: {e}")
        
    await message.answer("✅ Ваше сообщение отправлено в поддержку. Ожидайте ответа.", reply_markup=main_menu(user_id))

@dp.callback_query(F.data.startswith("reply_to:"))
async def admin_reply_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    user_id = int(call.data.split(":")[1])
    await state.update_data(reply_user_id=user_id)
    await state.set_state(AdminStates.waiting_for_admin_reply)
    await call.message.edit_text(f"Введите ответ для пользователя `{user_id}`:")

@dp.message(AdminStates.waiting_for_admin_reply)
async def admin_reply_send(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    user_id = data.get('reply_user_id')
    await state.clear()
    
    if user_id:
        try:
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✍️ Ответить", callback_data=f"user_reply:{ADMIN_ID}")]
            ])
            await bot.send_message(user_id, f"📩 **Ответ поддержки:**\n\n{message.text}", reply_markup=kb, parse_mode="Markdown")
            await message.answer("✅ Ответ отправлен пользователю.", reply_markup=main_menu(ADMIN_ID))
        except Exception as e:
            await message.answer(f"❌ Ошибка: пользователь заблокировал бота или произошел сбой.\n{e}")

@dp.callback_query(F.data.startswith("user_reply:"))
async def user_reply_start(call: CallbackQuery, state: FSMContext):
    admin_id = int(call.data.split(":")[1])
    await state.update_data(reply_admin_id=admin_id)
    await state.set_state(UserStates.waiting_for_user_reply)
    await call.message.edit_text("✍️ Напишите ваш ответ для поддержки:")

@dp.message(UserStates.waiting_for_user_reply)
async def user_reply_send(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    admin_id = data.get('reply_admin_id')
    await state.clear()
    
    if admin_id:
        try:
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✍️ Ответить", callback_data=f"reply_to:{message.from_user.id}")]
            ])
            await bot.send_message(admin_id, f"📩 **Ответ от пользователя `{message.from_user.id}`:**\n\n{message.text}", reply_markup=kb, parse_mode="Markdown")
            await message.answer("✅ Ответ отправлен в поддержку.", reply_markup=main_menu(message.from_user.id))
        except Exception as e:
            await message.answer("❌ Не удалось отправить сообщение.")

# ==================== АДМИН ПАНЕЛЬ ====================

@dp.callback_query(F.data == "admin")
async def admin_panel(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        await call.answer("У вас нет доступа.", show_alert=True)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Сделать рассылку", callback_data="admin_broadcast")],
        [InlineKeyboardButton(text="📦 Управление товарами", callback_data="admin_manage_prods")],
        [InlineKeyboardButton(text="⭐️ Управление отзывами", callback_data="admin_reviews")],
        [InlineKeyboardButton(text="💳 Реквизиты оплаты", callback_data="admin_payments")],
        [InlineKeyboardButton(text="👋 Приветствие", callback_data="admin_welcome")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
    ])
    await call.message.edit_text("⚙️ **Админ-панель**\nВыберите действие:", reply_markup=kb, parse_mode="Markdown")

# --- РАССЫЛКА (ПОСТЫ) ---
@dp.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_post_content)
    await call.message.edit_text(
        "📢 **Создание поста**\n\nОтправьте мне сообщение (текст, фото или видео), которое нужно разослать всем пользователям.\n\n"
        "⚠️ *Если хотите добавить подпись к фото, просто отправьте фото с текстом.*",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="admin")]])
    )

@dp.message(AdminStates.waiting_for_post_content)
async def admin_broadcast_preview(message: Message, state: FSMContext):
    await state.update_data(
        msg_id=message.message_id,
        chat_id=message.chat.id,
        msg_type=message.content_type
    )
    await state.set_state(AdminStates.waiting_for_post_confirm)
    
    await message.answer(
        "👀 **Проверьте пост выше.** Всё верно?",
        reply_markup=get_post_confirm_menu()
    )

@dp.callback_query(F.data == "admin_send_post_confirm", AdminStates.waiting_for_post_confirm)
async def admin_broadcast_send(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    msg_id = data.get("msg_id")
    from_chat_id = data.get("chat_id")
    
    settings = load_settings()
    users = settings.get("users", [])
    
    await call.message.edit_text(f"🚀 Рассылка запущена для {len(users)} пользователей...")
    await state.clear()
    
    success = 0
    errors = 0
    
    for user_id in users:
        try:
            await bot.copy_message(
                chat_id=user_id,
                from_chat_id=from_chat_id,
                message_id=msg_id
            )
            success += 1
            await asyncio.sleep(0.05)
        except Exception:
            errors += 1
            
    await call.message.answer(
        f"✅ **Рассылка завершена!**\n\nУспешно: {success}\nОшибок (заблокировали): {errors}",
        reply_markup=main_menu(ADMIN_ID)
    )

# --- УПРАВЛЕНИЕ РАЙОНАМИ ---
@dp.callback_query(F.data == "admin_manage_districts")
async def admin_manage_districts(call: CallbackQuery):
    await call.message.edit_text("📍 **Управление районами:**\nНажмите ❌ чтобы удалить район.", reply_markup=get_admin_districts_menu())

@dp.callback_query(F.data.startswith("admin_del_district:"))
async def admin_del_district(call: CallbackQuery):
    idx = int(call.data.split(":")[1])
    settings = load_settings()
    if idx < len(settings["districts"]):
        district_name = settings["districts"].pop(idx)
        for p in settings["products"]:
            if "districts" in p and district_name in p["districts"]:
                p["districts"].remove(district_name)
        save_settings(settings)
        await call.answer(f"Район {district_name} удален")
    await admin_manage_districts(call)

@dp.callback_query(F.data == "admin_add_district")
async def admin_add_district(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_new_district)
    await call.message.edit_text("Введите название нового района:")

@dp.message(AdminStates.waiting_for_new_district)
async def save_district(message: Message, state: FSMContext):
    if not message.text: return
    settings = load_settings()
    if "districts" not in settings: settings["districts"] = []
    settings["districts"].append(message.text)
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Район добавлен!", reply_markup=main_menu(ADMIN_ID))

# --- МАССОВОЕ ЗАПОЛНЕНИЕ ---
@dp.callback_query(F.data == "admin_mass_edit")
async def admin_mass_edit(call: CallbackQuery):
    await call.message.edit_text("📝 **Массовое заполнение**\nВыберите, что хотите установить для нескольких товаров сразу:", reply_markup=get_admin_mass_menu())

@dp.callback_query(F.data.startswith("mass_"))
async def mass_edit_start(call: CallbackQuery, state: FSMContext):
    field = call.data.replace("mass_", "")
    await state.update_data(mass_field=field)
    await state.set_state(AdminStates.waiting_for_mass_assign_text)
    await call.message.edit_text("Введите текст, который будет применен ко ВСЕМ товарам:")

@dp.message(AdminStates.waiting_for_mass_assign_text)
async def mass_edit_apply(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    field = data.get("mass_field")
    text = message.text
    
    settings = load_settings()
    for p in settings["products"]:
        p[field] = text
    save_settings(settings)
    
    await state.clear()
    await message.answer("✅ Текст применен ко всем товарам!", reply_markup=main_menu(ADMIN_ID))

# --- УПРАВЛЕНИЕ ТОВАРАМИ ---
@dp.callback_query(F.data == "admin_manage_prods")
async def admin_manage_prods(call: CallbackQuery):
    await call.message.edit_text("📦 **Управление товарами:**\nНажмите на товар, чтобы изменить его.", reply_markup=get_admin_products_menu())

@dp.callback_query(F.data.startswith("admin_edit_prod:"))
async def admin_edit_prod(call: CallbackQuery):
    product_id = int(call.data.split(":")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📍 Привязать к районам", callback_data=f"admin_edit_districts:{product_id}")],
        [InlineKeyboardButton(text="✏️ Название", callback_data=f"admin_edit_name:{product_id}")],
        [InlineKeyboardButton(text="💰 Цена (₽)", callback_data=f"admin_edit_price:{product_id}")],
        [InlineKeyboardButton(text="🪙 Цена (Крипта)", callback_data=f"admin_edit_crypto:{product_id}")],
        [InlineKeyboardButton(text="📝 Описание", callback_data=f"admin_edit_desc:{product_id}")],
        [InlineKeyboardButton(text="💳 Сообщение при оплате", callback_data=f"admin_edit_pay_desc:{product_id}")],
        [InlineKeyboardButton(text="🧾 Сообщение в реквизитах", callback_data=f"admin_edit_crypto_desc:{product_id}")],
        [InlineKeyboardButton(text="🗑 Удалить товар", callback_data=f"admin_del_prod:{product_id}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_prods")]
    ])
    await call.message.edit_text("Что сделать с товаром?", reply_markup=kb)

# --- ЛОГИКА ПРИВЯЗКИ К РАЙОНАМ ---
@dp.callback_query(F.data.startswith("admin_edit_districts:"))
async def admin_edit_districts(call: CallbackQuery):
    product_id = int(call.data.split(":")[1])
    await call.message.edit_text(
        "📍 **Выберите районы для товара:**\nНажимайте на кнопки, чтобы включить или выключить район. Галочка ✅ означает, что товар продается в этом районе.", 
        reply_markup=get_admin_edit_districts_menu(product_id)
    )

@dp.callback_query(F.data.startswith("admin_toggle_district:"))
async def admin_toggle_district(call: CallbackQuery):
    parts = call.data.split(":")
    product_id = int(parts[1])
    district_name = parts[2]
    
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == product_id:
            if "districts" not in p:
                p["districts"] = []
                
            if district_name in p["districts"]:
                p["districts"].remove(district_name)
            else:
                p["districts"].append(district_name)
            break
            
    save_settings(settings)
    await call.message.edit_reply_markup(reply_markup=get_admin_edit_districts_menu(product_id))
    await call.answer("Районы обновлены")

# --- ИСПРАВЛЕННЫЕ ОБРАБОТЧИКИ РЕДАКТИРОВАНИЯ ПОЛЕЙ ---
@dp.callback_query(F.data.startswith("admin_edit_name:"))
async def admin_edit_name(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_name)
    await call.message.edit_text("Введите новое название:")

@dp.message(AdminStates.waiting_for_edit_product_name)
async def save_edit_name(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["name"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Обновлено!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_edit_price:"))
async def admin_edit_price(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_price)
    await call.message.edit_text("Введите новую цену (₽):")

@dp.message(AdminStates.waiting_for_edit_product_price)
async def save_edit_price(message: Message, state: FSMContext):
    if not message.text or not message.text.isdigit():
        await message.answer("Только цифры!")
        return
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["price"] = int(message.text)
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Цена обновлена!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_edit_crypto:"))
async def admin_edit_crypto(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_crypto_price)
    await call.message.edit_text("Введите цену в крипте (например: 0.0005 BTC):")

@dp.message(AdminStates.waiting_for_edit_product_crypto_price)
async def save_edit_crypto_price(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["crypto_price"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Цена в крипте обновлена!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_edit_desc:"))
async def admin_edit_desc(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_desc)
    await call.message.edit_text("Введите описание товара:")

@dp.message(AdminStates.waiting_for_edit_product_desc)
async def save_edit_desc(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["desc"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Описание обновлено!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_edit_pay_desc:"))
async def admin_edit_pay_desc(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_pay_desc)
    await call.message.edit_text("Введите сообщение для экрана оплаты:")

@dp.message(AdminStates.waiting_for_edit_product_pay_desc)
async def save_edit_pay_desc(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["pay_desc"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Сообщение обновлено!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_edit_crypto_desc:"))
async def admin_edit_crypto_desc(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_crypto_desc)
    await call.message.edit_text("Введите сообщение, которое появится в реквизитах:")

@dp.message(AdminStates.waiting_for_edit_product_crypto_desc)
async def save_edit_crypto_desc(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["crypto_desc"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Сообщение в реквизитах обновлено!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_del_prod:"))
async def admin_del_prod(call: CallbackQuery):
    product_id = int(call.data.split(":")[1])
    settings = load_settings()
    settings["products"] = [p for p in settings["products"] if p["id"] != product_id]
    save_settings(settings)
    await call.answer("Товар удален")
    await admin_manage_prods(call)

@dp.callback_query(F.data == "admin_add_prod")
async def admin_add_prod(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_new_product_name)
    await call.message.edit_text("Введите название нового товара:")

@dp.message(AdminStates.waiting_for_new_product_name)
async def save_new_prod_name(message: Message, state: FSMContext):
    if not message.text: return
    await state.update_data(new_prod_name=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_price)
    await message.answer("Введите цену (₽):")

@dp.message(AdminStates.waiting_for_new_product_price)
async def save_new_prod_price(message: Message, state: FSMContext):
    if not message.text or not message.text.isdigit():
        await message.answer("Только цифры!")
        return
    await state.update_data(new_prod_price=int(message.text))
    await state.set_state(AdminStates.waiting_for_new_product_crypto_price)
    await message.answer("Введите цену в крипте:")

@dp.message(AdminStates.waiting_for_new_product_crypto_price)
async def save_new_prod_crypto_price(message: Message, state: FSMContext):
    if not message.text: return
    await state.update_data(new_prod_crypto_price=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_desc)
    await message.answer("Введите описание товара:")

@dp.message(AdminStates.waiting_for_new_product_desc)
async def save_new_prod_desc(message: Message, state: FSMContext):
    if not message.text: return
    await state.update_data(new_prod_desc=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_pay_desc)
    await message.answer("Введите сообщение для экрана оплаты:")

@dp.message(AdminStates.waiting_for_new_product_pay_desc)
async def save_new_prod_pay_desc(message: Message, state: FSMContext):
    if not message.text: return
    await state.update_data(new_prod_pay_desc=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_crypto_desc)
    await message.answer("Введите сообщение, которое появится в реквизитах:")

@dp.message(AdminStates.waiting_for_new_product_crypto_desc)
async def save_new_prod_crypto_desc(message: Message, state: FSMContext):
    if not message.text: return
    data = await state.get_data()
    settings = load_settings()
    max_id = max([p["id"] for p in settings["products"]], default=0)
    
    settings["products"].append({
        "id": max_id + 1, 
        "name": data.get("new_prod_name", "Без названия"), 
        "price": data.get("new_prod_price", 0),
        "crypto_price": data.get("new_prod_crypto_price", ""),
        "desc": data.get("new_prod_desc", ""),
        "pay_desc": data.get("new_prod_pay_desc", ""),
        "crypto_desc": message.text,
        "districts": []
    })
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Товар добавлен! Не забудьте привязать его к районам в меню редактирования.", reply_markup=main_menu(ADMIN_ID))

# --- ОСТАЛЬНЫЕ ФУНКЦИИ АДМИНА (ОТЗЫВЫ, РЕКВИЗИТЫ) ---
@dp.callback_query(F.data == "admin_reviews")
async def admin_reviews(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    await call.message.edit_text("⭐️ **Управление отзывами**\nВыберите действие:", reply_markup=get_admin_reviews_menu())

@dp.callback_query(F.data == "admin_add_review")
async def admin_add_review_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    await state.set_state(AdminStates.waiting_for_review_text)
    await call.message.edit_text("Введите текст отзыва:")

@dp.message(AdminStates.waiting_for_review_text)
async def admin_add_review_text(message: Message, state: FSMContext):
    if not message.text: return
    await state.update_data(review_text=message.text)
    await state.set_state(AdminStates.waiting_for_review_rating)
    await message.answer("Выберите оценку (от 1 до 5 звезд):", reply_markup=get_rating_menu())

@dp.callback_query(F.data.startswith("set_rating:"), AdminStates.waiting_for_review_rating)
async def admin_add_review_rating(call: CallbackQuery, state: FSMContext):
    rating = int(call.data.split(":")[1])
    data = await state.get_data()
    text = data.get("review_text")
    
    settings = load_settings()
    if "published_reviews" not in settings: settings["published_reviews"] = []
    settings["published_reviews"].append({"text": text, "rating": rating})
    save_settings(settings)
    await state.clear()
    await call.message.edit_text("✅ Отзыв добавлен!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_clear_reviews")
async def admin_clear_reviews(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    settings = load_settings()
    settings["published_reviews"] = []
    save_settings(settings)
    await call.message.edit_text("✅ Все отзывы очищены!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_payments")
async def admin_payments(call: CallbackQuery):
    await call.message.edit_text("💳 **Выберите реквизиты для изменения:**", reply_markup=get_admin_payment_menu())

@dp.callback_query(F.data.startswith("admin_set_"))
async def admin_set_payment(call: CallbackQuery, state: FSMContext):
    field = call.data.replace("admin_set_", "")
    await state.update_data(payment_field=field)
    
    if field == "card": await state.set_state(AdminStates.waiting_for_card)
    elif field == "btc": await state.set_state(AdminStates.waiting_for_btc)
    elif field == "trc20": await state.set_state(AdminStates.waiting_for_trc20)
    elif field == "bep20": await state.set_state(AdminStates.waiting_for_bep20)
    
    await call.message.edit_text(f"Отправьте новые реквизиты для {field}:")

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
    await state.set_state(AdminStates.waiting_for_welcome)
    await call.message.edit_text("Отправьте новый приветственный текст:")

@dp.message(AdminStates.waiting_for_welcome)
async def save_welcome(message: Message, state: FSMContext):
    if not message.text: return
    settings = load_settings()
    settings["welcome_text"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Приветствие обновлено!", reply_markup=main_menu(ADMIN_ID))

# === БЛОК ЗАПУСКА ДЛЯ RENDER (WEBHOOK) ===

async def set_commands(bot: Bot):
    commands = [
        BotCommand(command="start", description="Главное меню"),
    ]
    await bot.set_my_commands(commands)

async def on_startup(bot: Bot):
    await set_commands(bot)
    webhook_url = os.getenv("WEBHOOK_URL")
    if webhook_url:
        await bot.set_webhook(f"{webhook_url}/webhook")
        print(f"Webhook set to {webhook_url}/webhook")
    else:
        print("WEBHOOK_URL не задан!")

def main():
    app = web.Application()
    dp.startup.register(on_startup)
    
    webhook_requests_handler = SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
    )
    webhook_requests_handler.register(app, path="/webhook")
    setup_application(app, dp, bot=bot)

    port = int(os.getenv("PORT", 8080))
    web.run_app(app, host="0.0.0.0", port=port)

if __name__ == "__main__":
    main()
