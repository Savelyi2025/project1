import os
import asyncpg
from dotenv import load_dotenv

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")


async def init_db():
    """Создает пул соединений и таблицы в PostgreSQL при запуске бота"""
    global pool
    pool = await asyncpg.create_pool(dsn=DATABASE_URL, min_size=1, max_size=10)

    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id BIGINT PRIMARY KEY,
                username VARCHAR(255),
                monthly_limit DOUBLE PRECISION DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS goals (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                title VARCHAR(150) NOT NULL,
                target_amount DOUBLE PRECISION NOT NULL CHECK (target_amount > 0),
                current_amount DOUBLE PRECISION DEFAULT 0 CHECK (current_amount >= 0),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
                   CREATE TABLE IF NOT EXISTS subscriptions (
                       id SERIAL PRIMARY KEY,
                       user_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                       title VARCHAR(150) NOT NULL,
                       amount DOUBLE PRECISION NOT NULL CHECK (amount > 0),
                       pay_day INTEGER NOT NULL CHECK (pay_day BETWEEN 1 AND 31),
                       last_reminded VARCHAR(20) DEFAULT ''
                   )
               """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS families (
                id SERIAL PRIMARY KEY,
                name VARCHAR(150) NOT NULL,
                invite_code VARCHAR(50) UNIQUE NOT NULL,
                owner_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS family_members (
                family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
                user_id BIGINT PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS families (
                id SERIAL PRIMARY KEY,
                name VARCHAR(150) NOT NULL,
                invite_code VARCHAR(50) UNIQUE NOT NULL,
                owner_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS family_members (
                family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
                user_id BIGINT PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
                member_name VARCHAR(150) NOT NULL,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            ALTER TABLE family_members
            ADD COLUMN IF NOT EXISTS member_name VARCHAR(150) NOT NULL DEFAULT 'Участник'
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS family_transactions (
                id SERIAL PRIMARY KEY,
                family_id INTEGER NOT NULL REFERENCES families(id) ON DELETE CASCADE,
                user_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                member_name VARCHAR(150) NOT NULL,
                type VARCHAR(10) NOT NULL CHECK (type IN ('income', 'expense')),
                category VARCHAR(100) NOT NULL,
                amount DOUBLE PRECISION NOT NULL CHECK (amount > 0),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS investments (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
                ticker VARCHAR(20) NOT NULL,
                quantity DOUBLE PRECISION NOT NULL CHECK (quantity > 0),
                buy_price DOUBLE PRECISION NOT NULL CHECK (buy_price >= 0),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


async def close_db():
    """Аккуратно закрывает пул соединений при остановке бота"""
    global pool
    if pool:
        await pool.close()


async def add_user(telegram_id: int, username: str | None):
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO users (telegram_id, username)
            VALUES ($1, $2)
            ON CONFLICT (telegram_id) DO NOTHING
            """,
            telegram_id, username
        )


async def set_monthly_limit(user_id: int, limit: float):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET monthly_limit = $1 WHERE telegram_id = $2",
            limit, user_id
        )


async def get_monthly_limit(user_id: int) -> float:
    async with pool.acquire() as conn:
        val = await conn.fetchval(
            "SELECT monthly_limit FROM users WHERE telegram_id = $1",
            user_id
        )
        return float(val) if val is not None else 0.0


async def add_transaction(user_id: int, trans_type: str, category: str, amount: float):
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO transactions (user_id, type, category, amount)
            VALUES ($1, $2, $3, $4)
            """,
            user_id, trans_type, category, amount
        )


async def get_total_balance(user_id: int) -> float:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT type, SUM(amount) as total FROM transactions WHERE user_id = $1 GROUP BY type",
            user_id
        )
        totals = {"income": 0.0, "expense": 0.0}
        for record in rows:
            totals[record["type"]] = float(record["total"])
        return totals["income"] - totals["expense"]


async def get_monthly_summary(user_id: int) -> dict[str, float]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT type, SUM(amount) as total
            FROM transactions
            WHERE user_id = $1
              AND DATE_TRUNC('month', created_at) = DATE_TRUNC('month', CURRENT_TIMESTAMP)
            GROUP BY type
            """,
            user_id
        )
        summary = {"income": 0.0, "expense": 0.0}
        for record in rows:
            summary[record["type"]] = float(record["total"])
        return summary


async def get_monthly_expenses_by_category(user_id: int) -> list[tuple[str, float]]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT category, SUM(amount) as total
            FROM transactions
            WHERE user_id = $1
              AND type = 'expense'
              AND DATE_TRUNC('month', created_at) = DATE_TRUNC('month', CURRENT_TIMESTAMP)
            GROUP BY category
            ORDER BY total DESC
            """,
            user_id
        )
        return [(record["category"], float(record["total"])) for record in rows]


async def get_recent_transactions(user_id: int, limit: int = 5):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, type, category, amount, TO_CHAR(created_at, 'DD.MM HH24:MI') as date_str
            FROM transactions
            WHERE user_id = $1
            ORDER BY id DESC
            LIMIT $2
            """,
            user_id, limit
        )
        return [
            (record["id"], record["type"], record["category"], float(record["amount"]), record["date_str"])
            for record in rows
        ]


