from aiogram import Router, F, types
import database as db
import ai_advisor

router = Router()


@router.message(F.text == "🧠 ИИ-советник")
async def cmd_ai_advisor(message: types.Message):
    user_id = message.from_user.id
    wait_msg = await message.answer("🧠 <i>ИИ-советник изучает ваши доходы, траты и цели... Подождите пару секунд.</i>", parse_mode="HTML")

    summary = await db.get_monthly_summary(user_id)
    prev_expense = await db.get_prev_month_expense(user_id)
    limit = await db.get_monthly_limit(user_id)
    categories = await db.get_monthly_expenses_by_category(user_id)
    subs = await db.get_subscriptions(user_id)
    goals = await db.get_goals(user_id)

    if summary["expense"] == 0 and summary["income"] == 0:
        await wait_msg.edit_text("📭 У вас пока нет операций за этот месяц для анализа. Запишите хотя бы пару трат!")
        return

    categories_text = ", ".join(f"{cat}: {amt:.0f} ₽" for cat, amt in categories) if categories else "нет расходов"
    subs_total = sum(s[2] for s in subs) if subs else 0.0
    goals_text = ", ".join(f"{g[1]} ({g[3]:.0f}/{g[2]:.0f} ₽)" for g in goals) if goals else "целей нет"

    advice_data = {
        "income": summary["income"],
        "expense": summary["expense"],
        "prev_expense": prev_expense,
        "limit": limit,
        "categories_text": categories_text,
        "subs_total": subs_total,
        "goals_text": goals_text
    }

    advice = await ai_advisor.get_financial_advice(advice_data)
    await wait_msg.edit_text(f"🧠 <b>Персональный разбор от ИИ-советника:</b>\n\n{advice}", parse_mode="HTML")
