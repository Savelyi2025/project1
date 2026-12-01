from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

import database as db
import market_prices

router = Router()

SUPPORTED_TICKERS = ["USD", "EUR", "CNY", "BTC", "ETH", "TON", "SOL", "USDT"]


class InvestForm(StatesGroup):
    waiting_for_ticker = State()
    waiting_for_quantity = State()
    waiting_for_buy_price = State()


def cancel_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)


@router.message(F.text == "📈 Портфель")
async def show_portfolio(message: types.Message):
    user_id = message.from_user.id
    assets = await db.get_investments(user_id)
    inline_kb = [[InlineKeyboardButton(text="➕ Добавить актив", callback_data="inv_add")]]

    if not assets:
        await message.answer(
            "📈 <b>Ваш инвестиционный портфель пуст.</b>\n\n"
            "Вы можете добавить валюту (<code>USD</code>, <code>EUR</code>, <code>CNY</code>) или криптовалюту "
            "(<code>BTC</code>, <code>ETH</code>, <code>TON</code>, <code>SOL</code>, <code>USDT</code>), "
            "а бот будет автоматически считать их текущую стоимость и доходность!",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=inline_kb)
        )
        return

    wait_msg = await message.answer("⏳ Загружаю актуальные биржевые котировки...")
    current_prices = await market_prices.get_all_current_prices()

    lines = ["📈 <b>Ваш инвестиционный портфель:</b>\n"]
    total_invested = 0.0
    total_current_val = 0.0

    for inv_id, ticker, qty, buy_price in assets:
        invested_rub = qty * buy_price
        total_invested += invested_rub

        live_price = current_prices.get(ticker, 0.0)
        if live_price > 0:
            cur_val = qty * live_price
            total_current_val += cur_val
            profit = cur_val - invested_rub
            profit_pct = (profit / invested_rub * 100) if invested_rub > 0 else 0.0
            sign = "+" if profit >= 0 else ""
            icon = "🟢" if profit >= 0 else "🔴"

            lines.append(
                f"🔹 <b>{ticker}</b> ({qty:g} шт.)\n"
                f"   Оценка: <b>{cur_val:,.2f} ₽</b> ({icon} {sign}{profit:,.0f} ₽ / {sign}{profit_pct:.1f}%)\n".replace(
                    ",", " ")
            )
        else:
            total_current_val += invested_rub
            lines.append(f"🔹 <b>{ticker}</b> ({qty:g} шт.) — курс временно недоступен\n")

        inline_kb.append([
            InlineKeyboardButton(text=f"🗑 Удалить {ticker} ({qty:g})", callback_data=f"inv_del_{inv_id}")
        ])

    total_profit = total_current_val - total_invested
    total_pct = (total_profit / total_invested * 100) if total_invested > 0 else 0.0
    t_sign = "+" if total_profit >= 0 else ""

    lines.append(
        f"💼 <b>Общая стоимость портфеля: {total_current_val:,.2f} ₽</b>\n"
        f"📊 Общий результат: <b>{t_sign}{total_profit:,.2f} ₽ ({t_sign}{total_pct:.1f}%)</b>".replace(",", " ")
    )

    await wait_msg.edit_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=inline_kb)
    )


@router.callback_query(F.data == "inv_add")
async def start_add_asset(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(InvestForm.waiting_for_ticker)
    tickers_str = ", ".join(f"<code>{t}</code>" for t in SUPPORTED_TICKERS)
    await callback.message.answer(
        f"📈 Введите тикер актива из списка:\n{tickers_str}",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )
    await callback.answer()


@router.message(InvestForm.waiting_for_ticker)
async def process_asset_ticker(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        return

    ticker = message.text.strip().upper()
    if ticker not in SUPPORTED_TICKERS:
        await message.answer(f"⚠️ Пока поддерживаются только: {', '.join(SUPPORTED_TICKERS)}. Введите тикер из списка:")
        return

    await state.update_data(inv_ticker=ticker)
    await state.set_state(InvestForm.waiting_for_quantity)
    await message.answer(f"🔢 Введите количество <b>{ticker}</b> (например: <code>100</code> или <code>0.05</code>):",
                         parse_mode="HTML")


@router.message(InvestForm.waiting_for_quantity)
async def process_asset_qty(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        return

    try:
        qty = float(message.text.replace(",", "."))
        if qty <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Введите положительное число:")
        return

    await state.update_data(inv_qty=qty)
    await state.set_state(InvestForm.waiting_for_buy_price)
    await message.answer("💸 Введите цену покупки за 1 единицу в рублях (например: <code>92.5</code>):")


@router.message(InvestForm.waiting_for_buy_price)
async def process_asset_price(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        return

    try:
        price = float(message.text.replace(",", "."))
        if price < 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Введите корректную цену в рублях:")
        return

    data = await state.get_data()
    ticker = data["inv_ticker"]
    qty = data["inv_qty"]

    await db.add_investment(message.from_user.id, ticker, qty, price)
    await state.clear()

    await message.answer(
        f"✅ Актив <b>{ticker}</b> ({qty:g} шт. по {price:.2f} ₽) добавлен в портфель!\n"
        f"Нажмите «📈 Портфель», чтобы увидеть актуальную оценку.",
        parse_mode="HTML"
    )


@router.callback_query(F.data.startswith("inv_del_"))
async def delete_asset(callback: types.CallbackQuery):
    inv_id = int(callback.data.split("_")[-1])
    if await db.delete_investment(callback.from_user.id, inv_id):
        await callback.answer("Актив удалён!")
        await callback.message.edit_text("🗑 Актив удалён из портфеля. Нажмите «📈 Портфель», чтобы обновить.")
    else:
        await callback.answer("Уже удалено.", show_alert=True)
