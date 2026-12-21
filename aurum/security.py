import hashlib
import hmac
import json
import os
import secrets
import tempfile
import time

from pathlib import Path

from aurum.config import (
    PIN_FILE,
    PIN_LENGTH,
    PIN_ROUNDS,
    MAX_PIN_ATTEMPTS,
    PIN_BLOCK_SECONDS,
)


def validate_pin(pin):
    if (
        not isinstance(pin, str)
        or not pin.isascii()
        or not pin.isdigit()
        or len(pin) != PIN_LENGTH
    ):
        raise ValueError("PIN-код должен состоять ровно из 4 цифр.")


class PinManager:

    def __init__(self, path=PIN_FILE):
        self.path = Path(path)
        self.attempts = 0
        self.blocked_until = 0.0

    def enabled(self):
        return self.path.exists()

    def remaining(self):
        return max(
            0,
            int(self.blocked_until - time.monotonic() + 0.999),
        )

    @staticmethod
    def derive(pin, salt, rounds):
        return hashlib.pbkdf2_hmac(
            "sha256",
            pin.encode("utf-8"),
            salt,
            rounds,
        )

    def _write(self, pin):
        validate_pin(pin)

        salt = secrets.token_bytes(16)

        digest = self.derive(
            pin,
            salt,
            PIN_ROUNDS,
        )

        payload = {
            "salt": salt.hex(),
            "digest": digest.hex(),
            "rounds": PIN_ROUNDS,
        }

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        fd, temporary = tempfile.mkstemp(
            dir=self.path.parent,
            prefix=".aurum-pin-",
        )

        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream)
                stream.flush()
                os.fsync(stream.fileno())

            os.replace(temporary, self.path)

        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

        self.attempts = 0
        self.blocked_until = 0.0

    def create(self, pin):
        if self.enabled():
            raise ValueError("PIN-код уже установлен.")

        self._write(pin)

    def verify(self, pin):
        if self.remaining():
            raise ValueError(
                f"Повторите через {self.remaining()} сек."
            )

        if not self.enabled():
            raise ValueError("PIN-код не установлен.")

        try:
            payload = json.loads(
                self.path.read_text(encoding="utf-8")
            )

            rounds = int(payload["rounds"])

            if not 100_000 <= rounds <= 2_000_000:
                raise ValueError

            salt = bytes.fromhex(payload["salt"])
            expected = bytes.fromhex(payload["digest"])

            if len(salt) != 16 or len(expected) != 32:
                raise ValueError

        except (ValueError, KeyError, TypeError, OSError):
            raise ValueError(
                "Не удалось прочитать настройки защиты."
            )

        result = self.derive(pin, salt, rounds)

        valid = hmac.compare_digest(result, expected)

        if valid:
            self.attempts = 0
            self.blocked_until = 0.0
            return True

        self.attempts += 1

        if self.attempts >= MAX_PIN_ATTEMPTS:
            self.attempts = 0

            self.blocked_until = (
                time.monotonic() + PIN_BLOCK_SECONDS
            )

        return False

    def change(self, old_pin, new_pin):
        validate_pin(new_pin)

        if not self.verify(old_pin):
            raise ValueError("Неверный текущий PIN-код.")

        self._write(new_pin)

    def remove(self, old_pin):
        if not self.verify(old_pin):
            raise ValueError("Неверный PIN-код.")

        self.path.unlink()

        self.attempts = 0
        self.blocked_until = 0.0
