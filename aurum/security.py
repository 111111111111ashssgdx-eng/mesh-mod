import hashlib
import hmac
import json
import os
import secrets
import tempfile

from aurum.config import PIN_FILE


ROUNDS = 310000


def pin_enabled():
    return PIN_FILE.exists()


def create_pin(pin):

    if (
        not pin.isascii()
        or not pin.isdigit()
        or not 6 <= len(pin) <= 12
    ):
        raise ValueError(
            "PIN должен содержать от 6 до 12 цифр."
        )

    if pin_enabled():
        raise ValueError(
            "Сначала отключите прежний PIN."
        )

    salt = secrets.token_bytes(16)

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt,
        ROUNDS,
    )

    data = {
        "salt": salt.hex(),
        "digest": digest.hex(),
        "rounds": ROUNDS,
    }

    descriptor, temporary = tempfile.mkstemp(
        dir=str(PIN_FILE.parent)
    )

    try:

        with os.fdopen(
            descriptor,
            "w",
            encoding="utf-8",
        ) as stream:

            json.dump(data, stream)

            stream.flush()

            os.fsync(stream.fileno())

        os.replace(
            temporary,
            PIN_FILE,
        )

    finally:

        if os.path.exists(temporary):
            os.unlink(temporary)


def verify_pin(pin):

    if not pin_enabled():
        return False

    try:

        data = json.loads(
            PIN_FILE.read_text(
                encoding="utf-8"
            )
        )

        if data["rounds"] != ROUNDS:
            return False

        result = hashlib.pbkdf2_hmac(
            "sha256",
            pin.encode("utf-8"),
            bytes.fromhex(data["salt"]),
            ROUNDS,
        )

        return hmac.compare_digest(
            result.hex(),
            data["digest"],
        )

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
    ):
        return False


def remove_pin(pin):

    if not verify_pin(pin):
        raise ValueError(
            "Неверный PIN-код."
        )

    PIN_FILE.unlink()
