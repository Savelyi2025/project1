import csv
import io
import re
from datetime import datetime
from pypdf import PdfReader

# Словарь авто-определения категорий по названию магазина/описанию
CATEGORY_KEYWORDS = {
    "Еда": ["пятерочка", "перекресток", "магнит", "вкусвилл", "лента", "ашан", "дикси", "самокат", "яндекс лавка", "продукты", "супермаркет"],
    "Кафе и рестораны": ["вкусно и точка", "kfc", "rostics", "бургер кинг", "додо", "кофе", "coffee", "кафе", "ресторан", "столовая", "пекарня"],
    "Транспорт и такси": ["яндекс такси", "uber", "ситимобил", "метро", "ржд", "аэрофлот", "победа", "транспорт", "автобус", "азс", "лукойл", "газпромнефть"],
    "Маркетплейсы": ["wildberries", "ozon", "яндекс маркет", "мегамаркет", "aliexpress", "lamoda"],
    "Здоровье": ["аптека", "горздрав", "ригла", "инвитро", "гемотест", "клиника", "стоматология", "медицина"],
    "Связь и подписки": ["мтс", "мегафон", "билайн", "tele2", "т2", "ростелеком", "яндекс плюс", "telegram", "vk", "кинопоиск"],
    "Переводы": ["перевод", "сбп", "пополнение"]
}


def detect_category(description: str) -> str:
    desc_lower = description.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(kw in desc_lower for kw in keywords):
            return category
    return "Прочее"


def parse_csv_statement(file_bytes: bytes) -> list[dict]:
    """Парсит CSV-выписку (Т-Банк, Сбер и др.)"""
    # Пробуем популярные кодировки банковских выписок
    text = None
    for enc in ("utf-8-sig", "cp1251", "utf-8"):
        try:
            text = file_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue

    if not text:
        return []

    delimiter = ";" if text.count(";") > text.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = list(reader)
    if len(rows) < 2:
        return []

    transactions = []
    for row in rows[1:]:
        if len(row) < 3:
            continue
        row_str = " ".join(row)
        # Ищем дату формата ДД.ММ.ГГГГ
        date_match = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", row_str)
        # Ищем сумму (может быть со знаком минус или плюс)
        amount_match = re.search(r"([+-]?\s?\d[\d\s]*[.,]\d{2})", row_str)

        if not date_match or not amount_match:
            continue

        day, month, year = date_match.groups()
        date_iso = f"{year}-{month}-{day} 12:00:00"

        raw_amt = amount_match.group(1).replace(" ", "").replace(",", ".")
        try:
            amt_val = float(raw_amt)
        except ValueError:
            continue

        if amt_val == 0:
            continue

        # В выписках расходы обычно отрицательные, а доходы положительные
        t_type = "income" if amt_val > 0 and "+" in raw_amt else "expense"
        if amt_val > 0 and "пополнение" in row_str.lower():
            t_type = "income"

        amount = abs(amt_val)
        category = detect_category(row_str)

        transactions.append({
            "type": t_type,
            "category": category,
            "amount": amount,
            "date": date_iso
        })

    return transactions


def parse_pdf_statement(file_bytes: bytes) -> list[dict]:
    """Парсит текстовую PDF-выписку"""
    reader = PdfReader(io.BytesIO(file_bytes))
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)

    transactions = []
    for line in full_text.splitlines():
        date_match = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", line)
        amount_match = re.search(r"([+-]?\s?\d[\d\s]*[.,]\d{2})\s*(?:₽|RUB|руб)?", line)

        if not date_match or not amount_match:
            continue

        day, month, year = date_match.groups()
        date_iso = f"{year}-{month}-{day} 12:00:00"

        raw_amt = amount_match.group(1).replace(" ", "").replace(",", ".")
        try:
            amt_val = float(raw_amt)
        except ValueError:
            continue

        if amt_val == 0:
            continue

        t_type = "income" if "+" in raw_amt or "пополнение" in line.lower() else "expense"
        transactions.append({
            "type": t_type,
            "category": detect_category(line),
            "amount": abs(amt_val),
            "date": date_iso
        })

    return transactions
