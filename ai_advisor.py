import os
import aiohttp
from dotenv import load_dotenv

load_dotenv()

AI_API_KEY = os.getenv("AI_API_KEY")
AI_API_URL = os.getenv("AI_API_URL", "https://groq.com")
AI_MODEL = os.getenv("AI_MODEL", "llama-3.3-70b-versatile")


async def get_financial_advice(summary_data: dict) -> str:
    """Отправляет обезличенную финансовую сводку в LLM и возвращает персональный разбор"""
    if not AI_API_KEY:
        return (
            "⚠️ <b>ИИ-советник пока не настроен.</b>\n"
            "Добавьте <code>AI_API_KEY</code> в файл <code>.env</code> на сервере."
        )

    prompt = (
        f"Проанализируй мои личные финансы за текущий месяц (валюта — рубли) и дай 3 конкретных, дружелюбных совета:\n"
        f"• Доходы за месяц: {summary_data['income']:.0f} ₽\n"
        f"• Расходы за месяц: {summary_data['expense']:.0f} ₽\n"
        f"• Расходы в прошлом месяце: {summary_data['prev_expense']:.0f} ₽\n"
        f"• Общий лимит на месяц: {summary_data['limit']:.0f} ₽\n"
        f"• Расходы по категориям: {summary_data['categories_text']}\n"
        f"• Ежемесячные подписки: {summary_data['subs_total']:.0f} ₽\n"
        f"• Цели в копилке: {summary_data['goals_text']}\n\n"
        f"Пиши кратко, по делу, с эмодзи и без воды (максимум 1200 символов). Используй HTML-теги <b> для выделения главного."
    )

    headers = {
        "Authorization": f"Bearer {AI_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": AI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": "Ты — опытный персональный финансовый консультант. Помогаешь оптимизировать расходы и быстрее копить на цели."
            },
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.7,
        "max_tokens": 800
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(AI_API_URL, headers=headers, json=payload, timeout=25) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data["choices"][0]["message"]["content"]
                else:
                    return f"😕 Сервер ИИ временно недоступен (код ошибки: {resp.status})."
    except Exception as e:
        return f"😕 Не удалось связаться с ИИ-советником: {e}"
