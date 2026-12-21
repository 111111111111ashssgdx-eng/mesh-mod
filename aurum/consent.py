from datetime import datetime, timezone, timedelta

from aurum.config import (
    POLICY_VERSION,
    AGREEMENT_VERSION,
    VERSION,
)


MOSCOW = timezone(timedelta(hours=3))


def moscow_time(value):
    if not value:
        return "Нет сведений"

    try:
        dt = datetime.fromisoformat(value)

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(MOSCOW).strftime(
            "%d.%m.%Y • %H:%M МСК"
        )

    except ValueError:
        return "Некорректная дата"


class ConsentService:

    def __init__(self, database):
        self.db = database

    def ready(self):
        return (
            self.db.accepted(
                "privacy",
                POLICY_VERSION,
            )
            and self.db.accepted(
                "agreement",
                AGREEMENT_VERSION,
            )
        )

    def accept(self):
        self.db.accept_documents(
            POLICY_VERSION,
            AGREEMENT_VERSION,
        )

    def withdraw(self):
        self.db.consent(
            "privacy",
            POLICY_VERSION,
            False,
        )

        self.db.consent(
            "agreement",
            AGREEMENT_VERSION,
            False,
        )

        self.db.set("registration_finished", "0")

    def local_summary(self):
        return {
            "privacy": self.db.last_consent("privacy"),
            "agreement": self.db.last_consent("agreement"),
            "profile": self.db.last_consent("local_profile"),
            "application_version": VERSION,
        }


def minimal_future_receipt(event):
    # Только структура данных.
    # Сетевая передача и сервер в этой редакции отсутствуют.

    if event["document"] not in {"privacy", "agreement"}:
        raise ValueError("Недопустимый тип документа.")

    return {
        "document": event["document"],
        "document_version": event["version"],
        "accepted": bool(event["accepted"]),
        "created_at": event["created_at"],
        "application_version": VERSION,
    }
