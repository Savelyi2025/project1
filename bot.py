import subprocess
import sys

for pkg in ("asyncpg", "pypdf", "opencv-python-headless", "numpy"):
    try:
        __import__(pkg.split("-")[0].replace("opencv", "cv2"))
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg])

import asyncio
import calendar
import csv
import receipt_scanner
from datetime import datetime, timedelta
import io
import logging
import os
import re
from dotenv import load_dotenv
import handlers_statements
import handlers_ai
import handlers_family
import handlers_invest
import handlers_support

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from aiogram.types import WebAppInfo
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton,
    BufferedInputFile
)

import database as db

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID")

logging.basicConfig(level=logging.INFO)

dp = Dispatcher()


class FinanceForm(StatesGroup):
    waiting_for_limit = State()
    waiting_for_broadcast = State()
    waiting_for_receipt_category = State()
    waiting_for_goal_title = State()
    waiting_for_goal_target = State()
    waiting_for_goal_deposit = State()
    waiting_for_sub_title = State()
    waiting_for_sub_amount = State()
    waiting_for_sub_day = State()
    waiting_for_search_query = State()


def get_main_kb():
    kb = [
        [KeyboardButton(text="📱 Открыть Mini App",
                        web_app=WebAppInfo(url="https://ваш_логин.github.io/CashCompass-Bot/"))],
        [KeyboardButton(text="📊 Отчет и прогноз"), KeyboardButton(text="📈 График расходов")],
        [KeyboardButton(text="📊 Отчет и прогноз"), KeyboardButton(text="📈 График расходов")],
        [KeyboardButton(text="🐷 Копилка"), KeyboardButton(text="🔄 Подписки")],
        [KeyboardButton(text="🧠 ИИ-советник"), KeyboardButton(text="👨‍👩‍👧‍👦 Семья")],
        [KeyboardButton(text="📈 Портфель"), KeyboardButton(text="🎯 Лимит")],
        [KeyboardButton(text="📜 История"), KeyboardButton(text="🔍 Поиск по тратам")],
        [KeyboardButton(text="📥 Экспорт CSV"), KeyboardButton(text="💬 Поддержка")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


def get_cancel_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)


async def build_transaction_feedback(user_id: int, trans_type: str) -> str:
    balance = await db.get_total_balance(user_id)
    text = f"\n\n💰 <b>Вам доступно:</b> {balance:.2f} ₽"

    if trans_type == "income":
        return text

    if balance < 0:
        text += " ⚠️ <i>(отрицательный баланс)</i>"

    limit = await db.get_monthly_limit(user_id)
    if limit > 0:
        summary = await db.get_monthly_summary(user_id)
        spent = summary["expense"]
        remaining = limit - spent
        percent = (spent / limit) * 100

        if remaining < 0:
            text += (
                f"\n🚨 <b>Ваш месячный лимит превышен!</b>\n"
                f"Вы потратили {spent:.2f} из {limit:.2f} ₽ (перерасход: {abs(remaining):.2f} ₽)"
            )
        elif percent >= 80:
            text += (
                f"\n⚠️ <b>Лимит на исходе:</b> у Вас осталось {remaining:.2f} из {limit:.2f} ₽ ({percent:.0f}%)"
            )
        else:
            text += (
                f"\n🎯 <b>Остаток Вашего лимита на месяц:</b> {remaining:.2f} из {limit:.2f} ₽ ({percent:.0f}%)"
            )
    else:
        text += "\n🎯 <i>Вы ещё не задали общий лимит на месяц (кнопка «🎯 Лимит»)</i>"

    return text


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await db.add_user(message.from_user.id, message.from_user.username)
    await message.answer(
        f"Здравствуйте, {message.from_user.first_name}! 👋\n"
        "Добро пожаловать в <b>CashCompass</b> — Ваш финансовый помощник.\n\n"
        "✍️ <b>Чтобы записать операцию, просто отправьте сообщение:</b>\n"
        "• <code>Еда 350</code> — запишет расход\n"
        "• <code>+5000 Стипендия</code> — запишет доход\n\n"
        "Аналитика и настройки доступны в меню ниже 👇",
        parse_mode="HTML",
        reply_markup=get_main_kb()
    )


@dp.message(F.text == "❌ Отмена")
async def cancel_handler(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Действие отменено. Вы вернулись в главное меню.", reply_markup=get_main_kb())


@dp.message(F.text == "🎯 Лимит")
async def start_limit(message: types.Message, state: FSMContext):
    current_limit = await db.get_monthly_limit(message.from_user.id)
    await state.set_state(FinanceForm.waiting_for_limit)
    await message.answer(
        f"Ваш текущий общий лимит на месяц: <b>{current_limit:.2f} ₽</b>\n"
        "Введите новую сумму лимита (или <code>0</code>, чтобы отключить контроль):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb()
    )


@dp.message(FinanceForm.waiting_for_limit)
async def process_limit(message: types.Message, state: FSMContext):
    try:
        limit = float(message.text.replace(",", "."))
        if limit < 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Пожалуйста, введите число больше или равное нулю:")
        return

    await db.set_monthly_limit(message.from_user.id, limit)
    await state.clear()
    msg = (
        "🎯 Контроль месячного лимита отключен."
        if limit == 0
        else f"🎯 Установлен Ваш новый лимит на месяц: <b>{limit:.2f} ₽</b>"
    )
    await message.answer(msg, parse_mode="HTML", reply_markup=get_main_kb())


@dp.message(Command("broadcast"))
async def start_broadcast(message: types.Message, state: FSMContext):
    if not ADMIN_ID or str(message.from_user.id) != str(ADMIN_ID):
        return

    await state.set_state(FinanceForm.waiting_for_broadcast)
    await message.answer(
        "📢 <b>Режим рассылки всем пользователям.</b>\n\n"
        "Введите текст сообщения, которое получат все зарегистрированные пользователи бота "
        "(можно использовать HTML-разметку, например <code>&lt;b&gt;жирный&lt;/b&gt;</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb()
    )


@dp.message(FinanceForm.waiting_for_broadcast)
async def process_broadcast(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Рассылка отменена.", reply_markup=get_main_kb())
        return

    await state.clear()
    users = await db.get_all_users()
    sent_count = 0
    error_count = 0

    status_msg = await message.answer(f"⏳ Начинаю рассылку для {len(users)} пользователей...")

    for user_id in users:
        try:
            await message.copy_to(chat_id=user_id)
            sent_count += 1
            await asyncio.sleep(0.05)
        except Exception as e:
            error_count += 1
            logging.warning(f"Ошибка доставки пользователю {user_id}: {e}")

    await status_msg.edit_text(
        f"✅ <b>Рассылка завершена!</b>\n\n"
        f"📨 Успешно доставлено: <b>{sent_count}</b>\n"
        f"🚫 Не доставлено (бот заблокирован): <b>{error_count}</b>",
        parse_mode="HTML"
    )
    await message.answer("Вы вернулись в главное меню:", reply_markup=get_main_kb())


@dp.message(F.text == "📊 Отчет и прогноз")
async def show_report(message: types.Message):
    user_id = message.from_user.id
    total_balance = await db.get_total_balance(user_id)
    summary = await db.get_monthly_summary(user_id)
    limit = await db.get_monthly_limit(user_id)

    income = summary["income"]
    expense = summary["expense"]

    now = datetime.now()
    days_passed = max(1, now.day)
    _, days_in_month = calendar.monthrange(now.year, now.month)
    avg_daily_expense = expense / days_passed
    projected_expense = avg_daily_expense * days_in_month

    text = (
        f"💰 <b>Всего Вам доступно: {total_balance:.2f} ₽</b>\n\n"
        f"📊 <b>Ваши операции за текущий месяц:</b>\n"
        f"🟢 Доходы за месяц: {income:.2f} ₽\n"
        f"🔴 Расходы за месяц: {expense:.2f} ₽\n\n"
        f"📅 Ваш средний расход в день: <b>{avg_daily_expense:.2f} ₽</b>\n"
        f"🔮 Прогноз трат до конца месяца: <b>{projected_expense:.2f} ₽</b>\n"
    )

    if income > 0:
        savings_rate = max(0.0, ((income - expense) / income) * 100)
        text += f"📈 Ваша норма сбережений за месяц: {savings_rate:.1f}%\n"

    if limit > 0:
        text += f"\n🎯 Ваш лимит на месяц: {limit:.2f} ₽ (осталось: {limit - expense:.2f} ₽)"
        if projected_expense > limit:
            text += "\n⚠️ <i>При текущем темпе трат Вы превысите лимит до конца месяца.</i>"

    await message.answer(text, parse_mode="HTML")


def create_chart_image(data: list[tuple[str, float]]) -> io.BytesIO:
    """Генерирует стильный кольцевой график расходов в памяти"""
    categories = [cat for cat, _ in data]
    amounts = [amt for _, amt in data]
    total_spent = sum(amounts)

    colors = [
        "#4E79A7", "#F28E2B", "#E15759", "#76B7B2",
        "#59A14F", "#EDC948", "#B07AA1", "#FF9DA7",
        "#9C755F", "#BAB0AC"
    ]

    fig, ax = plt.subplots(figsize=(7, 4.5), dpi=120)
    fig.patch.set_facecolor("#F8F9FA")

    wedges, _ = ax.pie(
        amounts,
        colors=colors[:len(categories)],
        startangle=140,
        wedgeprops=dict(width=0.42, edgecolor="#F8F9FA", linewidth=2)
    )
    ax.text(
        0, 0, f"Всего:\n{total_spent:,.0f} ₽".replace(",", " "),
        ha="center", va="center", fontsize=12, fontweight="bold", color="#212529"
    )
    legend_labels = [
        f"{cat} — {amt:,.0f} ₽ ({amt / total_spent * 100:.1f}%)".replace(",", " ")
        for cat, amt in data
    ]
    ax.legend(
        wedges, legend_labels,
        title="Категории",
        loc="center left",
        bbox_to_anchor=(0.95, 0.5),
        frameon=False,
        fontsize=9
    )
    ax.set_title("Структура расходов за месяц", fontsize=13, fontweight="bold", pad=12, color="#212529")

    buf = io.BytesIO()
    plt.savefig(buf, format="png", bbox_inches="tight", facecolor=fig.get_facecolor())
    buf.seek(0)
    plt.close(fig)
    return buf


@dp.message(F.text == "📈 График расходов")
async def send_expense_chart(message: types.Message):
    data = await db.get_monthly_expenses_by_category(message.from_user.id)
    if not data:
        await message.answer("У Вас ещё нет расходов в этом месяце для построения графика.")
        return

    buf = create_chart_image(data)
    photo = BufferedInputFile(buf.read(), filename="chart.png")

    await message.answer_photo(
        photo=photo,
        caption="📉 <b>Ваши расходы за текущий месяц</b>",
        parse_mode="HTML"
    )


@dp.message(F.text == "📜 История")
async def show_history(message: types.Message):
    rows = await db.get_recent_transactions(message.from_user.id)
    if not rows:
        await message.answer("Ваша история операций пока пуста.")
        return

    lines = []
    inline_kb = []
    for trans_id, t_type, cat, amt, date_str in rows:
        icon = "🟢 +" if t_type == "income" else "🔴 -"
        lines.append(f"<b>#{trans_id}</b> | {icon}{amt:.2f} ₽ — {cat} ({date_str})")
        inline_kb.append([
            InlineKeyboardButton(
                text=f"🗑 Удалить #{trans_id} ({cat} {amt:.0f} ₽)",
                callback_data=f"del_{trans_id}"
            )
        ])

    markup = InlineKeyboardMarkup(inline_keyboard=inline_kb)
    await message.answer(
        "📜 <b>Ваши последние 5 операций:</b>\n<i>Нажмите на кнопку ниже, если хотите удалить запись:</i>\n\n" + "\n".join(
            lines),
        parse_mode="HTML",
        reply_markup=markup
    )


@dp.callback_query(F.data.startswith("del_"))
async def process_delete_callback(callback: types.CallbackQuery):
    _, trans_id_str = callback.data.split("_")
    trans_id = int(trans_id_str)
    deleted = await db.delete_transaction_by_id(callback.from_user.id, trans_id)
    if deleted:
        await callback.answer(f"Запись #{trans_id} удалена!")
        await callback.message.edit_text(
            f"✅ Операция <b>#{trans_id}</b> удалена. Нажмите «📜 История», чтобы обновить список.",
            parse_mode="HTML"
        )
    else:
        await callback.answer("Эта запись уже была удалена.", show_alert=True)


@dp.message(F.text == "🔍 Поиск по тратам")
async def start_search(message: types.Message, state: FSMContext):
    await state.set_state(FinanceForm.waiting_for_search_query)
    await message.answer(
        "🔍 <b>Поиск по операциям</b>\n\n"
        "Введите название категории (например: <code>Еда</code>), сумму (<code>350</code>) или дату (<code>01.12</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb()
    )


@dp.message(FinanceForm.waiting_for_search_query)
async def process_search(message: types.Message, state: FSMContext):
    query = message.text.strip()
    results = await db.search_transactions(message.from_user.id, query)
    await state.clear()

    if not results:
        await message.answer(
            f"😕 По запросу «<b>{query}</b>» ничего не найдено.",
            parse_mode="HTML",
            reply_markup=get_main_kb()
        )
        return

    lines = []
    total_expense = 0.0
    total_income = 0.0

    for trans_id, t_type, cat, amt, date_str in results:
        if t_type == "income":
            icon = "🟢 +"
            total_income += amt
        else:
            icon = "🔴 -"
            total_expense += amt
        lines.append(f"<b>#{trans_id}</b> | {icon}{amt:.2f} ₽ — {cat} (<i>{date_str}</i>)")

    summary_text = f"\n\n📊 <b>Итого по найденному:</b>"
    if total_expense > 0:
        summary_text += f"\n🔴 Расходы: <b>{total_expense:.2f} ₽</b>"
    if total_income > 0:
        summary_text += f"\n🟢 Доходы: <b>{total_income:.2f} ₽</b>"

    await message.answer(
        f"🔍 <b>Результаты поиска по запросу «{query}»:</b>\n\n" + "\n".join(lines) + summary_text,
        parse_mode="HTML",
        reply_markup=get_main_kb()
    )


@dp.message(F.text == "🐷 Копилка")
async def show_goals(message: types.Message):
    goals = await db.get_goals(message.from_user.id)
    inline_kb = [[InlineKeyboardButton(text="➕ Создать новую цель", callback_data="goal_add")]]

    if not goals:
        await message.answer(
            "🐷 <b>Ваша копилка пока пуста.</b>\n"
            "Создайте финансовую цель, чтобы удобно откладывать на неё средства!",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=inline_kb)
        )
        return

    lines = ["🐷 <b>Ваши цели в копилке:</b>\n"]
    for goal_id, title, target, current in goals:
        percent = min(100, int((current / target) * 100)) if target > 0 else 0
        filled = percent // 10
        bar = "🟩" * filled + "⬜" * (10 - filled)
        status = "🎉 <i>Цель достигнута!</i>" if current >= target else f"Осталось: {max(0.0, target - current):.2f} ₽"

        lines.append(
            f"🎯 <b>{title}</b>\n"
            f"{bar} <b>{percent}%</b>\n"
            f"Накоплено: <b>{current:.2f}</b> из <b>{target:.2f} ₽</b> ({status})\n"
        )
        inline_kb.append([
            InlineKeyboardButton(text=f"💰 Пополнить «{title}»", callback_data=f"goal_dep_{goal_id}"),
            InlineKeyboardButton(text="🗑", callback_data=f"goal_del_{goal_id}")
        ])

    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=inline_kb)
    )


