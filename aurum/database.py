import json
import sqlite3

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from aurum.config import DATABASE


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class Database:

    def __init__(self, path=DATABASE):
        self.path = Path(path)

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.initialize()

    @contextmanager
    def connection(self):
        db = sqlite3.connect(
            str(self.path),
            timeout=10,
        )

        db.row_factory = sqlite3.Row

        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA secure_delete = ON")

            yield db

            db.commit()

        except Exception:
            db.rollback()
            raise

        finally:
            db.close()

    def initialize(self):
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (
                    name TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS consent_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document TEXT NOT NULL,
                    version TEXT NOT NULL,
                    accepted INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS local_profile (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    first_name TEXT NOT NULL,
                    last_name TEXT NOT NULL,
                    school_class TEXT NOT NULL,
                    modified_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS diary_cache (
                    profile TEXT NOT NULL,
                    section TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    saved_at TEXT NOT NULL,
                    PRIMARY KEY(profile, section)
                );

                CREATE TABLE IF NOT EXISTS completion (
                    profile TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    completed INTEGER NOT NULL,
                    PRIMARY KEY(profile, task_id)
                );

                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    fired INTEGER DEFAULT 0
                );
            """)

    def get(self, name, default=""):
        with self.connection() as db:
            row = db.execute(
                "SELECT value FROM settings WHERE name = ?",
                (name,),
            ).fetchone()

        return row["value"] if row else default

    def set(self, name, value):
        with self.connection() as db:
            db.execute(
                """
                INSERT INTO settings(name, value)
                VALUES (?, ?)
                ON CONFLICT(name)
                DO UPDATE SET value = excluded.value
                """,
                (name, str(value)),
            )

    def consent(self, document, version, accepted):
        with self.connection() as db:
            db.execute(
                """
                INSERT INTO consent_events(
                    document,
                    version,
                    accepted,
                    created_at
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    document,
                    version,
                    int(accepted),
                    utc_now(),
                ),
            )

    def accept_documents(self, policy, agreement):
        with self.connection() as db:
            now = utc_now()

            for document, version in (
                ("privacy", policy),
                ("agreement", agreement),
            ):
                db.execute(
                    """
                    INSERT INTO consent_events(
                        document,
                        version,
                        accepted,
                        created_at
                    ) VALUES (?, ?, 1, ?)
                    """,
                    (document, version, now),
                )

    def last_consent(self, document):
        with self.connection() as db:
            row = db.execute(
                """
                SELECT * FROM consent_events
                WHERE document = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (document,),
            ).fetchone()

        return dict(row) if row else None

    def accepted(self, document, version):
        event = self.last_consent(document)

        return bool(
            event
            and event["accepted"] == 1
            and event["version"] == version
        )

    def save_profile(self, first_name, last_name, school_class):
        values = [
            first_name.strip(),
            last_name.strip(),
            school_class.strip(),
        ]

        if not any(values):
            raise ValueError("Заполните хотя бы одно поле.")

        if any(len(value) > 80 for value in values):
            raise ValueError("Слишком длинное значение.")

        if any(
            ord(char) < 32
            for value in values
            for char in value
        ):
            raise ValueError("Недопустимые символы.")

        with self.connection() as db:
            now = utc_now()

            db.execute(
                """
                INSERT OR REPLACE INTO local_profile
                VALUES (1, ?, ?, ?, ?)
                """,
                (*values, now),
            )

            db.execute(
                """
                INSERT INTO consent_events(
                    document,
                    version,
                    accepted,
                    created_at
                ) VALUES ('local_profile', '1.0', 1, ?)
                """,
                (now,),
            )

    def profile(self):
        with self.connection() as db:
            row = db.execute(
                "SELECT * FROM local_profile WHERE id = 1"
            ).fetchone()

        return dict(row) if row else {}

    def delete_profile(self):
        with self.connection() as db:
            db.execute("DELETE FROM local_profile")

            db.execute(
                """
                INSERT INTO consent_events(
                    document,
                    version,
                    accepted,
                    created_at
                ) VALUES ('local_profile', '1.0', 0, ?)
                """,
                (utc_now(),),
            )

    def save_snapshot(self, profile, sections):
        now = utc_now()

        with self.connection() as db:
            for section, payload in sections.items():
                content = json.dumps(
                    payload,
                    ensure_ascii=False,
                    allow_nan=False,
                )

                db.execute(
                    """
                    INSERT INTO diary_cache(
                        profile,
                        section,
                        payload,
                        saved_at
                    )
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(profile, section)
                    DO UPDATE SET
                        payload = excluded.payload,
                        saved_at = excluded.saved_at
                    """,
                    (
                        profile,
                        section,
                        content,
                        now,
                    ),
                )

    def snapshot(self, profile, section):
        with self.connection() as db:
            row = db.execute(
                """
                SELECT payload, saved_at
                FROM diary_cache
                WHERE profile = ? AND section = ?
                """,
                (profile, section),
            ).fetchone()

        if not row:
            return None

        return {
            "data": json.loads(row["payload"]),
            "saved_at": row["saved_at"],
        }

    def clear_diary(self, profile):
        with self.connection() as db:
            db.execute(
                "DELETE FROM diary_cache WHERE profile = ?",
                (profile,),
            )

            db.execute(
                "DELETE FROM completion WHERE profile = ?",
                (profile,),
            )

    def completed(self, profile):
        with self.connection() as db:
            rows = db.execute(
                """
                SELECT task_id FROM completion
                WHERE profile = ? AND completed = 1
                """,
                (profile,),
            ).fetchall()

        return {row["task_id"] for row in rows}

    def toggle(self, profile, task_id):
        with self.connection() as db:
            db.execute(
                """
                INSERT INTO completion(
                    profile,
                    task_id,
                    completed
                ) VALUES (?, ?, 1)
                ON CONFLICT(profile, task_id)
                DO UPDATE SET
                    completed = 1 - completed
                """,
                (profile, str(task_id)),
            )

    def add_note(self, title, content):
        title = title.strip()
        content = content.strip()

        if not title or not content:
            raise ValueError("Заполните название и текст.")

        if len(title) > 150 or len(content) > 20000:
            raise ValueError("Слишком длинная заметка.")

        with self.connection() as db:
            db.execute(
                """
                INSERT INTO notes(title, content, created_at)
                VALUES (?, ?, ?)
                """,
                (title, content, utc_now()),
            )

    def notes(self):
        with self.connection() as db:
            rows = db.execute(
                "SELECT * FROM notes ORDER BY id DESC"
            ).fetchall()

        return [dict(row) for row in rows]

    def add_reminder(self, title, event_time):
        title = title.strip()

        if not title or len(title) > 150:
            raise ValueError("Укажите название напоминания.")

        try:
            event = datetime.strptime(
                event_time.strip(),
                "%Y-%m-%d %H:%M",
            )
        except ValueError:
            raise ValueError("Формат: ГГГГ-ММ-ДД ЧЧ:ММ")

        if event <= datetime.now():
            raise ValueError("Укажите будущее время.")

        with self.connection() as db:
            db.execute(
                """
                INSERT INTO reminders(title, event_time)
                VALUES (?, ?)
                """,
                (
                    title,
                    event.strftime("%Y-%m-%d %H:%M"),
                ),
            )

    def reminders(self):
        with self.connection() as db:
            rows = db.execute(
                "SELECT * FROM reminders ORDER BY event_time"
            ).fetchall()

        return [dict(row) for row in rows]

    def due_reminder(self):
        now = datetime.now().strftime("%Y-%m-%d %H:%M")

        with self.connection() as db:
            row = db.execute(
                """
                SELECT * FROM reminders
                WHERE fired = 0 AND event_time <= ?
                ORDER BY event_time
                LIMIT 1
                """,
                (now,),
            ).fetchone()

        return dict(row) if row else None

    def fire_reminder(self, record_id):
        with self.connection() as db:
            db.execute(
                "UPDATE reminders SET fired = 1 WHERE id = ?",
                (record_id,),
            )

    def delete(self, table, record_id):
        if table not in {"notes", "reminders"}:
            raise ValueError("Недопустимая таблица.")

        with self.connection() as db:
            db.execute(
                f"DELETE FROM {table} WHERE id = ?",
                (record_id,),
            )

    def erase(self):
        tables = (
            "settings",
            "consent_events",
            "local_profile",
            "diary_cache",
            "completion",
            "notes",
            "reminders",
        )

        with self.connection() as db:
            for table in tables:
                db.execute(f"DELETE FROM {table}")
