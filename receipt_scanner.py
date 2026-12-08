import re
from urllib.parse import parse_qs
import aiohttp
import cv2
import numpy as np

# Бесплатный публичный ключ для тестового OCR API (или можно получить свой бесплатный на ocr.space)
OCR_API_KEY = "helloworld"

CATEGORY_KEYWORDS = {
    "Еда": ["пятерочка", "магнит", "перекресток", "лента", "вкусвилл", "ашан", "дикси", "кафе", "кофе", "бургер",
            "пицц", "продукты", "столовая", "пекарня"],
    "Транспорт": ["такси", "яндекс go", "uber", "метро", "автобус", "ржд", "аэрофлот", "бензин", "азс", "лукойл",
                  "газпромнефть", "парковка", "самокат"],
    "Учеба": ["книг", "литрес", "читай-город", "канцтовар", "тетрад", "курс", "универ", "обучен", "печать", "ксерокс"],
    "Развлечения": ["кино", "театр", "концерт", "steam", "игр", "подписк", "яндекс плюс", "музык", "озон",
                    "wildberries", "wb"]
}


def detect_category(text: str) -> str:
    """Определяет категорию траты по ключевым словам в тексте"""
    text_lower = text.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(word in text_lower for word in keywords):
            return category
    return "Другое"


def extract_amount_from_text(text: str) -> float | None:
    """Ищет итоговую сумму в распознанном тексте чека или скриншота"""
    lines = text.splitlines()

    # 1. Ищем строки со словами "Итого", "Сумма", "К оплате", "Оплачено"
    for line in lines:
        if any(kw in line.lower() for kw in ["итог", "сумм", "оплат", "всего"]):
            matches = re.findall(r"(\d+(?:[.,]\d{1,2})?)", line.replace(" ", ""))
            if matches:
                try:
                    val = float(matches[-1].replace(",", "."))
                    if 1.0 <= val <= 1_000_000:
                        return val
                except ValueError:
                    pass

    # 2. Ищем числа со знаком ₽ или руб
    rub_matches = re.findall(r"(\d+(?:[.,]\d{1,2})?)\s*(?:₽|руб|р\.)", text.lower())
    if rub_matches:
        vals = [float(m.replace(",", ".")) for m in rub_matches]
        return max(vals)

    # 3. Запасной вариант: самое большое число с копейками
    decimal_matches = re.findall(r"\b(\d+[.,]\d{2})\b", text)
    if decimal_matches:
        vals = [float(m.replace(",", ".")) for m in decimal_matches if float(m.replace(",", ".")) < 1_000_000]
        if vals:
            return max(vals)

    return None


async def recognize_text_via_api(image_bytes: bytes) -> str:
    """Асинхронно распознает русский текст с картинки через облачный OCR API"""
    url = "https://ocr.space"
    data = aiohttp.FormData()
    data.add_field("apikey", OCR_API_KEY)
    data.add_field("language", "rus")
    data.add_field("isOverlayRequired", "false")
    data.add_field("file", image_bytes, filename="receipt.jpg", content_type="image/jpeg")

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, data=data, timeout=15) as resp:
                if resp.status == 200:
                    result = await resp.json()
                    parsed_results = result.get("ParsedResults")
                    if parsed_results:
                        return parsed_results[0].get("ParsedText", "")
    except Exception:
        pass
    return ""


async def parse_receipt_image(image_bytes: bytes) -> dict:
    """
    Комбинированный сканер чека:
    Шаг 1: Локально считывает QR-код через OpenCV (без накладных расходов).
    Шаг 2: Если QR-кода нет — распознает текст через асинхронный OCR API.
    """
    np_arr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img is None:
        return {"success": False}

    # --- ПОПЫТКА 1: Поиск QR-кода ---
    qr_detector = cv2.QRCodeDetector()
    qr_data, _, _ = qr_detector.detectAndDecode(img)

    if qr_data and "s=" in qr_data:
        parsed = parse_qs(qr_data)
        s_list = parsed.get("s")
        if s_list:
            try:
                amount = float(s_list[0])
                # Дополнительно запрашиваем текст чека, чтобы угадать магазин/категорию
                full_text = await recognize_text_via_api(image_bytes)
                category = detect_category(full_text)
                return {
                    "success": True,
                    "method": "QR-код ФНС",
                    "amount": amount,
                    "category": category
                }
            except ValueError:
                pass

    # --- ПОПЫТКА 2: Распознавание текста через облачный OCR API ---
    full_text = await recognize_text_via_api(image_bytes)
    if not full_text:
        return {"success": False}

    amount = extract_amount_from_text(full_text)
    if amount and amount > 0:
        category = detect_category(full_text)
        return {
            "success": True,
            "method": "Облачный OCR (по тексту)",
            "amount": amount,
            "category": category
        }

    return {"success": False}