@dp.callback_query(F.data == "goal_add")
async def start_add_goal(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(FinanceForm.waiting_for_goal_title)
    await callback.message.answer(
        "🐷 На что будем копить? Введите название цели (например: <code>Новый ноутбук</code> или <code>Отпуск</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb()
    )
    await callback.answer()


@dp.message(FinanceForm.waiting_for_goal_title)
async def process_goal_title(message: types.Message, state: FSMContext):
    await state.update_data(goal_title=message.text.strip())
    await state.set_state(FinanceForm.waiting_for_goal_target)
    await message.answer("💰 Введите целевую сумму в рублях (только число):")


@dp.message(FinanceForm.waiting_for_goal_target)
async def process_goal_target(message: types.Message, state: FSMContext):
    try:
        target = float(message.text.replace(",", "."))
        if target <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Пожалуйста, введите корректную сумму больше нуля:")
        return

    data = await state.get_data()
    title = data["goal_title"]
    await db.add_goal(message.from_user.id, title, target)
    await state.clear()

    await message.answer(
        f"✅ Цель <b>«{title}»</b> на сумму <b>{target:.2f} ₽</b> добавлена в копилку!",
        parse_mode="HTML",
        reply_markup=get_main_kb()
    )


@dp.callback_query(F.data.startswith("goal_dep_"))
async def start_deposit_goal(callback: types.CallbackQuery, state: FSMContext):
    goal_id = int(callback.data.split("_")[-1])
    user_id = callback.from_user.id
    balance = await db.get_total_balance(user_id)

    if balance <= 0:
        await callback.answer("На Вашем счёте недостаточно средств для пополнения копилки!", show_alert=True)
        return

    await state.update_data(deposit_goal_id=goal_id)
    await state.set_state(FinanceForm.waiting_for_goal_deposit)
    await callback.message.answer(
        f"💸 Введите сумму, которую хотите отложить из доступных средств.\n"
        f"💰 <b>Сейчас Вам доступно: {balance:.2f} ₽</b>",
        parse_mode="HTML",
        reply_markup=get_cancel_kb()
    )
    await callback.answer()


@dp.message(FinanceForm.waiting_for_goal_deposit)
async def process_deposit_goal(message: types.Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Пожалуйста, введите корректную сумму больше нуля:")
        return

    user_id = message.from_user.id
    balance = await db.get_total_balance(user_id)

    if amount > balance:
        await message.answer(
            f"⚠️ Недостаточно средств на балансе! Вам доступно только <b>{balance:.2f} ₽</b>.\n"
            f"Введите сумму не больше этой или нажмите «❌ Отмена»:",
            parse_mode="HTML"
        )
        return

    data = await state.get_data()
    goal_id = data["deposit_goal_id"]
    goal = await db.get_goal_by_id(user_id, goal_id)

    if not goal:
        await state.clear()
        await message.answer("❌ Не удалось найти эту цель.", reply_markup=get_main_kb())
        return

    title = goal[0]
    success = await db.top_up_goal(user_id, goal_id, amount)
    await state.clear()

    if success:
        # Списываем отложенную сумму с доступного баланса
        await db.add_transaction(user_id, "expense", f"Копилка: {title}", amount)
        new_balance = await db.get_total_balance(user_id)
        await message.answer(
            f"✅ В цель <b>«{title}»</b> отложено <b>{amount:.2f} ₽</b>!\n"
            f"💰 Остаток доступных средств: <b>{new_balance:.2f} ₽</b>",
            parse_mode="HTML",
            reply_markup=get_main_kb()
        )
    else:
        await message.answer("❌ Произошла ошибка при пополнении цели.", reply_markup=get_main_kb())


@dp.callback_query(F.data.startswith("goal_del_"))
async def process_delete_goal(callback: types.CallbackQuery):
    goal_id = int(callback.data.split("_")[-1])
    user_id = callback.from_user.id
    goal = await db.get_goal_by_id(user_id, goal_id)

    if not goal:
        await callback.answer("Цель уже была удалена.", show_alert=True)
        return

    title, _, current_amount = goal
    deleted = await db.delete_goal(user_id, goal_id)

    if deleted:
        msg = f"🗑 Цель <b>«{title}»</b> удалена."
        # Если в копилке были деньги — возвращаем их обратно на общий баланс
        if current_amount > 0:
            await db.add_transaction(user_id, "income", f"Возврат из копилки: {title}", current_amount)
            msg += f"\n💰 Накопленные <b>{current_amount:.2f} ₽</b> возвращены на Ваш доступный баланс!"

        await callback.answer("Цель удалена!")
        await callback.message.edit_text(msg, parse_mode="HTML")
    else:
        await callback.answer("Не удалось удалить цель.", show_alert=True)


@dp.message(F.text == "🔄 Подписки")
async def show_subscriptions(message: types.Message):
    subs = await db.get_subscriptions(message.from_user.id)
    inline_kb = [[InlineKeyboardButton(text="➕ Добавить подписку", callback_data="sub_add")]]

    if not subs:
        await message.answer(
            "🔄 <b>У Вас пока нет добавленных подписок.</b>\n"
            "Добавьте регулярные сервисы (Яндекс Плюс, Telegram Premium, связь и т.д.), чтобы контролировать ежемесячные списания.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=inline_kb)
        )
        return

    lines = ["🔄 <b>Ваши регулярные подписки:</b>\n"]
    total_monthly = 0.0

    for sub_id, title, amount, pay_day, _ in subs:
        total_monthly += amount
        lines.append(f"🔹 <b>{title}</b> — <b>{amount:.2f} ₽</b> (списание <b>{pay_day}-го</b> числа)")
        inline_kb.append([
            InlineKeyboardButton(
                text=f"✅ Оплатить «{title}» ({amount:.0f} ₽)",
                callback_data=f"sub_pay_{sub_id}"
            ),
            InlineKeyboardButton(
                text="🗑",
                callback_data=f"sub_del_{sub_id}"
            )
        ])

    lines.append(f"\n💳 <b>Итого в месяц на подписки: {total_monthly:.2f} ₽</b>")

    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=inline_kb)
    )


