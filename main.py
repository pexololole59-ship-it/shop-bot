import asyncio
import os
import json
import uuid
import random
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()
bot = Bot(os.getenv("BOT_TOKEN"))
dp = Dispatcher()

ADMIN_ID = int(os.getenv("ADMIN_ID", 0)) 
SETTINGS_FILE = "settings.json"

# --- РАБОТА С НАСТРОЙКАМИ (JSON) ---
def load_settings():
    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_settings(settings):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=4)

# --- СОСТОЯНИЯ ---
class AdminStates(StatesGroup):
    waiting_for_welcome = State()
    waiting_for_location = State()
    waiting_for_card = State()
    waiting_for_btc = State()
    waiting_for_trc20 = State()
    waiting_for_bep20 = State()
    
    waiting_for_new_product_name = State()
    waiting_for_new_product_price = State()
    waiting_for_new_product_crypto_price = State()
    
    waiting_for_edit_product_name = State()
    waiting_for_edit_product_price = State()
    waiting_for_edit_product_crypto_price = State()
    
    waiting_for_admin_reply = State()
    
    waiting_for_review_text = State()
    waiting_for_review_rating = State()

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

def get_products_menu():
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for p in settings["products"]:
        kb.inline_keyboard.append([
            InlineKeyboardButton(text=f"{p['name']} — {p['price']} ₽", callback_data=f"item_info:{p['id']}")
        ])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu")])
    return kb

def get_payment_methods_menu(product_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплата картой", callback_data=f"confirm_pay:card:{product_id}")],
        [InlineKeyboardButton(text="🪙 Криптовалюта", callback_data=f"pay_crypto_menu:{product_id}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="buy")]
    ])

def get_crypto_methods_menu(product_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="BTC (Bitcoin)", callback_data=f"confirm_pay:btc:{product_id}")],
        [InlineKeyboardButton(text="USDT (TRC20)", callback_data=f"confirm_pay:trc20:{product_id}")],
        [InlineKeyboardButton(text="USDT (BEP20)", callback_data=f"confirm_pay:bep20:{product_id}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"item_info:{product_id}")]
    ])

def get_admin_payment_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Номер карты", callback_data="admin_set_card")],
        [InlineKeyboardButton(text="🪙 BTC Кошелек", callback_data="admin_set_btc")],
        [InlineKeyboardButton(text="🪙 TRC20 Кошелек", callback_data="admin_set_trc20")],
        [InlineKeyboardButton(text="🪙 BEP20 Кошелек", callback_data="admin_set_bep20")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin")]
    ])

def get_admin_products_menu():
    settings = load_settings()
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    for p in settings["products"]:
        crypto_p = p.get("crypto_price", "не указана")
        kb.inline_keyboard.append([
            InlineKeyboardButton(text=f"✏️ {p['name']} ({p['price']} ₽ / {crypto_p} Крипта)", callback_data=f"admin_edit_prod:{p['id']}")
        ])
    kb.inline_keyboard.append([InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add_prod")])
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin")])
    return kb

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

# --- ОБРАБОТЧИКИ ПОЛЬЗОВАТЕЛЯ ---

@dp.message(CommandStart())
async def start(message: Message):
    settings = load_settings()
    await message.answer(settings["welcome_text"], reply_markup=main_menu(message.from_user.id))

@dp.callback_query(F.data == "menu")
async def back(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("Выберите раздел:", reply_markup=main_menu(call.from_user.id))

@dp.callback_query(F.data == "buy")
async def buy(call: CallbackQuery):
    settings = load_settings()
    await call.message.edit_text(f"📍 Локация: {settings['location']}\n\nВыберите товар:", reply_markup=get_products_menu())

@dp.callback_query(F.data.startswith("item_info:"))
async def item_info(call: CallbackQuery):
    product_id = int(call.data.split(":")[1])
    settings = load_settings()
    found_product = next((p for p in settings["products"] if p["id"] == product_id), None)

    if not found_product:
        await call.answer("Товар не найден", show_alert=True)
        return

    text = f"📦 **{found_product['name']}**\n\n💰 Цена: **{found_product['price']} ₽**\n\nВыберите способ оплаты:"
    await call.message.edit_text(text, reply_markup=get_payment_methods_menu(product_id), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("pay_crypto_menu:"))
async def pay_crypto_menu(call: CallbackQuery):
    product_id = call.data.split(":")[1]
    await call.message.edit_text("Выберите криптовалюту для оплаты:", reply_markup=get_crypto_methods_menu(product_id))

@dp.callback_query(F.data.startswith("confirm_pay:"))
async def confirm_payment(call: CallbackQuery):
    parts = call.data.split(":")
    method = parts[1]
    product_id = int(parts[2])
    
    settings = load_settings()
    found_product = next((p for p in settings["products"] if p["id"] == product_id), None)
    
    text = (
        f"⚠️ **Подтверждение покупки**\n\n"
        f"Вы действительно хотите приобрести **{found_product['name']}** за **{found_product['price']} ₽**?"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Да, продолжить", callback_data=f"process_pay:{method}:{product_id}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data=f"item_info:{product_id}")]
    ])
    await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")

