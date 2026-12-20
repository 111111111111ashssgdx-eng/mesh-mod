import asyncio
import sqlite3


class NotificationService:

    def __init__(
        self,
        database,
        notify,
        is_unlocked,
    ):

        self.database = database
        self.notify = notify
        self.is_unlocked = is_unlocked
        self.running = False

    async def run(self):

        if self.running:
            return

        self.running = True

        try:

            while self.running:

                try:

                    if self.is_unlocked():

                        reminders = (
                            self.database.due_reminders()
                        )

                        if reminders:

                            item = reminders[0]

                            self.notify(
                                "Напоминание: "
                                + item["title"]
                            )

                            self.database.mark_fired(
                                item["id"]
                            )

                except sqlite3.Error:
                    pass

                await asyncio.sleep(15)

        finally:
            self.running = False

    def stop(self):
        self.running = False
