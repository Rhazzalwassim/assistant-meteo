"""Configuration : tout est lu depuis le fichier .env (jamais de clé dans le code).

Fournit aussi la journalisation (logs/assistant.log) avec un filtre qui masque
toute clé API pouvant apparaître dans un message (URL, texte d'erreur...).
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "assistant.log"

SECRET_FIELDS = ("gemini_api_key", "weather_api_key", "infobip_api_key", "telegram_bot_token", "discord_webhook_url",
                 "discord_bot_token")


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "oui", "on"}


def _float(value: str | None, default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except ValueError:
        return default


def _int(value: str | None, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


@dataclass
class Settings:
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    channel: str = "console"  # un ou plusieurs canaux séparés par des virgules : whatsapp,telegram,discord | console
    infobip_base_url: str = ""
    infobip_api_key: str = ""
    infobip_whatsapp_sender: str = ""
    whatsapp_to: str = ""
    infobip_template_name: str = ""
    infobip_template_language: str = "fr"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    discord_webhook_url: str = ""
    discord_bot_token: str = ""   # si renseigné avec DISCORD_USER_ID : message privé au lieu du webhook
    discord_user_id: str = ""     # un ou plusieurs identifiants, séparés par des virgules

    weather_api_key: str = ""
    city_name: str = "Casablanca"
    latitude: float = 33.5731
    longitude: float = -7.5898
    timezone: str = "Africa/Casablanca"
    language: str = "fr"

    send_hour: int = 7
    send_minute: int = 0
    similarity_threshold: float = 0.55
    max_attempts: int = 4
    require_approval: bool = False
    db_path: str = "meteo_history.db"

    # Paramètres techniques (non obligatoires dans .env)
    http_timeout: float = 20.0
    retry_wait_429: float = 5.0
    extra: dict = field(default_factory=dict)

    @property
    def channels(self) -> list[str]:
        """Liste des canaux, sans doublon, dans l'ordre de CHANNEL (ex. « whatsapp,telegram »)."""
        out: list[str] = []
        for c in self.channel.split(","):
            c = c.strip().lower()
            if c and c not in out:
                out.append(c)
        return out

    def secrets(self) -> list[str]:
        return [getattr(self, f) for f in SECRET_FIELDS if getattr(self, f)]

    def mask(self, text: str) -> str:
        """Remplace toute clé connue par '***' (à utiliser avant de journaliser/afficher)."""
        return mask_secrets(str(text), self.secrets())

    @property
    def db_file(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else PROJECT_ROOT / p


def mask_secrets(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s and len(s) >= 6:
            text = text.replace(s, "***")
    # Filet de sécurité : paramètres d'URL sensibles
    text = re.sub(r"(appid|key|api_key|token)=([^&\s]+)", r"\1=***", text, flags=re.I)
    text = re.sub(r"/bot[0-9]+:[A-Za-z0-9_-]+", "/bot***", text)
    text = re.sub(r"(/api/webhooks/[0-9]+/)[A-Za-z0-9_-]+", r"***", text)
    return text


def load_settings(env_file: str | os.PathLike | None = None, override: bool = False) -> Settings:
    """Charge .env (racine du projet par défaut) puis construit les Settings."""
    load_dotenv(env_file or PROJECT_ROOT / ".env", override=override)
    e = os.environ.get
    return Settings(
        gemini_api_key=e("GEMINI_API_KEY", "").strip(),
        gemini_model=(e("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip(),
        channel=(e("CHANNEL") or "console").replace(" ", "").lower(),
        infobip_base_url=(e("INFOBIP_BASE_URL") or "").strip().rstrip("/"),
        infobip_api_key=e("INFOBIP_API_KEY", "").strip(),
        infobip_whatsapp_sender=e("INFOBIP_WHATSAPP_SENDER", "").strip(),
        whatsapp_to=e("WHATSAPP_TO", "").strip(),
        infobip_template_name=e("INFOBIP_TEMPLATE_NAME", "").strip(),
        infobip_template_language=(e("INFOBIP_TEMPLATE_LANGUAGE") or "fr").strip(),
        telegram_bot_token=e("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=e("TELEGRAM_CHAT_ID", "").strip(),
        discord_webhook_url=e("DISCORD_WEBHOOK_URL", "").strip(),
        discord_bot_token=e("DISCORD_BOT_TOKEN", "").strip(),
        discord_user_id=e("DISCORD_USER_ID", "").replace(" ", ""),
        weather_api_key=e("WEATHER_API_KEY", "").strip(),
        city_name=(e("CITY_NAME") or "Casablanca").strip(),
        latitude=_float(e("LATITUDE"), 33.5731),
        longitude=_float(e("LONGITUDE"), -7.5898),
        timezone=(e("TIMEZONE") or "Africa/Casablanca").strip(),
        language=(e("LANGUAGE") or "fr").strip(),
        send_hour=_int(e("SEND_HOUR"), 7),
        send_minute=_int(e("SEND_MINUTE"), 0),
        similarity_threshold=_float(e("SIMILARITY_THRESHOLD"), 0.55),
        max_attempts=max(1, _int(e("MAX_ATTEMPTS"), 4)),
        require_approval=_bool(e("REQUIRE_APPROVAL"), False),
        db_path=(e("DB_PATH") or "meteo_history.db").strip(),
        http_timeout=_float(e("HTTP_TIMEOUT"), 20.0),
        retry_wait_429=_float(e("RETRY_WAIT_429"), 5.0),
    )


class SecretMaskingFilter(logging.Filter):
    """Filtre de logging : aucune clé ne doit atteindre le fichier de log."""

    def __init__(self, secrets: list[str]):
        super().__init__()
        self.secrets = secrets

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        record.msg = mask_secrets(msg, self.secrets)
        record.args = ()
        return True


def setup_logging(settings: Settings, level: int = logging.INFO, console: bool = False,
                  log_file: Path | None = None) -> logging.Logger:
    logger = logging.getLogger("meteo_assistant")
    logger.setLevel(level)
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()
    log_file = Path(log_file) if log_file else LOG_FILE
    log_file.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)
    fh.addFilter(SecretMaskingFilter(settings.secrets()))
    logger.addHandler(fh)
    if console:
        ch = logging.StreamHandler()
        ch.setFormatter(fmt)
        ch.addFilter(SecretMaskingFilter(settings.secrets()))
        logger.addHandler(ch)
    logger.propagate = False
    return logger