@dp.callback_query(F.data.startswith("process_pay:"))
async def process_payment(call: CallbackQuery):
    parts = call.data.split(":")
    method = parts[1]
    product_id = int(parts[2])
    
    await call.message.edit_text("⏳ **Ожидайте получения реквизитов...**\n\nПроцедура поиска может занять до 1 минуты. Пожалуйста, не закрывайте чат.")
    
    delay = random.randint(30, 60)
    await asyncio.sleep(delay)
    
    settings = load_settings()
    found_product = next((p for p in settings["products"] if p["id"] == product_id), None)
    order_id = str(uuid.uuid4())
    
    details = ""
    if method == "card": 
        details = settings["payment_details"]["card_number"]
        adjustment = random.randint(1, 20)
        final_price = found_product['price'] + adjustment if random.choice([True, False]) else found_product['price'] - adjustment
        amount_str = f"{final_price} ₽"
    elif method == "btc": 
        details = settings["payment_details"]["crypto_btc"]
        amount_str = f"{found_product.get('crypto_price', 'Не указана')} (в крипте)"
    elif method == "trc20": 
        details = settings["payment_details"]["crypto_trc20"]
        amount_str = f"{found_product.get('crypto_price', 'Не указана')} (в крипте)"
    elif method == "bep20": 
        details = settings["payment_details"]["crypto_bep20"]
        amount_str = f"{found_product.get('crypto_price', 'Не указана')} (в крипте)"

    text = (
        f"🧾 **Заказ:** `{order_id}`\n\n"
        f"📦 **Товар:** {found_product['name']}\n"
        f"📍 **Локация:** {settings['location']}\n"
        f"💰 **К оплате:** {amount_str}\n\n"
        f"💳 **Реквизиты для оплаты:**\n`{details}`\n\n"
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

# --- ОТЗЫВЫ (ПРОСМОТР) ---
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
        text += f"👤 **Пользователь**\n{stars}\n{review['text']}\n\n"
        
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    nav_buttons = []
    if page > 0: nav_buttons.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"reviews:{page - 1}"))
    if end_idx < len(published_reviews): nav_buttons.append(InlineKeyboardButton(text="Вперед ➡️", callback_data=f"reviews:{page + 1}"))
    if nav_buttons: kb.inline_keyboard.append(nav_buttons)
    kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")])
    
    await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")

