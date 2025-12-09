import asyncio
import json
import random
import string
import logging
from os import path
from aiogram import Bot, Dispatcher, types, F, Router
# Импортируем StateFilter и default_state для контроля состояния в не-FSM обработчиках
from aiogram.filters import CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# Включение логирования для вывода ошибок
logging.basicConfig(level=logging.INFO)

# ==============================================================================
# 1. КОНФИГУРАЦИЯ И ЗАГРУЗКА ДАННЫХ
# ==============================================================================

TOKEN = ""

PRODUCTS_FILE = 'products.json'

# Инициализация Router для обработки команд и сообщений
router = Router()


# Загрузка данных о товарах из JSON-файла
def load_products():
    """Загружает список товаров из products.json."""
    if not path.exists(PRODUCTS_FILE):
        logging.error(f"ОШИБКА: Файл {PRODUCTS_FILE} не найден. Проверьте его наличие.")
        return []
    try:
        with open(PRODUCTS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logging.error(f"ОШИБКА при загрузке JSON: {e}")
        return []


PRODUCTS = load_products()
PRODUCT_MAP = {p['id']: p for p in PRODUCTS}


# ==============================================================================
# 2. МАШИНА СОСТОЯНИЙ (FSM) ДЛЯ ОФОРМЛЕНИЯ ЗАКАЗА
# ==============================================================================

class OrderForm(StatesGroup):
    """Определяет шаги в процессе оформления заказа."""
    waiting_for_name = State()  # Ожидание имени пользователя
    waiting_for_address = State()  # Ожидание адреса доставки
    confirm_order = State()  # Ожидание подтверждения заказа


# ==============================================================================
# 3. ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ И КЛАВИАТУРЫ
# ==============================================================================

def generate_payment_code(length=12):
    """Генерирует случайный код для имитации оплаты через ЕРИП."""
    characters = string.ascii_uppercase + string.digits
    return ''.join(random.choice(characters) for _ in range(length))


def get_product_keyboard(product_id: str) -> InlineKeyboardMarkup:
    """Генерирует клавиатуру с кнопками 'Купить' и 'Назад' для товара."""
    buttons = [
        [
            InlineKeyboardButton(text="🛒 Купить этот товар", callback_data=f"buy_{product_id}")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_start_keyboard() -> InlineKeyboardMarkup:
    """Генерирует кнопку для возврата в главное меню."""
    buttons = [
        [
            InlineKeyboardButton(text="🏠 Вернуться в меню", callback_data="start_menu")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_product_card(product: dict) -> str:
    """Форматирует описание товара в MarkdownV2."""

    # Экранируем специальные символы MarkdownV2
    def escape_mdv2(text):
        for char in ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']:
            text = text.replace(char, f'\\{char}')
        return text

    name_esc = escape_mdv2(product['name'])
    desc_esc = escape_mdv2(product['description'])

    return (
        f"*{name_esc}*\n\n"
        f"*Описание:*{desc_esc}\n"
        f"*Цена:* {product['price']} ₽"
    )


def search_products(query: str) -> list:
    """Поиск товаров по запросу в названии, описании и тегах."""
    query_lower = query.lower().split()
    results = []

    for product in PRODUCTS:
        searchable_text = f"{product['name']} {product['description']} {' '.join(product['tags'])}".lower()

        if any(term in searchable_text for term in query_lower):
            results.append(product)

    return results


def get_search_results_keyboard(products: list) -> InlineKeyboardMarkup:
    """Генерирует клавиатуру со списком найденных товаров."""
    buttons = []
    for product in products:
        buttons.append([
            InlineKeyboardButton(text=f"✅ {product['name']} ({product['price']} ₽)",
                                 callback_data=f"view_{product['id']}")
        ])

    buttons.append([
        InlineKeyboardButton(text="❌ Отменить поиск", callback_data="start_menu")
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ==============================================================================
# 4. ОБРАБОТЧИКИ СООБЩЕНИЙ И КОМАНД
# ==============================================================================

@router.message(CommandStart())
async def command_start_handler(message: types.Message, state: FSMContext) -> None:
    """Обрабатывает команду /start и сбрасывает состояние."""
    await state.clear()  # Сброс всех состояний FSM

    # Используем replace('_', '\\_') для корректного отображения имени в MarkdownV2
    safe_name = message.from_user.full_name.replace('_', '\\_')

    greeting_message = (
        f"**Добро пожаловать в магазин Электротоваров\\!** 🤖\n\n"
        f"Привет, {safe_name}\\! Я Ваш личный помощник по поиску и покупке электроники\\. "
        "Просто **напишите мне, какой товар Вы ищете** \\(например, 'ноутбук', 'наушники' или 'мышь'\\)\\.\n\n"
        "Я просканирую каталог и предложу лучшие варианты\\!"
    )

    await message.answer(greeting_message, parse_mode='MarkdownV2')


@router.callback_query(F.data == 'start_menu')
async def go_to_main_menu(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Обрабатывает нажатие кнопки 'Вернуться в меню'."""
    await state.clear()

    greeting_message = (
        f"**Вы вернулись в главное меню\\.**\n"
        "Введите название товара для поиска \\(например, 'мышь' или 'часы'\\)\\."
    )

    await callback.message.edit_text(greeting_message, reply_markup=None, parse_mode='MarkdownV2')
    await callback.answer()


# ИСПРАВЛЕНИЕ: Добавлен StateFilter(default_state), чтобы этот обработчик
# срабатывал ТОЛЬКО в начальном (не FSM) состоянии.
@router.message(F.text, StateFilter(default_state))
async def handle_user_query(message: types.Message) -> None:
    """Обрабатывает текстовые запросы пользователей для поиска товара."""
    query = message.text.strip()

    if len(query) < 2:
        await message.answer("Пожалуйста, введите более двух символов для поиска\\.", parse_mode='MarkdownV2')
        return

    found_products = search_products(query)

    # Экранируем запрос для безопасного вывода в MarkdownV2
    safe_query = query.replace('.', '\\.').replace('-', '\\-')

    if not found_products:
        response = (
            f"😔 По запросу **'{safe_query}'** ничего не найдено в нашем каталоге\\.\n"
            "Попробуйте изменить запрос или поискать что\\-то другое \\(например, 'ноутбук' или 'гарнитура'\\)\\."
        )
        await message.answer(response, parse_mode='MarkdownV2')
        return

    # Выводим результаты поиска
    response = f"✅ Найдено товаров по запросу **'{safe_query}'**: {len(found_products)}\\.\n\nВыберите один из них:"

    keyboard = get_search_results_keyboard(found_products)
    await message.answer(response, reply_markup=keyboard, parse_mode='MarkdownV2')


# ==============================================================================
# 5. ОБРАБОТЧИКИ INLINE-КНОПОК (ПРОСМОТР, ПОКУПКА)
# ==============================================================================

@router.callback_query(F.data.startswith('view_'))
async def view_product(callback: types.CallbackQuery, state: FSMContext) -> None:
    """
    Отображает детальную карточку товара.
    """
    product_id = callback.data.split('_')[1]
    product = PRODUCT_MAP.get(product_id)

    if not product:
        await callback.answer("Ошибка: Товар не найден\\.", show_alert=True)
        return

    # Сохраняем ID товара в состояние FSM
    await state.update_data(current_product_id=product_id)

    # Содержимое карточки (только текст)
    text_content = get_product_card(product)
    keyboard = get_product_keyboard(product_id)

    # Удаляем предыдущее сообщение со списком
    await callback.message.delete()

    # Отправляем новое сообщение (только текст)
    await callback.message.answer(
        text_content,
        reply_markup=keyboard,
        parse_mode='MarkdownV2'
    )

    await callback.answer()


@router.callback_query(F.data.startswith('buy_'))
async def start_buy_process(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Начинает процесс оформления заказа."""
    user_data = await state.get_data()
    # current_product_id может быть пустым, если пользователь нажал 'Купить' сразу
    product_id = user_data.get('current_product_id') or callback.data.split('_')[1]

    product = PRODUCT_MAP.get(product_id)

    if not product:
        await callback.answer("Ошибка: Товар для покупки не найден\\.", show_alert=True)
        return

    # Переходим в состояние ожидания имени
    await state.set_state(OrderForm.waiting_for_name)
    await state.update_data(product_id_for_order=product_id)

    # Экранируем имя товара для MarkdownV2
    safe_product_name = product['name'].replace('-', '\\-').replace('.', '\\.')

    # Используем edit_text
    await callback.message.edit_text(
        text=(
            f"**Оформление заказа: {safe_product_name}**\n\n"
            "**Шаг 1 из 3:** Пожалуйста, введите **Ваше полное имя и фамилию** для оформления заказа\\."
        ),
        reply_markup=get_start_keyboard(),  # Оставляем кнопку отмены
        parse_mode='MarkdownV2'
    )
    await callback.answer()


@router.message(OrderForm.waiting_for_name)
async def process_name(message: types.Message, state: FSMContext) -> None:
    """Сохраняет имя и запрашивает адрес."""
    user_name = message.text.strip()

    # Проверка на наличие хотя бы двух слов (имя и фамилия)
    if len(user_name) < 5 or len(user_name.split()) < 2:
        await message.answer("Пожалуйста, введите полное имя и фамилию\\.", parse_mode='MarkdownV2')
        return

    await state.update_data(user_name=user_name)
    await state.set_state(OrderForm.waiting_for_address)

    # Экранируем имя пользователя для безопасного вывода
    safe_user_name = user_name.replace('_', '\\_')

    await message.answer(
        f"**Шаг 2 из 3:** Спасибо, {safe_user_name}\\! Теперь введите **адрес доставки** \\(город, улица, дом, квартира\\)\\.",
        reply_markup=get_start_keyboard(),
        parse_mode='MarkdownV2'
    )


@router.message(OrderForm.waiting_for_address)
async def process_address(message: types.Message, state: FSMContext) -> None:
    """Сохраняет адрес и запрашивает подтверждение."""
    user_address = message.text.strip()

    if len(user_address) < 10:
        await message.answer("Пожалуйста, введите полный и корректный адрес доставки\\.", parse_mode='MarkdownV2')
        return

    await state.update_data(user_address=user_address)
    user_data = await state.get_data()
    product = PRODUCT_MAP[user_data['product_id_for_order']]

    # Экранируем данные для MarkdownV2
    safe_product_name = product['name'].replace('.', '\\.')
    safe_user_name = user_data['user_name'].replace('_', '\\_')
    safe_user_address = user_data['user_address'].replace('.', '\\.').replace('-', '\\-')

    # Шаг 3: Подтверждение
    summary = (
        f"**Шаг 3 из 3: Подтверждение заказа**\n\n"
        f"**Товар:** {safe_product_name}\n"
        f"**Цена:** {product['price']} ₽\n"
        f"**Имя получателя:** {safe_user_name}\n"
        f"**Адрес доставки:** {safe_user_address}\n\n"
        "Все верно\\? Нажмите 'Подтвердить' для получения кода оплаты\\."
    )

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Подтвердить и получить код", callback_data="confirm_final")
        ],
        [
            InlineKeyboardButton(text="❌ Отменить заказ", callback_data="start_menu")
        ]
    ])

    await state.set_state(OrderForm.confirm_order)
    await message.answer(summary, reply_markup=keyboard, parse_mode='MarkdownV2')


@router.callback_query(F.data == 'confirm_final', OrderForm.confirm_order)
async def confirm_order_final(callback: types.CallbackQuery, state: FSMContext) -> None:
    """Генерирует код оплаты и завершает процесс заказа."""
    user_data = await state.get_data()
    product = PRODUCT_MAP[user_data['product_id_for_order']]

    # 💡 Имитация оплаты через ЕРИП
    payment_code = generate_payment_code()

    # Экранируем данные для MarkdownV2
    safe_product_name = product['name'].replace('.', '\\.')
    safe_user_address = user_data['user_address'].replace('.', '\\.').replace('-', '\\-')

    final_message = (
        f"**🎉 Ваш заказ на {safe_product_name} успешно оформлен\\!**\n\n"
        "Для завершения покупки переведите средства, используя следующий **код ЕРИП/платежа**:\n\n"
        f"**Код оплаты:** `{payment_code}`\n\n"
        f"**Сумма к оплате:** {product['price']} ₽\n"
        f"**Получатель:** Вымышленный магазин Электротоваров\n\n"
        "Мы свяжемся с Вами после получения оплаты для уточнения деталей доставки на адрес:\n"
        f"`{safe_user_address}`\n\n"
        "Спасибо за покупку\\!"
    )

    await state.clear()

    await callback.message.edit_text(final_message, reply_markup=get_start_keyboard(), parse_mode='MarkdownV2')
    await callback.answer()


# ==============================================================================
# 6. ЗАПУСК БОТА
# ==============================================================================

async def main() -> None:
    """Основная функция запуска бота."""
    bot = Bot(token=TOKEN)
    dp = Dispatcher()
    dp.include_router(router)

    logging.info("Бот запущен. Нажмите Ctrl+C для остановки.")
    await dp.start_polling(bot)


if __name__ == "__main__":
    if not PRODUCTS:
        logging.error("Каталог товаров пуст. Проверьте products.json.")
    else:
        try:
            asyncio.run(main())
        except KeyboardInterrupt:
            logging.info("Бот остановлен вручную.")