import os
import aiosqlite

DB_NAME = os.getenv("DB_PATH", "finance.db")


async def init_db():
    """Создает таблицы при запуске бота"""
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("PRAGMA foreign_keys = ON;")

        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                monthly_limit REAL DEFAULT 0
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (telegram_id) ON DELETE CASCADE
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                target_amount REAL NOT NULL CHECK (target_amount > 0),
                current_amount REAL DEFAULT 0 CHECK (current_amount >= 0),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (telegram_id) ON DELETE CASCADE
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount > 0),
                pay_day INTEGER NOT NULL CHECK (pay_day BETWEEN 1 AND 31),
                last_reminded TEXT DEFAULT '',
                FOREIGN KEY (user_id) REFERENCES users (telegram_id) ON DELETE CASCADE
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS category_limits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                limit_amount REAL NOT NULL CHECK (limit_amount > 0),
                UNIQUE(user_id, category),
                FOREIGN KEY (user_id) REFERENCES users (telegram_id) ON DELETE CASCADE
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS recurring_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount > 0),
                day_of_month INTEGER NOT NULL CHECK (day_of_month BETWEEN 1 AND 31),
                last_executed TEXT DEFAULT '',
                FOREIGN KEY (user_id) REFERENCES users (telegram_id) ON DELETE CASCADE
            )
        """)

        await db.commit()


async def add_user(telegram_id: int, username: str):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (telegram_id, username) VALUES (?, ?)",
            (telegram_id, username)
        )
        await db.commit()


async def set_monthly_limit(user_id: int, limit: float):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "UPDATE users SET monthly_limit = ? WHERE telegram_id = ?",
            (limit, user_id)
        )
        await db.commit()


async def get_monthly_limit(user_id: int) -> float:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT monthly_limit FROM users WHERE telegram_id = ?",
                (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return float(row[0]) if row and row[0] is not None else 0.0


async def add_transaction(user_id: int, trans_type: str, category: str, amount: float):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "INSERT INTO transactions (user_id, type, category, amount) VALUES (?, ?, ?, ?)",
            (user_id, trans_type, category, amount)
        )
        await db.commit()


async def get_monthly_summary(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT type, SUM(amount) 
                FROM transactions 
                WHERE user_id = ? AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
                GROUP BY type
                """,
                (user_id,)
        ) as cursor:
            rows = await cursor.fetchall()
            summary = {'income': 0.0, 'expense': 0.0}
            for t_type, total in rows:
                summary[t_type] = total
            return summary


async def get_prev_month_expense(user_id: int) -> float:
    """Возвращает сумму расходов за прошлый календарный месяц"""
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT SUM(amount) 
                FROM transactions 
                WHERE user_id = ? 
                  AND type = 'expense'
                  AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now', 'start of month', '-1 day')
                """,
                (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return float(row[0]) if row and row[0] is not None else 0.0


async def get_monthly_expenses_by_category(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT category, SUM(amount) as total 
                FROM transactions 
                WHERE user_id = ? 
                  AND type = 'expense' 
                  AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
                GROUP BY category 
                ORDER BY total DESC
                """,
                (user_id,)
        ) as cursor:
            return await cursor.fetchall()


async def get_recent_transactions(user_id: int, limit: int = 5):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT id, type, category, amount, strftime('%d.%m %H:%M', created_at)
                FROM transactions
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, limit)
        ) as cursor:
            return await cursor.fetchall()


async def delete_transaction_by_id(user_id: int, trans_id: int) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "DELETE FROM transactions WHERE id = ? AND user_id = ?",
            (trans_id, user_id)
        )
        await db.commit()
        return cursor.rowcount > 0


async def get_all_transactions(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT id, created_at, type, category, amount
                FROM transactions
                WHERE user_id = ? 
                  AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
                ORDER BY created_at DESC
                """,
                (user_id,)
        ) as cursor:
            return await cursor.fetchall()


async def get_all_users() -> list[int]:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT telegram_id FROM users") as cursor:
            rows = await cursor.fetchall()
            return [uid for (uid,) in rows]


async def get_total_balance(user_id: int) -> float:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT type, SUM(amount) FROM transactions WHERE user_id = ? GROUP BY type",
                (user_id,)
        ) as cursor:
            rows = await cursor.fetchall()
            totals = {'income': 0.0, 'expense': 0.0}
            for t_type, total in rows:
                totals[t_type] = total
            return totals['income'] - totals['expense']


# --- ПОИСК ---
async def search_transactions(user_id: int, query: str, limit: int = 20):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.create_function("LOWER", 1, lambda s: s.lower() if s else s)
        pattern = f"%{query.lower()}%"
        async with db.execute(
                """
                SELECT id, type, category, amount, strftime('%d.%m.%Y %H:%M', created_at)
                FROM transactions
                WHERE user_id = ? 
                  AND (LOWER(category) LIKE ? OR CAST(amount AS TEXT) LIKE ? OR strftime('%d.%m.%Y', created_at) LIKE ?)
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (user_id, pattern, pattern, pattern, limit)
        ) as cursor:
            return await cursor.fetchall()


# --- КОПИЛКА ---
async def add_goal(user_id: int, title: str, target_amount: float):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "INSERT INTO goals (user_id, title, target_amount) VALUES (?, ?, ?)",
            (user_id, title, target_amount)
        )
        await db.commit()


