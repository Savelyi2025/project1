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
        try:
            await db.execute("ALTER TABLE transactions ADD COLUMN is_deleted INTEGER DEFAULT 0")
        except Exception:
            pass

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
        await db.execute("""
            CREATE TABLE IF NOT EXISTS families (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invite_code TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS family_members (
                user_id INTEGER PRIMARY KEY,
                family_id INTEGER NOT NULL,
                member_name TEXT NOT NULL,
                FOREIGN KEY (family_id) REFERENCES families (id) ON DELETE CASCADE
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS family_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                member_name TEXT NOT NULL,
                type TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (family_id) REFERENCES families (id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS investments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                ticker TEXT NOT NULL,
                quantity REAL NOT NULL CHECK (quantity > 0),
                buy_price_rub REAL NOT NULL CHECK (buy_price_rub >= 0),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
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
                WHERE user_id = ? AND is_deleted = 0 AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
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
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT SUM(amount) 
                FROM transactions 
                WHERE user_id = ? AND is_deleted = 0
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
                WHERE user_id = ? AND is_deleted = 0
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
                WHERE user_id = ? AND is_deleted = 0
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, limit)
        ) as cursor:
            return await cursor.fetchall()


async def delete_transaction_by_id(user_id: int, trans_id: int) -> bool:
    """Помечает транзакцию как удалённую, исключая её из всех отчётов и баланса"""
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "UPDATE transactions SET is_deleted = 1 WHERE id = ? AND user_id = ? AND is_deleted = 0",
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
                WHERE user_id = ? AND is_deleted = 0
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
                "SELECT type, SUM(amount) FROM transactions WHERE user_id = ? AND is_deleted = 0 GROUP BY type",
                (user_id,)
        ) as cursor:
            rows = await cursor.fetchall()
            totals = {'income': 0.0, 'expense': 0.0}
            for t_type, total in rows:
                totals[t_type] = total
            return totals['income'] - totals['expense']


async def search_transactions(user_id: int, query: str, limit: int = 20):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.create_function("LOWER", 1, lambda s: s.lower() if s else s)
        pattern = f"%{query.lower()}%"
        async with db.execute(
                """
                SELECT id, type, category, amount, strftime('%d.%m.%Y %H:%M', created_at)
                FROM transactions
                WHERE user_id = ? AND is_deleted = 0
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


async def add_transaction_if_not_exists(user_id: int, trans_type: str, category: str, amount: float,
                                        date_str: str) -> bool:
    """Добавляет операцию из выписки, только если такой записи ещё нет в этот день"""
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT id FROM transactions 
                WHERE user_id = ? AND type = ? AND category = ? AND ABS(amount - ?) < 0.01
                  AND strftime('%Y-%m-%d', created_at) = ?
                """,
                (user_id, trans_type, category, amount, date_str[:10])
        ) as cursor:
            if await cursor.fetchone():
                return False

        await db.execute(
            "INSERT INTO transactions (user_id, type, category, amount, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, trans_type, category, amount, date_str)
        )
        await db.commit()
        return True


# --- СЕМЕЙНЫЙ / ОБЩИЙ БЮДЖЕТ ---
async def create_family(user_id: int, member_name: str, family_name: str, invite_code: str):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "INSERT INTO families (invite_code, name) VALUES (?, ?)",
            (invite_code, family_name)
        )
        family_id = cursor.lastrowid
        await db.execute(
            "INSERT OR REPLACE INTO family_members (user_id, family_id, member_name) VALUES (?, ?, ?)",
            (user_id, family_id, member_name)
        )
        await db.commit()
        return family_id


async def join_family_by_code(user_id: int, member_name: str, invite_code: str) -> str | None:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT id, name FROM families WHERE invite_code = ?",
                (invite_code.upper(),)
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                return None
            family_id, family_name = row

        await db.execute(
            "INSERT OR REPLACE INTO family_members (user_id, family_id, member_name) VALUES (?, ?, ?)",
            (user_id, family_id, member_name)
        )
        await db.commit()
        return family_name


async def get_user_family(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                """
                SELECT f.id, f.name, f.invite_code, fm.member_name
                FROM family_members fm
                JOIN families f ON f.id = fm.family_id
                WHERE fm.user_id = ?
                """,
                (user_id,)
        ) as cursor:
            return await cursor.fetchone()


async def leave_family(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("DELETE FROM family_members WHERE user_id = ?", (user_id,))
        await db.commit()


async def add_family_transaction(family_id: int, user_id: int, member_name: str, trans_type: str, category: str,
                                 amount: float):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            """
            INSERT INTO family_transactions (family_id, user_id, member_name, type, category, amount)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (family_id, user_id, member_name, trans_type, category, amount)
        )
        await db.commit()


async def get_family_summary_and_recent(family_id: int, limit: int = 8):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT type, SUM(amount) FROM family_transactions WHERE family_id = ? GROUP BY type",
                (family_id,)
        ) as cursor:
            rows = await cursor.fetchall()
            totals = {'income': 0.0, 'expense': 0.0}
            for t_type, total in rows:
                totals[t_type] = total

        async with db.execute(
                """
                SELECT member_name, type, category, amount, strftime('%d.%m %H:%M', created_at)
                FROM family_transactions
                WHERE family_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (family_id, limit)
        ) as cursor:
            recent = await cursor.fetchall()

        return totals, recent


# --- ИНВЕСТИЦИИ И КРИПТОПОРТФЕЛЬ ---
async def add_investment(user_id: int, ticker: str, quantity: float, buy_price_rub: float):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "INSERT INTO investments (user_id, ticker, quantity, buy_price_rub) VALUES (?, ?, ?, ?)",
            (user_id, ticker.upper(), quantity, buy_price_rub)
        )
        await db.commit()


async def get_investments(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
                "SELECT id, ticker, quantity, buy_price_rub FROM investments WHERE user_id = ? ORDER BY id DESC",
                (user_id,)
        ) as cursor:
            return await cursor.fetchall()


async def delete_investment(user_id: int, inv_id: int) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "DELETE FROM investments WHERE id = ? AND user_id = ?",
            (inv_id, user_id)
        )
        await db.commit()
        return cursor.rowcount > 0
