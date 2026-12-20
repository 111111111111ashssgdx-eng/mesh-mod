import sqlite3

from contextlib import contextmanager
from datetime import date, datetime, timedelta

from aurum.config import DATABASE


class Database:

    def __init__(self, path=DATABASE):

        self.path = str(path)

        with self.connect() as db:

            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (
                    name TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    day TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    room TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS homework (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subject TEXT NOT NULL,
                    description TEXT NOT NULL,
                    deadline TEXT NOT NULL,
                    completed INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    fire_time TEXT NOT NULL,
                    fired INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS lesson_day_index
                ON lessons(day);

                CREATE INDEX IF NOT EXISTS reminder_index
                ON reminders(fire_time);
            """)

    @contextmanager
    def connect(self):

        db = sqlite3.connect(
            self.path,
            timeout=10,
        )

        db.row_factory = sqlite3.Row

        try:
            with db:
                yield db
        finally:
            db.close()

    def execute(self, sql, params=()):

        with self.connect() as db:
            cursor = db.execute(sql, params)
            return cursor.lastrowid

    def query(self, sql, params=()):

        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    sql,
                    params,
                ).fetchall()
            ]

    def get_setting(self, name, default=""):

        result = self.query(
            "SELECT value FROM settings WHERE name = ?",
            (name,),
        )

        if not result:
            return default

        return result[0]["value"]

    def set_setting(self, name, value):

        self.execute(
            """
            INSERT OR REPLACE INTO settings
            (name, value)
            VALUES (?, ?)
            """,
            (name, str(value)),
        )

    def add_lesson(
        self,
        day,
        subject,
        start,
        end,
        room,
    ):

        subject = subject.strip()

        if not subject:
            raise ValueError(
                "Введите название предмета."
            )

        try:
            day = date.fromisoformat(day).isoformat()

            start_dt = datetime.strptime(
                start.strip(),
                "%H:%M",
            )

            end_dt = datetime.strptime(
                end.strip(),
                "%H:%M",
            )

        except ValueError:
            raise ValueError(
                "Проверьте дату и время урока."
            ) from None

        if end_dt <= start_dt:
            raise ValueError(
                "Окончание должно быть позже начала."
            )

        return self.execute(
            """
            INSERT INTO lessons
            (day, subject, start_time, end_time, room)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                day,
                subject,
                start_dt.strftime("%H:%M"),
                end_dt.strftime("%H:%M"),
                room.strip(),
            ),
        )

    def lessons(self, day):

        return self.query(
            """
            SELECT * FROM lessons
            WHERE day = ?
            ORDER BY start_time
            """,
            (day,),
        )

    def add_homework(
        self,
        subject,
        description,
        deadline,
    ):

        subject = subject.strip()
        description = description.strip()

        if not subject or not description:
            raise ValueError(
                "Заполните предмет и описание."
            )

        try:
            deadline = date.fromisoformat(
                deadline.strip()
            ).isoformat()

        except ValueError:
            raise ValueError(
                "Используйте дату ГГГГ-ММ-ДД."
            ) from None

        return self.execute(
            """
            INSERT INTO homework
            (subject, description, deadline)
            VALUES (?, ?, ?)
            """,
            (
                subject,
                description,
                deadline,
            ),
        )

    def homework(self):

        return self.query(
            """
            SELECT * FROM homework
            ORDER BY completed, deadline, id DESC
            """
        )

    def toggle_homework(self, item_id):

        self.execute(
            """
            UPDATE homework
            SET completed = 1 - completed
            WHERE id = ?
            """,
            (item_id,),
        )

    def add_note(self, title, content):

        title = title.strip()
        content = content.strip()

        if not title or not content:
            raise ValueError(
                "Введите название и текст."
            )

        return self.execute(
            """
            INSERT INTO notes
            (title, content, created)
            VALUES (?, ?, ?)
            """,
            (
                title,
                content,
                datetime.now().strftime(
                    "%d.%m.%Y %H:%M"
                ),
            ),
        )

    def notes(self):

        return self.query(
            """
            SELECT * FROM notes
            ORDER BY id DESC
            """
        )

    def add_reminder(
        self,
        title,
        event_time,
        days_before,
    ):

        title = title.strip()

        if not title:
            raise ValueError(
                "Введите название события."
            )

        try:
            event = datetime.strptime(
                event_time.strip(),
                "%Y-%m-%d %H:%M",
            )

            days = int(days_before)

        except ValueError:
            raise ValueError(
                "Проверьте дату и количество дней."
            ) from None

        if not 0 <= days <= 365:
            raise ValueError(
                "Введите от 0 до 365 дней."
            )

        fire = event - timedelta(days=days)

        if fire <= datetime.now():
            raise ValueError(
                "Время напоминания уже прошло."
            )

        return self.execute(
            """
            INSERT INTO reminders
            (title, event_time, fire_time)
            VALUES (?, ?, ?)
            """,
            (
                title,
                event.strftime("%Y-%m-%d %H:%M"),
                fire.strftime("%Y-%m-%d %H:%M"),
            ),
        )

    def reminders(self):

        return self.query(
            """
            SELECT * FROM reminders
            ORDER BY fired, fire_time
            """
        )

    def due_reminders(self):

        return self.query(
            """
            SELECT * FROM reminders
            WHERE fired = 0 AND fire_time <= ?
            ORDER BY fire_time
            """,
            (
                datetime.now().strftime(
                    "%Y-%m-%d %H:%M"
                ),
            ),
        )

    def mark_fired(self, item_id):

        self.execute(
            "UPDATE reminders SET fired = 1 WHERE id = ?",
            (item_id,),
        )

    def delete(self, table, item_id):

        allowed = {
            "lessons",
            "homework",
            "notes",
            "reminders",
        }

        if table not in allowed:
            raise ValueError(
                "Неизвестный раздел."
            )

        self.execute(
            f"DELETE FROM {table} WHERE id = ?",
            (int(item_id),),
        )

    def clear_local_data(self):

        with self.connect() as db:

            for table in (
                "lessons",
                "homework",
                "notes",
                "reminders",
            ):
                db.execute(
                    f"DELETE FROM {table}"
                )