async def delete_transaction_by_id(user_id: int, trans_id: int) -> bool:
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM transactions WHERE id = $1 AND user_id = $2",
            trans_id, user_id
        )
        return result == "DELETE 1"


async def get_all_transactions(user_id: int):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS') as dt, type, category, amount
            FROM transactions
            WHERE user_id = $1
              AND DATE_TRUNC('month', created_at) = DATE_TRUNC('month', CURRENT_TIMESTAMP)
            ORDER BY created_at DESC
            """,
            user_id
        )
        return [
            (record["id"], record["dt"], record["type"], record["category"], float(record["amount"]))
            for record in rows
        ]


async def get_all_users() -> list[int]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT telegram_id FROM users")
        return [int(record["telegram_id"]) for record in rows]


async def add_goal(user_id: int, title: str, target_amount: float):
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO goals (user_id, title, target_amount) VALUES ($1, $2, $3)",
            user_id, title, target_amount
        )


async def get_goals(user_id: int):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, title, target_amount, current_amount
            FROM goals
            WHERE user_id = $1
            ORDER BY id ASC
            """,
            user_id
        )
        return [
            (r["id"], r["title"], float(r["target_amount"]), float(r["current_amount"]))
            for r in rows
        ]


async def deposit_goal(user_id: int, goal_id: int, amount: float) -> bool:
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE goals
            SET current_amount = current_amount + $1
            WHERE id = $2 AND user_id = $3
            """,
            amount, goal_id, user_id
        )
        return result == "UPDATE 1"


async def delete_goal(user_id: int, goal_id: int) -> bool:
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM goals WHERE id = $1 AND user_id = $2",
            goal_id, user_id
        )
        return result == "DELETE 1"


async def add_subscription(user_id: int, title: str, amount: float, pay_day: int):
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO subscriptions (user_id, title, amount, pay_day)
            VALUES ($1, $2, $3, $4)
            """,
            user_id, title, amount, pay_day
        )


async def get_subscriptions(user_id: int):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, title, amount, pay_day
            FROM subscriptions
            WHERE user_id = $1
            ORDER BY pay_day ASC
            """,
            user_id
        )
        return [
            (r["id"], r["title"], float(r["amount"]), int(r["pay_day"]))
            for r in rows
        ]


async def delete_subscription(user_id: int, sub_id: int) -> bool:
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM subscriptions WHERE id = $1 AND user_id = $2",
            sub_id, user_id
        )
        return result == "DELETE 1"


async def get_due_subscriptions(pay_day: int, today_str: str):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, user_id, title, amount
            FROM subscriptions
            WHERE pay_day = $1 AND (last_reminded IS NULL OR last_reminded != $2)
            """,
            pay_day, today_str
        )
        return [
            (r["id"], int(r["user_id"]), r["title"], float(r["amount"]))
            for r in rows
        ]


async def mark_subscription_reminded(sub_id: int, today_str: str):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE subscriptions SET last_reminded = $1 WHERE id = $2",
            today_str, sub_id
        )


# --- Функция умного поиска (?слово) ---
async def search_transactions(user_id: int, query: str):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT type, category, amount, TO_CHAR(created_at, 'DD.MM.YYYY') as dt
            FROM transactions
            WHERE user_id = $1 AND LOWER(category) LIKE LOWER($2)
            ORDER BY id DESC
            LIMIT 15
            """,
            user_id, f"%{query}%"
        )
        return [
            (r["type"], r["category"], float(r["amount"]), r["dt"])
            for r in rows
        ]


async def get_prev_month_expense(user_id: int) -> float:
    """Возвращает общую сумму расходов за прошлый календарный месяц"""
    async with pool.acquire() as conn:
        val = await conn.fetchval(
            """
            SELECT SUM(amount)
            FROM transactions
            WHERE user_id = $1
              AND type = 'expense'
              AND DATE_TRUNC('month', created_at) = DATE_TRUNC('month', CURRENT_TIMESTAMP - INTERVAL '1 month')
            """,
            user_id
        )
        return float(val) if val is not None else 0.0


async def get_all_subscriptions_for_reminders():
    """Возвращает все подписки для фоновой проверки напоминаний"""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, user_id, title, amount, pay_day, COALESCE(last_reminded, '') as last_reminded
            FROM subscriptions
            """
        )
        return [
            (
                r["id"],
                int(r["user_id"]),
                r["title"],
                float(r["amount"]),
                int(r["pay_day"]),
                r["last_reminded"]
            )
            for r in rows
        ]