@dp.callback_query(F.data.startswith("sub_pay_"))
async def process_pay_sub(callback: types.CallbackQuery):
    sub_id = int(callback.data.split("_")[-1])
    user_id = callback.from_user.id
    sub = await db.get_subscription_by_id(user_id, sub_id)

    if not sub:
        await callback.answer("Подписка не найдена.", show_alert=True)
        return

    title, amount = sub
    balance = await db.get_total_balance(user_id)
    if amount > balance:
        await callback.answer(
            f"Недостаточно средств! Доступно: {balance:.2f} ₽, нужно: {amount:.2f} ₽",
            show_alert=True
        )
        return

    category = f"Подписка: {title}"
    await db.add_transaction(user_id, "expense", category, amount)

    reply_text = f"✅ Подписка <b>«{title}»</b> оплачена и записана в расходы!\nРасход: <b>{amount:.2f} ₽</b>"
    reply_text += await build_transaction_feedback(user_id, "expense")

    await callback.message.answer(reply_text, parse_mode="HTML")
    await callback.answer("Расход записан!")


@dp.callback_query(F.data == "sub_add")
async def start_add_sub(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(FinanceForm.waiting_for_sub_title)
    await callback.message.answer(
        "🔄 Введите название подписки (например: <code>Яндекс Плюс</code> или <code>Интернет</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_kb()
    )
    await callback.answer()


@dp.message(FinanceForm.waiting_for_sub_title)
async def process_sub_title(message: types.Message, state: FSMContext):
    await state.update_data(sub_title=message.text.strip())
    await state.set_state(FinanceForm.waiting_for_sub_amount)
    await message.answer("💸 Введите ежемесячную стоимость подписки в рублях (только число):")


@dp.message(FinanceForm.waiting_for_sub_amount)
async def process_sub_amount(message: types.Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Пожалуйста, введите корректную сумму больше нуля:")
        return

    await state.update_data(sub_amount=amount)
    await state.set_state(FinanceForm.waiting_for_sub_day)
    await message.answer("📅 Введите число месяца, когда списывается оплата (от <code>1</code> до <code>31</code>):",
                         parse_mode="HTML")


@dp.message(FinanceForm.waiting_for_sub_day)
async def process_sub_day(message: types.Message, state: FSMContext):
    if not message.text.isdigit() or not (1 <= int(message.text) <= 31):
        await message.answer("⚠️ Пожалуйста, введите целое число от 1 до 31:")
        return

    pay_day = int(message.text)
    data = await state.get_data()
    title = data["sub_title"]
    amount = data["sub_amount"]

    await db.add_subscription(message.from_user.id, title, amount, pay_day)
    await state.clear()

    await message.answer(
        f"✅ Подписка <b>«{title}»</b> ({amount:.2f} ₽, списание {pay_day}-го числа) добавлена!",
        parse_mode="HTML",
        reply_markup=get_main_kb()
    )


@dp.callback_query(F.data.startswith("sub_del_"))
async def process_delete_sub(callback: types.CallbackQuery):
    sub_id = int(callback.data.split("_")[-1])
    deleted = await db.delete_subscription(callback.from_user.id, sub_id)
    if deleted:
        await callback.answer("Подписка удалена!")
        await callback.message.edit_text("🗑 Подписка удалена. Нажмите «🔄 Подписки», чтобы обновить список.")
    else:
        await callback.answer("Подписка уже была удалена.", show_alert=True)


@dp.message(F.text == "📥 Экспорт CSV")
async def export_csv(message: types.Message):
    rows = await db.get_all_transactions(message.from_user.id)
    if not rows:
        await message.answer("За текущий месяц у Вас пока нет операций для выгрузки.")
        return

    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["ID", "Дата и время", "Тип", "Категория", "Сумма (руб.)"])

    total_income = 0.0
    total_expense = 0.0

    for trans_id, created_at, t_type, category, amount in rows:
        if t_type == "income":
            t_type_ru = "Доход"
            total_income += amount
        else:
            t_type_ru = "Расход"
            total_expense += amount
        writer.writerow([trans_id, created_at, t_type_ru, category, f"{amount:.2f}"])

    balance = total_income - total_expense
    writer.writerow([])
    writer.writerow(["", "", "", "ИТОГО ДОХОД ЗА МЕСЯЦ:", f"{total_income:.2f}"])
    writer.writerow(["", "", "", "ИТОГО РАСХОД ЗА МЕСЯЦ:", f"{total_expense:.2f}"])
    writer.writerow(["", "", "", "ИТОГОВЫЙ БАЛАНС:", f"{balance:.2f}"])

    doc = BufferedInputFile(
        output.getvalue().encode("utf-8-sig"),
        filename="cashcompass_month_report.csv"
    )
    await message.answer_document(
        document=doc,
        caption=(
            f"📥 <b>Ваш отчёт за текущий месяц готов!</b>\n\n"
            f"🟢 Общий доход: <b>{total_income:.2f} ₽</b>\n"
            f"🔴 Общий расход: <b>{total_expense:.2f} ₽</b>\n"
            f"💰 Баланс за месяц: <b>{balance:.2f} ₽</b>"
        ),
        parse_mode="HTML"
    )


@dp.message(F.photo)
async def handle_receipt_photo(message: types.Message, state: FSMContext):
    status_msg = await message.answer("🔍 Сканирую чек, подождите пару секунд...")

    photo = message.photo[-1]
    file_io = io.BytesIO()
    await message.bot.download(photo, destination=file_io)
    image_bytes = file_io.getvalue()

    result = await receipt_scanner.parse_receipt_image(image_bytes)

    if not result.get("success"):
        await status_msg.edit_text(
            "😕 Не удалось автоматически распознать сумму на этом фото.\n"
            "Попробуйте сфотографировать чек чётче или введите трату текстом (например: <code>Еда 350</code>).",
            parse_mode="HTML"
        )
        return

    amount = result["amount"]
    category = result["category"]
    method = result["method"]

    await state.update_data(receipt_amount=amount, receipt_category=category)

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"✅ Записать ({category} — {amount:.2f} ₽)", callback_data="receipt_confirm")],
        [InlineKeyboardButton(text="✏️ Изменить категорию", callback_data="receipt_change_cat")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="receipt_cancel")]
    ])

    await status_msg.edit_text(
        f"🧾 <b>Чек успешно распознан!</b>\n"
        f"⚙️ Метод: <i>{method}</i>\n\n"
        f"💸 Сумма: <b>{amount:.2f} ₽</b>\n"
        f"📂 Категория: <b>{category}</b>\n\n"
        f"Подтвердите запись или выберите другую категорию:",
        parse_mode="HTML",
        reply_markup=kb
    )