# --- ПОДДЕРЖКА (ЧАТ) ---
@dp.callback_query(F.data == "support")
async def start_support(call: CallbackQuery, state: FSMContext):
    await state.set_state(UserStates.waiting_for_support_msg)
    await call.message.edit_text("🆘 Напишите ваш вопрос или сообщение для поддержки. Администратор ответит вам в ближайшее время.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]]))

@dp.message(UserStates.waiting_for_support_msg)
async def process_support_msg(message: Message, state: FSMContext):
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
        [InlineKeyboardButton(text="📦 Управление товарами", callback_data="admin_manage_prods")],
        [InlineKeyboardButton(text="⭐️ Управление отзывами", callback_data="admin_reviews")],
        [InlineKeyboardButton(text="💳 Реквизиты оплаты", callback_data="admin_payments")],
        [InlineKeyboardButton(text="📍 Изменить локацию", callback_data="admin_location")],
        [InlineKeyboardButton(text="👋 Приветствие", callback_data="admin_welcome")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
    ])
    await call.message.edit_text("⚙️ **Админ-панель**\nВыберите действие:", reply_markup=kb, parse_mode="Markdown")

# --- УПРАВЛЕНИЕ ОТЗЫВАМИ ---
@dp.callback_query(F.data == "admin_reviews")
async def admin_reviews(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    await call.message.edit_text("⭐️ **Управление отзывами**\nВыберите действие:", reply_markup=get_admin_reviews_menu())

@dp.callback_query(F.data == "admin_add_review")
async def admin_add_review_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID: return
    await state.set_state(AdminStates.waiting_for_review_text)
    await call.message.edit_text("Введите текст отзыва, который нужно добавить:")

@dp.message(AdminStates.waiting_for_review_text)
async def admin_add_review_text(message: Message, state: FSMContext):
    await state.update_data(review_text=message.text)
    await state.set_state(AdminStates.waiting_for_review_rating)
    await message.answer("Теперь выберите оценку (от 1 до 5 звезд):", reply_markup=get_rating_menu())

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
    await call.message.edit_text("✅ Отзыв успешно добавлен!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_clear_reviews")
async def admin_clear_reviews(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID: return
    settings = load_settings()
    settings["published_reviews"] = []
    save_settings(settings)
    await call.message.edit_text("✅ Все отзывы очищены!", reply_markup=main_menu(ADMIN_ID))

# --- ОСТАЛЬНЫЕ ФУНКЦИИ АДМИНА ---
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
    data = await state.get_data()
    field = data.get('payment_field')
    if not field: return 
    settings = load_settings()
    field_map = {"card": "card_number", "btc": "crypto_btc", "trc20": "crypto_trc20", "bep20": "crypto_bep20"}
    settings["payment_details"][field_map[field]] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Реквизиты обновлены!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_manage_prods")
async def admin_manage_prods(call: CallbackQuery):
    await call.message.edit_text("📦 **Управление товарами:**\nНажмите на товар, чтобы изменить его.", reply_markup=get_admin_products_menu())

@dp.callback_query(F.data.startswith("admin_edit_prod:"))
async def admin_edit_prod(call: CallbackQuery):
    product_id = int(call.data.split(":")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Изменить название", callback_data=f"admin_edit_name:{product_id}")],
        [InlineKeyboardButton(text="💰 Изменить цену (₽)", callback_data=f"admin_edit_price:{product_id}")],
        [InlineKeyboardButton(text="🪙 Изменить цену (Крипта)", callback_data=f"admin_edit_crypto:{product_id}")],
        [InlineKeyboardButton(text="🗑 Удалить товар", callback_data=f"admin_del_prod:{product_id}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_prods")]
    ])
    await call.message.edit_text("Что сделать с товаром?", reply_markup=kb)

@dp.callback_query(F.data.startswith("admin_edit_name:"))
async def admin_edit_name(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_name)
    await call.message.edit_text("Введите новое название товара:")

@dp.message(AdminStates.waiting_for_edit_product_name)
async def save_edit_name(message: Message, state: FSMContext):
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["name"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Название обновлено!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_edit_price:"))
async def admin_edit_price(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_price)
    await call.message.edit_text("Введите новую цену в рублях (только цифры):")

@dp.message(AdminStates.waiting_for_edit_product_price)
async def save_edit_price(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введите только цифры.")
        return
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["price"] = int(message.text)
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Цена в рублях обновлена!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data.startswith("admin_edit_crypto:"))
async def admin_edit_crypto(call: CallbackQuery, state: FSMContext):
    product_id = int(call.data.split(":")[1])
    await state.update_data(edit_product_id=product_id)
    await state.set_state(AdminStates.waiting_for_edit_product_crypto_price)
    await call.message.edit_text("Введите новую цену в криптовалюте (например: 0.0005 BTC или 15 USDT):")

@dp.message(AdminStates.waiting_for_edit_product_crypto_price)
async def save_edit_crypto_price(message: Message, state: FSMContext):
    data = await state.get_data()
    settings = load_settings()
    for p in settings["products"]:
        if p["id"] == data['edit_product_id']: p["crypto_price"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Цена в крипте обновлена!", reply_markup=main_menu(ADMIN_ID))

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
    await state.update_data(new_prod_name=message.text)
    await state.set_state(AdminStates.waiting_for_new_product_price)
    await message.answer("Теперь введите цену в рублях (только цифры):")

@dp.message(AdminStates.waiting_for_new_product_price)
async def save_new_prod_price(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Введите только цифры.")
        return
    await state.update_data(new_prod_price=int(message.text))
    await state.set_state(AdminStates.waiting_for_new_product_crypto_price)
    await message.answer("Теперь введите цену в криптовалюте (например: 0.0005 BTC):")

@dp.message(AdminStates.waiting_for_new_product_crypto_price)
async def save_new_prod_crypto_price(message: Message, state: FSMContext):
    data = await state.get_data()
    settings = load_settings()
    max_id = max([p["id"] for p in settings["products"]], default=0)
    settings["products"].append({
        "id": max_id + 1, 
        "name": data["new_prod_name"], 
        "price": data["new_prod_price"],
        "crypto_price": message.text
    })
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Товар добавлен!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_location")
async def admin_location(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_location)
    await call.message.edit_text("Отправьте новую локацию (например: Пхукет, район Карон):")

@dp.message(AdminStates.waiting_for_location)
async def save_location(message: Message, state: FSMContext):
    settings = load_settings()
    settings["location"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Локация обновлена!", reply_markup=main_menu(ADMIN_ID))

@dp.callback_query(F.data == "admin_welcome")
async def admin_welcome(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_welcome)
    await call.message.edit_text("Отправьте новый приветственный текст:")

@dp.message(AdminStates.waiting_for_welcome)
async def save_welcome(message: Message, state: FSMContext):
    settings = load_settings()
    settings["welcome_text"] = message.text
    save_settings(settings)
    await state.clear()
    await message.answer("✅ Приветствие обновлено!", reply_markup=main_menu(ADMIN_ID))

# === БЛОК ЗАПУСКА ДЛЯ RENDER (WEBHOOK) ===

async def on_startup(bot: Bot):
    webhook_url = os.getenv("WEBHOOK_URL")
    if webhook_url:
        await bot.set_webhook(f"{webhook_url}/webhook")
        print(f"Webhook set to {webhook_url}/webhook")
    else:
        print("WEBHOOK_URL не задан!")

def main():
    # Проверка наличия settings.json
    if not os.path.exists(SETTINGS_FILE):
        save_settings({
            "welcome_text": "👋 Привет!",
            "location": "Пхукет",
            "products": [{"id": 1, "name": "Экскурсия", "price": 1000, "crypto_price": "10 USDT"}],
            "published_reviews": [],
            "payment_details": {
                "card_number": "0000 0000 0000 0000",
                "sbp_phone": "",
                "crypto_btc": "1A1zP1...",
                "crypto_trc20": "TXXX...",
                "crypto_bep20": "0xXXX..."
            }
        })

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
