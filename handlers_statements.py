import io
from aiogram import Router, F, types

import database as db
import statement_parser

router = Router()


@router.message(F.document)
async def handle_bank_statement(message: types.Message):
    doc = message.document
    file_name = (doc.file_name or "").lower()

    if not (file_name.endswith(".csv") or file_name.endswith(".pdf")):
        await message.answer(
            "📄 Я умею импортировать банковские выписки только в форматах <b>.CSV</b> или <b>.PDF</b>.",
            parse_mode="HTML"
        )
        return

    status_msg = await message.answer("⏳ Анализирую банковскую выписку, подождите...")
    file_io = io.BytesIO()
    await message.bot.download(doc, destination=file_io)
    file_bytes = file_io.getvalue()

    if file_name.endswith(".csv"):
        parsed = statement_parser.parse_csv_statement(file_bytes)
    else:
        parsed = statement_parser.parse_pdf_statement(file_bytes)

    if not parsed:
        await status_msg.edit_text(
            "😕 Не удалось найти операции в этом файле. Убедитесь, что это стандартная выписка операций из банка."
        )
        return

    added_count = 0
    skipped_count = 0
    user_id = message.from_user.id

    for item in parsed:
        is_new = await db.add_transaction_if_not_exists(
            user_id, item["type"], item["category"], item["amount"], item["date"]
        )
        if is_new:
            added_count += 1
        else:
            skipped_count += 1

    await status_msg.edit_text(
        f"✅ <b>Импорт выписки завершён!</b>\n\n"
        f"📥 Добавлено новых операций: <b>{added_count}</b>\n"
        f"⏭ Пропущено дубликатов: <b>{skipped_count}</b>\n\n"
        f"<i>Операции автоматически распределены по категориям. Проверьте «📊 Отчет и прогноз»!</i>",
        parse_mode="HTML"
    )
