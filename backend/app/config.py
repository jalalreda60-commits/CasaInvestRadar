"""Configuration (variables d'environnement) et règles de scoring versionnées."""
import json
import os
from functools import lru_cache
from pathlib import Path

CONFIG_DIR = Path(__file__).parent / "scoring_config"


@lru_cache
def scoring_config() -> dict:
    name = os.environ.get("SCORING_CONFIG", "v1.json")
    return json.loads((CONFIG_DIR / name).read_text(encoding="utf-8"))


class Settings:
    def __init__(self) -> None:
        self.database_url = os.environ.get("DATABASE_URL", "")
        # live | manuel | test : affiché dans l'app pour distinguer les réponses de test
        self.data_mode = os.environ.get("DATA_MODE", "manuel")
        self.hosted = os.environ.get("HOSTED_MODE", "false").lower() == "true"
        self.token_encryption_key = os.environ.get("TOKEN_ENCRYPTION_KEY", "")
        self.admin_emails = {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}
        self.fcm_service_account_file = os.environ.get("FCM_SERVICE_ACCOUNT_FILE", "")
        self.public_base_url = os.environ.get("PUBLIC_BASE_URL", "")
        self.token_ttl_days = int(os.environ.get("TOKEN_TTL_DAYS", "30"))


def settings() -> Settings:
    return Settings()