# --- Функции Семейного бюджета (PostgreSQL) ---
async def get_user_family(user_id: int):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT f.id, f.name, f.invite_code, fm.member_name
            FROM family_members fm
            JOIN families f ON fm.family_id = f.id
            WHERE fm.user_id = $1
            """,
            user_id
        )
        if not row:
            return None
        return (row["id"], row["name"], row["invite_code"], row["member_name"])


async def create_family(user_id: int, member_name: str, family_name: str, invite_code: str):
    async with pool.acquire() as conn:
        async with conn.transaction():
            fam_id = await conn.fetchval(
                """
                INSERT INTO families (name, invite_code, owner_id)
                VALUES ($1, $2, $3)
                RETURNING id
                """,
                family_name, invite_code, user_id
            )
            await conn.execute(
                """
                INSERT INTO family_members (family_id, user_id, member_name)
                VALUES ($1, $2, $3)
                ON CONFLICT (user_id) DO UPDATE SET family_id = $1, member_name = $3
                """,
                fam_id, user_id, member_name
            )


async def join_family_by_code(user_id: int, member_name: str, invite_code: str) -> str | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, name FROM families WHERE invite_code = $1",
            invite_code
        )
        if not row:
            return None
        await conn.execute(
            """
            INSERT INTO family_members (family_id, user_id, member_name)
            VALUES ($1, $2, $3)
            ON CONFLICT (user_id) DO UPDATE SET family_id = $1, member_name = $3
            """,
            row["id"], user_id, member_name
        )
        return row["name"]


async def add_family_transaction(family_id: int, user_id: int, member_name: str, trans_type: str, category: str,
                                 amount: float):
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO family_transactions (family_id, user_id, member_name, type, category, amount)
            VALUES ($1, $2, $3, $4, $5, $6)
            """,
            family_id, user_id, member_name, trans_type, category, amount
        )


async def get_family_summary_and_recent(family_id: int):
    async with pool.acquire() as conn:
        sum_rows = await conn.fetch(
            "SELECT type, SUM(amount) as total FROM family_transactions WHERE family_id = $1 GROUP BY type",
            family_id
        )
        totals = {"income": 0.0, "expense": 0.0}
        for r in sum_rows:
            totals[r["type"]] = float(r["total"])

        rec_rows = await conn.fetch(
            """
            SELECT member_name, type, category, amount, TO_CHAR(created_at, 'DD.MM HH24:MI') as dt
            FROM family_transactions
            WHERE family_id = $1
            ORDER BY id DESC
            LIMIT 5
            """,
            family_id
        )
        recent = [
            (r["member_name"], r["type"], r["category"], float(r["amount"]), r["dt"])
            for r in rec_rows
        ]
        return totals, recent


async def leave_family(user_id: int):
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM family_members WHERE user_id = $1", user_id)


# --- Функции Инвестиционного портфеля (PostgreSQL) ---
async def add_investment(user_id: int, ticker: str, quantity: float, buy_price: float):
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO investments (user_id, ticker, quantity, buy_price)
            VALUES ($1, $2, $3, $4)
            """,
            user_id, ticker, quantity, buy_price
        )


async def get_investments(user_id: int):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, ticker, quantity, buy_price FROM investments WHERE user_id = $1 ORDER BY id ASC",
            user_id
        )
        return [
            (r["id"], r["ticker"], float(r["quantity"]), float(r["buy_price"]))
            for r in rows
        ]


async def delete_investment(user_id: int, inv_id: int) -> bool:
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM investments WHERE id = $1 AND user_id = $2",
            inv_id, user_id
        )
        return result == "DELETE 1"


# --- Функция импорта выписок без дубликатов (PostgreSQL) ---
async def add_transaction_if_not_exists(user_id: int, trans_type: str, category: str, amount: float,
                                        date_str: str) -> bool:
    async with pool.acquire() as conn:
        exists = await conn.fetchval(
            """
            SELECT 1 FROM transactions
            WHERE user_id = $1 AND type = $2 AND category = $3
              AND ABS(amount - $4) < 0.01
              AND TO_CHAR(created_at, 'YYYY-MM-DD') = SUBSTRING($5 FROM 1 FOR 10)
            """,
            user_id, trans_type, category, amount, date_str
        )
        if exists:
            return False

        await conn.execute(
            """
            INSERT INTO transactions (user_id, type, category, amount, created_at)
            VALUES ($1, $2, $3, $4, TO_TIMESTAMP($5, 'YYYY-MM-DD HH24:MI:SS'))
            """,
            user_id, trans_type, category, amount, date_str
        )
        return True
