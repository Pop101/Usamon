import re
import sys
from getpass import getpass

from .model import UsageError
from .transport import secret

SERVICE = "Usamon"
SECRET_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")


def validate(name):
    if not isinstance(name, str) or not SECRET_NAME.fullmatch(name):
        raise UsageError("Use a short credential name containing letters, numbers, underscores, or hyphens.")


def keyring_backend():
    try:
        import keyring
        from keyring.errors import KeyringError
    except ImportError:
        raise UsageError("Install Usamon’s keyring dependency or use token_env.") from None
    return keyring, KeyringError


def credential(options, default_env):
    if "token_secret" not in options:
        return secret(options.get("token_env", default_env))
    keyring, keyring_error = keyring_backend()
    name = options["token_secret"]
    validate(name)
    try:
        value = keyring.get_password(SERVICE, name)
    except keyring_error:
        raise UsageError("Could not read the OS credential store. Check the keyring or use token_env.") from None
    if not value:
        raise UsageError(f"Credential {name} is missing. Save it with usamon-cli --set-secret {name}.")
    return value


def store_from_input(name):
    keyring, keyring_error = keyring_backend()
    if sys.stdin is None:
        raise UsageError("Use usamon-cli in a terminal to save credentials.")
    validate(name)
    value = getpass(f"Enter {name}: ") if sys.stdin.isatty() else sys.stdin.readline(8192).strip()
    if not value or any(character.isspace() for character in value):
        raise UsageError("Enter a single credential without spaces.")
    try:
        keyring.set_password(SERVICE, name, value)
    except keyring_error:
        raise UsageError("Could not save the credential to the OS keyring.") from None