async def get_goals(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT id, title, target_amount, current_amount FROM goals WHERE user_id = ? ORDER BY id DESC",
                (user_id,)
        ) as cursor:
            return await cursor.fetchall()


async def get_goal_by_id(user_id: int, goal_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT title, target_amount, current_amount FROM goals WHERE id = ? AND user_id = ?",
                (goal_id, user_id)
        ) as cursor:
            return await cursor.fetchone()


async def top_up_goal(user_id: int, goal_id: int, amount: float) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "UPDATE goals SET current_amount = current_amount + ? WHERE id = ? AND user_id = ?",
            (amount, goal_id, user_id)
        )
        await db.commit()
        return cursor.rowcount > 0


async def withdraw_from_goal(user_id: int, goal_id: int, amount: float) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "UPDATE goals SET current_amount = current_amount - ? WHERE id = ? AND user_id = ? AND current_amount >= ?",
            (amount, goal_id, user_id, amount)
        )
        await db.commit()
        return cursor.rowcount > 0


async def delete_goal(user_id: int, goal_id: int) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "DELETE FROM goals WHERE id = ? AND user_id = ?",
            (goal_id, user_id)
        )
        await db.commit()
        return cursor.rowcount > 0

    # --- ПОДПИСКИ ---


async def add_subscription(user_id: int, title: str, amount: float, pay_day: int):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "INSERT INTO subscriptions (user_id, title, amount, pay_day) VALUES (?, ?, ?, ?)",
            (user_id, title, amount, pay_day)
        )
        await db.commit()


async def get_subscriptions(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT id, title, amount, pay_day, last_reminded FROM subscriptions WHERE user_id = ? ORDER BY pay_day ASC",
                (user_id,)
        ) as cursor:
            return await cursor.fetchall()


async def get_subscription_by_id(user_id: int, sub_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT title, amount FROM subscriptions WHERE id = ? AND user_id = ?",
                (sub_id, user_id)
        ) as cursor:
            return await cursor.fetchone()


async def delete_subscription(user_id: int, sub_id: int) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "DELETE FROM subscriptions WHERE id = ? AND user_id = ?",
            (sub_id, user_id)
        )
        await db.commit()
        return cursor.rowcount > 0


async def update_subscription_reminded(sub_id: int, date_str: str):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "UPDATE subscriptions SET last_reminded = ? WHERE id = ?",
            (date_str, sub_id)
        )
        await db.commit()


async def get_all_subscriptions_for_reminders():
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT id, user_id, title, amount, pay_day, last_reminded FROM subscriptions"
        ) as cursor:
            return await cursor.fetchall()

    # --- КАТЕГОРИЙНЫЕ ЛИМИТЫ ---


async def set_category_limit(user_id: int, category: str, limit_amount: float):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            """
            INSERT INTO category_limits (user_id, category, limit_amount)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, category) DO UPDATE SET limit_amount = excluded.limit_amount
            """,
            (user_id, category, limit_amount)
        )
        await db.commit()


async def get_category_limits(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT id, category, limit_amount FROM category_limits WHERE user_id = ? ORDER BY category ASC",
                (user_id,)
        ) as cursor:
            return await cursor.fetchall()


async def get_category_limit_and_spent(user_id: int, category: str):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.create_function("LOWER", 1, lambda s: s.lower() if s else s)
        async with db.execute(
                "SELECT limit_amount FROM category_limits WHERE user_id = ? AND LOWER(category) = ?",
                (user_id, category.lower())
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None, 0.0
            limit_amt = float(row[0])

        async with db.execute(
                """
                SELECT SUM(amount) FROM transactions 
                WHERE user_id = ? AND type = 'expense' AND LOWER(category) = ?
                  AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
                """,
                (user_id, category.lower())
        ) as cursor:
            spent_row = await cursor.fetchone()
            spent = float(spent_row[0]) if spent_row and spent_row[0] is not None else 0.0
            return limit_amt, spent


async def delete_category_limit(user_id: int, limit_id: int) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "DELETE FROM category_limits WHERE id = ? AND user_id = ?",
            (limit_id, user_id)
        )
        await db.commit()
        return cursor.rowcount > 0

    # --- АВТО-ОПЕРАЦИИ (РЕГУЛЯРНЫЕ ДОХОДЫ/РАСХОДЫ) ---


async def add_recurring_transaction(user_id: int, trans_type: str, category: str, amount: float, day_of_month: int):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            """
            INSERT INTO recurring_transactions (user_id, type, category, amount, day_of_month)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, trans_type, category, amount, day_of_month)
        )
        await db.commit()


async def get_recurring_transactions(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT id, type, category, amount, day_of_month 
                FROM recurring_transactions WHERE user_id = ? ORDER BY day_of_month ASC
                """,
                (user_id,)
        ) as cursor:
            return await cursor.fetchall()


async def delete_recurring_transaction(user_id: int, rec_id: int) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "DELETE FROM recurring_transactions WHERE id = ? AND user_id = ?",
            (rec_id, user_id)
        )
        await db.commit()
        return cursor.rowcount > 0


async def get_all_recurring_for_worker():
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT id, user_id, type, category, amount, day_of_month, last_executed FROM recurring_transactions"
        ) as cursor:
            return await cursor.fetchall()


async def update_recurring_executed(rec_id: int, month_str: str):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "UPDATE recurring_transactions SET last_executed = ? WHERE id = ?",
            (month_str, rec_id)
        )
        await db.commit()
