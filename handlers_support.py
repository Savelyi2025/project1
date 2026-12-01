import os
from dotenv import load_dotenv
from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

load_dotenv()
ADMIN_ID = os.getenv("ADMIN_ID")

router = Router()


class SupportForm(StatesGroup):
    waiting_for_user_message = State()
    waiting_for_admin_reply = State()


def cancel_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)


# --- 1. Пользователь пишет в поддержку ---
@router.message(F.text == "💬 Поддержка")
async def start_support(message: types.Message, state: FSMContext):
    if not ADMIN_ID:
        await message.answer("⚠️ Функция обратной связи временно недоступна.")
        return

    await state.set_state(SupportForm.waiting_for_user_message)
    await message.answer(
        "💬 <b>Связь с разработчиком / Поддержка</b>\n\n"
        "Опишите ваш вопрос, проблему или идею для улучшения бота одним сообщением (можно прикрепить скриншот):",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )


@router.message(SupportForm.waiting_for_user_message)
async def forward_to_admin(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        return

    await state.clear()
    user = message.from_user
    username_str = f"@{user.username}" if user.username else "без юзернейма"

    admin_header = (
        f"📩 <b>Новое обращение в поддержку!</b>\n"
        f"👤 От: <b>{user.full_name}</b> ({username_str})\n"
        f"🆔 ID: <code>{user.id}</code>\n"
        f"────────────────────"
    )

    reply_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✍️ Ответить пользователю", callback_data=f"sup_reply_{user.id}")]
    ])

    try:
        # Отправляем шапку с кнопкой ответа
        await message.bot.send_message(
            chat_id=int(ADMIN_ID),
            text=admin_header,
            parse_mode="HTML",
            reply_markup=reply_kb
        )
        # Пересылаем само сообщение пользователя (текст, фото или файл)
        await message.copy_to(chat_id=int(ADMIN_ID))

        await message.answer(
            "✅ <b>Ваше сообщение отправлено!</b>\n"
            "Администратор ответит вам прямо здесь, как только ознакомится с обращением.",
            parse_mode="HTML"
        )
    except Exception:
        await message.answer("😕 Не удалось отправить сообщение. Попробуйте позже.")


# --- 2. Администратор отвечает пользователю ---
@router.callback_query(F.data.startswith("sup_reply_"))
async def start_admin_reply(callback: types.CallbackQuery, state: FSMContext):
    if not ADMIN_ID or str(callback.from_user.id) != str(ADMIN_ID):
        await callback.answer("Доступно только администратору.", show_alert=True)
        return

    target_user_id = int(callback.data.split("_")[-1])
    await state.update_data(reply_to_user_id=target_user_id)
    await state.set_state(SupportForm.waiting_for_admin_reply)

    await callback.message.answer(
        f"✍️ Введите ваш ответ для пользователя <code>{target_user_id}</code>:",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )
    await callback.answer()


@router.message(SupportForm.waiting_for_admin_reply)
async def send_admin_reply(message: types.Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Ответ отменён.")
        return

    data = await state.get_data()
    target_user_id = data.get("reply_to_user_id")
    await state.clear()

    if not target_user_id:
        await message.answer("❌ Не удалось определить получателя.")
        return

    try:
        await message.bot.send_message(
            chat_id=target_user_id,
            text="💬 <b>Ответ от поддержки CashCompass:</b>",
            parse_mode="HTML"
        )
        await message.copy_to(chat_id=target_user_id)
        await message.answer("✅ Ваш ответ успешно доставлен пользователю!")
    except Exception:
        await message.answer("🚫 Не удалось доставить ответ (возможно, пользователь заблокировал бота).")
