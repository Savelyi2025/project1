import aiohttp

CRYPTO_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "TON": "the-open-network",
    "SOL": "solana",
    "USDT": "tether"
}


async def get_cbr_rates() -> dict[str, float]:
    """Получает актуальные курсы USD, EUR, CNY в рублях от ЦБ РФ"""
    url = "https://cbr-xml-daily.ru"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=10) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    valute = data.get("Valute", {})
                    return {
                        "USD": float(valute.get("USD", {}).get("Value", 0)),
                        "EUR": float(valute.get("EUR", {}).get("Value", 0)),
                        "CNY": float(valute.get("CNY", {}).get("Value", 0)),
                    }
    except Exception:
        pass
    return {"USD": 0.0, "EUR": 0.0, "CNY": 0.0}


async def get_crypto_prices_rub() -> dict[str, float]:
    """Получает актуальные цены популярных криптовалют сразу в рублях"""
    ids_str = ",".join(CRYPTO_IDS.values())
    url = f"https://coingecko.com{ids_str}&vs_currencies=rub"
    prices = {}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=10) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    for ticker, cg_id in CRYPTO_IDS.items():
                        val = data.get(cg_id, {}).get("rub")
                        if val:
                            prices[ticker] = float(val)
    except Exception:
        pass
    return prices


async def get_all_current_prices() -> dict[str, float]:
    """Объединяет курсы валют и криптовалют в один словарь {ТИКЕР: цена_в_рублях}"""
    rates = await get_cbr_rates()
    crypto = await get_crypto_prices_rub()
    rates.update(crypto)
    return rates
