import random
import re
from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

import database as db

router = Router()


class FamilyForm(StatesGroup):
    waiting_for_family_name = State()
    waiting_for_invite_code = State()
    waiting_for_family_entry = State()


def cancel_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)


@router.message(F.text == "👨‍👩‍👧‍👦 Семья")
async def show_family_menu(message: types.Message):
    user_id = message.from_user.id
    fam = await db.get_user_family(user_id)

    if not fam:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Создать общий бюджет", callback_data="fam_create")],
            [InlineKeyboardButton(text="🔑 Войти по коду приглашения", callback_data="fam_join")]
        ])
        await message.answer(
            "👨‍👩‍👧‍👦 <b>Семейный / общий бюджет</b>\n\n"
            "Вы пока не состоите в общем кошельке. Вы можете создать новый бюджет и отправить код близким или присоединиться по готовому коду:",
            parse_mode="HTML",
            reply_markup=kb
        )
        return

    family_id, family_name, invite_code, _ = fam
    totals, recent = await db.get_family_summary_and_recent(family_id)
    balance = totals["income"] - totals["expense"]

    text = (
        f"👨‍👩‍👧‍👦 <b>Общий бюджет: «{family_name}»</b>\n"
        f"🔑 Код приглашения: <code>{invite_code}</code>\n\n"
        f"💰 <b>Общий баланс: {balance:.2f} ₽</b>\n"
        f"🟢 Общие доходы: {totals['income']:.2f} ₽\n"
        f"🔴 Общие расходы: {totals['expense']:.2f} ₽\n\n"
    )

    if recent:
        text += "📜 <b>Последние общие операции:</b>\n"
        for m_name, t_type, cat, amt, date_str in recent:
            icon = "🟢 +" if t_type == "income" else "🔴 -"
            text += f"• {icon}{amt:.0f} ₽ — {cat} (<i>{m_name}, {date_str}</i>)\n"
    else:
        text += "<i>В общем бюджете пока нет операций.</i>"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✍️ Записать в общий бюджет", callback_data="fam_add_tx")],
        [InlineKeyboardButton(text="🚪 Выйти из общего бюджета", callback_data="fam_leave")]
    ])

    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "fam_create")
async def start_create_family(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(FamilyForm.waiting_for_family_name)
    await callback.message.answer(
        "🏠 Введите название общего бюджета (например: <code>Семья</code> или <code>Совместный отпуск</code>):",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )
    await callback.answer()


@router.message(FamilyForm.waiting_for_family_name)
async def process_create_family(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        return

    fam_name = message.text.strip()
    invite_code = f"FAM-{random.randint(1000, 9999)}"
    member_name = message.from_user.first_name or "Участник"

    await db.create_family(message.from_user.id, member_name, fam_name, invite_code)
    await state.clear()

    await message.answer(
        f"✅ Общий бюджет <b>«{fam_name}»</b> создан!\n\n"
        f"🔑 Отправьте этот код партнёру или членам семьи:\n"
        f"<code>{invite_code}</code>\n\n"
        f"Нажмите «👨‍👩‍👧‍👦 Семья» в меню, чтобы открыть общий кошелёк.",
        parse_mode="HTML"
    )


@router.callback_query(F.data == "fam_join")
async def start_join_family(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(FamilyForm.waiting_for_invite_code)
    await callback.message.answer(
        "🔑 Введите код приглашения (например: <code>FAM-1234</code>):",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )
    await callback.answer()


@router.message(FamilyForm.waiting_for_invite_code)
async def process_join_family(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        return

    code = message.text.strip().upper()
    member_name = message.from_user.first_name or "Участник"
    family_name = await db.join_family_by_code(message.from_user.id, member_name, code)
    await state.clear()

    if not family_name:
        await message.answer(
            "❌ Код не найден. Проверьте правильность и попробуйте снова через меню «👨‍👩‍👧‍👦 Семья».")
        return

    await message.answer(
        f"🎉 Вы успешно присоединились к общему бюджету <b>«{family_name}»</b>!\n"
        f"Нажмите «👨‍👩‍👧‍👦 Семья», чтобы посмотреть баланс и добавить операцию.",
        parse_mode="HTML"
    )


@router.callback_query(F.data == "fam_add_tx")
async def start_family_tx(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(FamilyForm.waiting_for_family_entry)
    await callback.message.answer(
        "✍️ Введите общую операцию в привычном формате:\n"
        "• <code>Продукты 2400</code> — общий расход\n"
        "• <code>+30000 Бюджет</code> — пополнение общего кошелька",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )
    await callback.answer()


@router.message(FamilyForm.waiting_for_family_entry)
async def process_family_tx(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        return

    fam = await db.get_user_family(message.from_user.id)
    if not fam:
        await state.clear()
        return

    text = message.text.strip()
    m1 = re.match(r"^(\+?)([а-яА-Яa-zA-Z\s]+?)\s+(\d+(?:[.,]\d+)?)$", text)
    m2 = re.match(r"^(\+?)(\d+(?:[.,]\d+)?)\s+([а-яА-Яa-zA-Z\s]+)$", text)

    if m1:
        sign, category, amount_str = m1.groups()
    elif m2:
        sign, amount_str, category = m2.groups()
    else:
        await message.answer("⚠️ Неверный формат. Напишите, например: <code>Продукты 1500</code>", parse_mode="HTML")
        return

    amount = float(amount_str.replace(",", "."))
    if amount <= 0:
        return

    trans_type = "income" if sign == "+" else "expense"
    category = category.strip().capitalize()
    family_id, family_name, _, member_name = fam

    await db.add_family_transaction(family_id, message.from_user.id, member_name, trans_type, category, amount)
    await state.clear()

    type_word = "Общий доход" if trans_type == "income" else "Общий расход"
    await message.answer(
        f"✅ Записано в бюджет <b>«{family_name}»</b>!\n"
        f"{type_word}: <b>{amount:.2f} ₽</b> ({category})\n"
        f"👤 Автор: {member_name}",
        parse_mode="HTML"
    )


@router.callback_query(F.data == "fam_leave")
async def process_leave_family(callback: types.CallbackQuery):
    await db.leave_family(callback.from_user.id)
    await callback.message.edit_text("🚪 Вы вышли из общего бюджета. Ваши личные финансы остались без изменений.")
    await callback.answer()
