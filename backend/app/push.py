"""Push Android optionnel via Firebase Cloud Messaging (HTTP v1). Sans configuration : alertes in-app uniquement."""
import json
import logging

import sqlalchemy as sa

from .config import settings

log = logging.getLogger("push")


def push_configured() -> bool:
    return bool(settings().fcm_service_account_file)


def send_push(c, alert: dict) -> str:
    if not push_configured():
        return "non_configure"
    tokens = c.execute(sa.text("SELECT token FROM push_tokens WHERE user_id=:u"), {"u": alert["user_id"]}).scalars().all()
    if not tokens:
        return "aucun_appareil"
    try:
        import httpx
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
        path = settings().fcm_service_account_file
        creds = service_account.Credentials.from_service_account_file(path, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
        creds.refresh(Request())
        project = json.load(open(path, encoding="utf-8"))["project_id"]
        for tk in tokens:
            body = {"message": {"token": tk, "notification": {"title": alert["title"], "body": alert["body"]},
                                "data": {"open": alert.get("open_target") or "", "kind": alert["kind"], "alert_id": str(alert["id"])}}}
            httpx.post(f"https://fcm.googleapis.com/v1/projects/{project}/messages:send", json=body,
                       headers={"Authorization": f"Bearer {creds.token}"}, timeout=10)
        return "envoye"
    except Exception as e:  # noqa: BLE001 — l'alerte reste disponible in-app
        log.warning("Échec push FCM : %s", type(e).__name__)
        return "echec"
