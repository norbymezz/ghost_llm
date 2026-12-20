from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
import ctypes
from ctypes import wintypes

APP_DIR = Path(os.environ["LOCALAPPDATA"]) / "GhostLLM"

CONFIG_FILE = APP_DIR / "config.json"
SYSTEM_CONTEXT_FILE = APP_DIR / "system_context.txt"
API_KEY_FILE = APP_DIR / "api_key.dpapi"
COORDINATION_TOKEN_FILE = APP_DIR / "coordination_token.dpapi"
DEBUG_CAPTURES_DIR = APP_DIR / "debug_captures"

CONFIG_VERSION = 1

DEFAULT_PREFERENCES = {
    "profile": "General",
    "language": "Automatic",
    "max_words": 150,
    "interview_mode": "Off",
    "audio_source": "system",
    "strict_personal_background": False,
    "empty_system_context": False,
    "click_through": False,
    "coordination_base_url": "http://127.0.0.1:8780",
}

CONTEXT_TEMPLATE = (
    "Add optional instructions here. "
    "Leave this file empty to use no additional instructions."
)


def ensure_storage() -> None:
    """Create the application directory and initial context file."""
    APP_DIR.mkdir(parents=True, exist_ok=True)
    DEBUG_CAPTURES_DIR.mkdir(parents=True, exist_ok=True)

    if not SYSTEM_CONTEXT_FILE.exists():
        SYSTEM_CONTEXT_FILE.write_text(
            CONTEXT_TEMPLATE,
            encoding="utf-8",
        )


def load_preferences() -> dict[str, Any]:
    """Load saved preferences, falling back to defaults."""
    ensure_storage()

    if not CONFIG_FILE.exists():
        return DEFAULT_PREFERENCES.copy()

    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))

        if not isinstance(data, dict):
            raise ValueError("Invalid configuration format")

        preferences = DEFAULT_PREFERENCES.copy()
        preferences.update({
            key: value
            for key, value in data.items()
            if key in DEFAULT_PREFERENCES
        })

        return preferences

    except (json.JSONDecodeError, OSError, ValueError):
        print("[session_storage] No se pudo leer config.json. Usando valores predeterminados.")
        return DEFAULT_PREFERENCES.copy()


def save_preferences(preferences: dict[str, Any]) -> None:
    """Save preferences as JSON, without storing the API key."""
    ensure_storage()

    data = {
        "version": CONFIG_VERSION,
        **{
            key: preferences.get(key, default)
            for key, default in DEFAULT_PREFERENCES.items()
        },
    }

    temporary_file = CONFIG_FILE.with_suffix(".tmp")

    temporary_file.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding="utf-8",
    )

    temporary_file.replace(CONFIG_FILE)


def load_extra_instructions() -> str:
    """Load the editable instructions file."""
    ensure_storage()

    content = SYSTEM_CONTEXT_FILE.read_text(encoding="utf-8").strip()

    if content == CONTEXT_TEMPLATE:
        return ""

    return content


def save_extra_instructions(content: str) -> None:
    """Save the user's additional instructions."""
    ensure_storage()

    SYSTEM_CONTEXT_FILE.write_text(
        content.strip(),
        encoding="utf-8",
    )

class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _make_blob(data: bytes):
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = DATA_BLOB(
        len(data),
        ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)),
    )
    return blob, buffer



def _protect_secret(secret: str, description: str, target_file: Path) -> None:
    """Encrypt and save a secret using Windows DPAPI."""
    if not secret:
        raise ValueError("El secreto no puede estar vacío.")

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    source, buffer = _make_blob(secret.encode("utf-8"))
    encrypted = DATA_BLOB()

    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(DATA_BLOB),
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL

    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    try:
        success = crypt32.CryptProtectData(
            ctypes.byref(source),
            description,
            None,
            None,
            None,
            0x1,
            ctypes.byref(encrypted),
        )

        if not success:
            raise ctypes.WinError(ctypes.get_last_error())

        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_bytes(
            ctypes.string_at(encrypted.pbData, encrypted.cbData)
        )

    finally:
        if encrypted.pbData:
            kernel32.LocalFree(encrypted.pbData)


def _unprotect_secret(source_file: Path) -> str:
    """Decrypt a secret previously saved using Windows DPAPI."""
    if not source_file.exists():
        return ""

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    encrypted, buffer = _make_blob(source_file.read_bytes())
    decrypted = DATA_BLOB()

    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(DATA_BLOB),
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL

    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    try:
        success = crypt32.CryptUnprotectData(
            ctypes.byref(encrypted),
            None,
            None,
            None,
            None,
            0x1,
            ctypes.byref(decrypted),
        )

        if not success:
            raise ctypes.WinError(ctypes.get_last_error())

        return ctypes.string_at(
            decrypted.pbData,
            decrypted.cbData,
        ).decode("utf-8")

    finally:
        if decrypted.pbData:
            kernel32.LocalFree(decrypted.pbData)


def save_api_key(api_key: str) -> None:
    """Encrypt and save the Gemini API key."""
    _protect_secret(
        api_key,
        "GhostLLM API key",
        API_KEY_FILE,
    )


def load_api_key() -> str:
    """Decrypt the saved Gemini API key."""
    return _unprotect_secret(API_KEY_FILE)


def save_coordination_token(token: str) -> None:
    """Encrypt and save the coordination backend token."""
    if not token:
        if COORDINATION_TOKEN_FILE.exists():
            COORDINATION_TOKEN_FILE.unlink()
        return

    _protect_secret(
        token,
        "GhostLLM coordination token",
        COORDINATION_TOKEN_FILE,
    )


def load_coordination_token() -> str:
    """Decrypt the saved coordination backend token."""
    return _unprotect_secret(COORDINATION_TOKEN_FILE)
