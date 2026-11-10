"""Briefing delivery by email (SMTP) and Zalo Official Account, only to approved recipients."""

import logging
import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage

import httpx

from hydro.config import Settings
from hydro.models.operations import Delivery

logger = logging.getLogger(__name__)


def _delivery(channel: str, recipient: str, error: str = "") -> Delivery:
    return Delivery.model_validate(
        {
            "channel": channel,
            "recipient": recipient,
            "ok": not error,
            "at": datetime.now(UTC),
            "error": error,
        }
    )


class EmailSender:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(self, subject: str, text: str, html: str) -> list[Delivery]:
        settings = self._settings
        recipients = settings.briefing_email_recipients
        if not recipients:
            return []
        if not settings.smtp_host or not settings.smtp_sender:
            return [_delivery("email", r, "SMTP chưa được cấu hình") for r in recipients]
        results: list[Delivery] = []
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
                smtp.starttls()
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                for recipient in recipients:
                    message = EmailMessage()
                    message["Subject"] = subject
                    message["From"] = settings.smtp_sender
                    message["To"] = recipient
                    message.set_content(text)
                    message.add_alternative(html, subtype="html")
                    try:
                        smtp.send_message(message)
                        results.append(_delivery("email", recipient))
                    except smtplib.SMTPException as exc:
                        results.append(_delivery("email", recipient, type(exc).__name__))
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning("email delivery failed", extra={"error": type(exc).__name__})
            sent = {d.recipient for d in results}
            results += [
                _delivery("email", r, f"Lỗi kết nối SMTP: {type(exc).__name__}")
                for r in recipients
                if r not in sent
            ]
        return results


class ZaloSender:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._client = client or httpx.Client(timeout=20)

    def send(self, text: str) -> list[Delivery]:
        return self.send_to(self._settings.briefing_zalo_recipients, text)

    def send_to(self, recipients: list[str], text: str) -> list[Delivery]:
        settings = self._settings
        if not recipients:
            return []
        token = settings.zalo_access_token.get_secret_value()
        if not token:
            return [_delivery("zalo", r, "Zalo OA chưa được cấu hình") for r in recipients]
        results: list[Delivery] = []
        for recipient in recipients:
            body = {"recipient": {"user_id": recipient}, "message": {"text": text[:2000]}}
            try:
                response = self._client.post(
                    settings.zalo_api_url, headers={"access_token": token}, json=body
                )
                response.raise_for_status()
                payload = response.json()
                error = "" if payload.get("error", 0) == 0 else str(payload.get("message", "lỗi"))
            except (httpx.HTTPError, ValueError) as exc:
                error = type(exc).__name__
            results.append(_delivery("zalo", recipient, error))
        return results