@dp.callback_query(F.data == "receipt_confirm")
async def confirm_receipt(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    amount = data.get("receipt_amount")
    category = data.get("receipt_category")

    if not amount or not category:
        await callback.answer("Данные чека устарели. Отправьте фото заново.", show_alert=True)
        return

    user_id = callback.from_user.id
    user_id = callback.from_user.id
    balance = await db.get_total_balance(user_id)
    if amount > balance:
        await state.clear()
        await callback.message.edit_text(
            f"❌ <b>Недостаточно средств для оплаты чека!</b>\n"
            f"Сумма чека: <b>{amount:.2f} ₽</b>, доступно: <b>{balance:.2f} ₽</b>.",
            parse_mode="HTML"
        )
        await callback.answer("Недостаточно средств!", show_alert=True)
        return

    await state.clear()

    reply_text = f"✅ Чек записан в расходы!\nРасход: {amount:.2f} ₽\nКатегория: {category}"
    reply_text += await build_transaction_feedback(user_id, "expense")

    await callback.message.edit_text(reply_text, parse_mode="HTML")
    await callback.answer("Расход сохранён!")


@dp.callback_query(F.data == "receipt_change_cat")
async def change_receipt_category(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(FinanceForm.waiting_for_receipt_category)
    await callback.message.edit_text(
        "✍️ Напишите название категории для этого чека (например: <code>Аптека</code> или <code>Одежда</code>):",
        parse_mode="HTML")
    await callback.answer()


@dp.message(FinanceForm.waiting_for_receipt_category)
async def save_custom_receipt_category(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Запись чека отменена.", reply_markup=get_main_kb())
        return

    data = await state.get_data()
    amount = data.get("receipt_amount")
    category = message.text.strip().capitalize()
    user_id = message.from_user.id

    await db.add_transaction(user_id, "expense", category, amount)
    await state.clear()

    reply_text = f"✅ Чек записан в расходы!\nРасход: {amount:.2f} ₽\nКатегория: {category}"
    reply_text += await build_transaction_feedback(user_id, "expense")

    await message.answer(reply_text, parse_mode="HTML", reply_markup=get_main_kb())


@dp.callback_query(F.data == "receipt_cancel")
async def cancel_receipt(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Распознавание чека отменено.")
    await callback.answer()


from aiogram import Router

fallback_router = Router()

import html
from aiogram import Router

fallback_router = Router()


@fallback_router.message(F.text)
async def quick_entry_handler(message: types.Message):
    await db.add_user(message.from_user.id, message.from_user.username)
    text = message.text.strip()

    match_cat_first = re.match(r"^(\+?)([а-яА-Яa-zA-Z\s]+?)\s+(\d+(?:[.,]\d+)?)$", text)
    match_num_first = re.match(r"^(\+?)(\d+(?:[.,]\d+)?)\s+([а-яА-Яa-zA-Z\s]+)$", text)

    if match_cat_first:
        sign, category, amount_str = match_cat_first.groups()
    elif match_num_first:
        sign, amount_str, category = match_num_first.groups()
    else:
        await message.answer(
            "Извините, я не понял команду 🤔 Используйте кнопки меню или напишите в формате:\n"
            "• <code>Еда 350</code> — для расхода\n"
            "• <code>+5000 Стипендия</code> — для дохода",
            parse_mode="HTML"
        )
        return

    amount = float(amount_str.replace(",", "."))
    if amount <= 0:
        return

    trans_type = "income" if sign == "+" else "expense"
    category = category.strip().capitalize()
    user_id = message.from_user.id

    # Защита от ухода в минус
    if trans_type == "expense":
        balance = await db.get_total_balance(user_id)
        if amount > balance:
            await message.answer(
                f"❌ <b>Недостаточно средств на балансе!</b>\n\n"
                f"💸 Сумма расхода: <b>{amount:.2f} ₽</b>\n"
                f"💰 Вам доступно: <b>{balance:.2f} ₽</b>\n\n"
                f"<i>Операция не записана, чтобы баланс не ушёл в минус. Сначала запишите доход (например: <code>+1000 Доход</code>).</i>",
                parse_mode="HTML",
                reply_markup=get_main_kb()
            )
            return

    await db.add_transaction(user_id, trans_type, category, amount)
    type_word = "Доход" if trans_type == "income" else "Расход"
    safe_category = html.escape(category)

    reply_text = f"⚡ Быстрая запись выполнена!\n{type_word}: {amount:.2f} ₽\nКатегория: {safe_category}"
    reply_text += await build_transaction_feedback(user_id, trans_type)

    await message.answer(reply_text, parse_mode="HTML", reply_markup=get_main_kb())


async def broadcast_message(bot: Bot, text: str):
    users = await db.get_all_users()
    for user_id in users:
        try:
            await bot.send_message(chat_id=user_id, text=text, parse_mode="HTML")
            await asyncio.sleep(0.05)
        except Exception as e:
            logging.warning(f"Не удалось отправить уведомление пользователю {user_id}: {e}")


async def subscription_reminder_worker(bot: Bot):
    """Фоновая проверка подписок раз в час и отправка напоминаний"""
    while True:
        try:
            now = datetime.now()
            today_str = now.strftime("%Y-%m-%d")
            tomorrow = now + timedelta(days=1)

            subs = await db.get_all_subscriptions_for_reminders()
            for sub_id, user_id, title, amount, pay_day, last_reminded in subs:
                # Если сегодня уже напоминали по этой подписке — пропускаем
                if last_reminded == today_str:
                    continue

                msg_text = None
                if now.day == pay_day:
                    msg_text = (
                        f"🔔 <b>Сегодня день списания подписки!</b>\n\n"
                        f"🔹 Сервис: <b>{title}</b>\n"
                        f"💸 Сумма: <b>{amount:.2f} ₽</b>\n\n"
                        f"<i>Не забудьте отметить оплату в меню «🔄 Подписки».</i>"
                    )
                elif tomorrow.day == pay_day:
                    msg_text = (
                        f"⏳ <b>Напоминание: завтра списание подписки!</b>\n\n"
                        f"🔹 Сервис: <b>{title}</b>\n"
                        f"💸 Сумма: <b>{amount:.2f} ₽</b> (списание {pay_day}-го числа)"
                    )

                if msg_text:
                    try:
                        await bot.send_message(chat_id=user_id, text=msg_text, parse_mode="HTML")
                        await db.update_subscription_reminded(sub_id, today_str)
                        await asyncio.sleep(0.05)
                    except Exception as e:
                        logging.warning(f"Не удалось отправить напоминание о подписке {sub_id}: {e}")
        except Exception as e:
            logging.error(f"Ошибка в фоновой задаче подписок: {e}")

        # Проверяем раз в час (3600 секунд)
        await asyncio.sleep(3600)


async def on_startup(bot: Bot):
    await db.init_db()
    asyncio.create_task(subscription_reminder_worker(bot))
    await broadcast_message(
        bot,
        "🟢 <b>Бот CashCompass снова в сети</b> и готов к работе!"
    )


async def on_shutdown(bot: Bot):
    await broadcast_message(
        bot,
        "🔴 <b>Бот CashCompass временно выключен</b> на техническое обслуживание."
    )
    await db.close_db()


async def main():
    bot = Bot(token=BOT_TOKEN)

    dp.include_router(handlers_statements.router)
    dp.include_router(handlers_ai.router)
    dp.include_router(handlers_family.router)
    dp.include_router(handlers_invest.router)
    dp.include_router(handlers_support.router)
    dp.include_router(fallback_router)

    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
