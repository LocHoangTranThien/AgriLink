import base64
import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.backends.console import EmailBackend as ConsoleEmailBackend


GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
USERINFO_EMAIL_SCOPE = "https://www.googleapis.com/auth/userinfo.email"


def build_gmail_auth_url(*, redirect_uri: str, state: str) -> str:
    params = {
        "client_id": settings.GMAIL_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": f"{GMAIL_SCOPE} {USERINFO_EMAIL_SCOPE}",
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"


def _post_form(url: str, data: dict) -> dict:
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Google OAuth lỗi HTTP {exc.code}: {body}") from exc


def exchange_code_for_tokens(*, code: str, redirect_uri: str) -> dict:
    return _post_form(
        GOOGLE_TOKEN_URL,
        {
            "code": code,
            "client_id": settings.GMAIL_CLIENT_ID,
            "client_secret": settings.GMAIL_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
    )


def refresh_access_token(refresh_token: str) -> str:
    data = _post_form(
        GOOGLE_TOKEN_URL,
        {
            "client_id": settings.GMAIL_CLIENT_ID,
            "client_secret": settings.GMAIL_CLIENT_SECRET,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    access_token = data.get("access_token")
    if not access_token:
        raise RuntimeError(f"Không nhận được access_token từ Google: {data}")
    return access_token


def fetch_gmail_profile_email(access_token: str) -> str:
    req = urllib.request.Request(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("email", "")
    except Exception:
        return ""


def get_active_gmail_credential() -> tuple[str, str]:
    """Trả về (refresh_token, sender_email) từ DB hoặc biến môi trường."""
    from accounts.models import GmailOAuthCredential

    cred = GmailOAuthCredential.objects.order_by("-updated_at", "-id").first()
    if cred and cred.refresh_token:
        return cred.refresh_token.strip(), cred.sender_email.strip()
    env_token = getattr(settings, "GMAIL_REFRESH_TOKEN", "").strip()
    return env_token, ""


class GmailAPIBackend(BaseEmailBackend):
    """EmailBackend của Django gửi thư qua Gmail API (OAuth 2.0 refresh_token)."""

    def send_messages(self, email_messages):
        if not email_messages:
            return 0

        refresh_token, sender_email = get_active_gmail_credential()
        if not refresh_token or not settings.GMAIL_CLIENT_ID or not settings.GMAIL_CLIENT_SECRET:
            # Nếu chưa ủy quyền Gmail OAuth thì tạm in ra console khi chạy dev
            return ConsoleEmailBackend(fail_silently=self.fail_silently).send_messages(email_messages)

        try:
            access_token = refresh_access_token(refresh_token)
        except Exception:
            if not self.fail_silently:
                raise
            return 0

        sent_count = 0
        for message in email_messages:
            try:
                if sender_email and (not message.from_email or "no-reply@agrilink.vn" in message.from_email):
                    message.from_email = f"AgriLink <{sender_email}>"
                raw_bytes = message.message().as_bytes()
                raw_b64 = base64.urlsafe_b64encode(raw_bytes).decode("ascii")
                payload = json.dumps({"raw": raw_b64}).encode("utf-8")
                req = urllib.request.Request(
                    GMAIL_SEND_URL,
                    data=payload,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    if 200 <= resp.status < 300:
                        sent_count += 1
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                if not self.fail_silently:
                    raise RuntimeError(f"Gmail API gửi email thất bại HTTP {exc.code}: {body}") from exc
            except Exception:
                if not self.fail_silently:
                    raise
        return sent_count
