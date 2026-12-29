from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
import urllib.parse
import webbrowser

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.email_backend import (
    build_gmail_auth_url,
    exchange_code_for_tokens,
    fetch_gmail_profile_email,
)
from accounts.models import GmailOAuthCredential


class Command(BaseCommand):
    help = "Uy quyen tai khoan Gmail qua OAuth 2.0 (dung loopback local hoac --refresh-token) de gui email OTP."

    def add_arguments(self, parser):
        parser.add_argument("--port", type=int, default=8765, help="Cong HTTP cuc bo nhan callback tu Google.")
        parser.add_argument("--refresh-token", default="", help="Nap truc tiep refresh_token neu da co.")
        parser.add_argument("--email", default="", help="Email nguoi gui di kem voi --refresh-token.")

    def handle(self, *args, **options):
        if not settings.GMAIL_CLIENT_ID or not settings.GMAIL_CLIENT_SECRET:
            raise CommandError("Thieu GMAIL_CLIENT_ID hoac GMAIL_CLIENT_SECRET trong .env.")

        direct_rt = (options["refresh_token"] or "").strip()
        if direct_rt:
            GmailOAuthCredential.objects.all().delete()
            GmailOAuthCredential.objects.create(
                sender_email=(options["email"] or "").strip(),
                refresh_token=direct_rt,
            )
            self.stdout.write(self.style.SUCCESS("Da luu refresh_token Gmail OAuth thanh cong."))
            return

        port = options["port"]
        redirect_uri = f"http://127.0.0.1:{port}/callback"
        state = secrets.token_urlsafe(24)
        auth_url = build_gmail_auth_url(redirect_uri=redirect_uri, state=state)

        captured = {}

        class CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                qs = urllib.parse.parse_qs(parsed.query)
                captured["code"] = (qs.get("code") or [""])[0]
                captured["state"] = (qs.get("state") or [""])[0]
                captured["error"] = (qs.get("error") or [""])[0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    "<h3>Đã nhận phản hồi Google OAuth. Bạn có thể đóng cửa sổ này và quay lại terminal.</h3>".encode("utf-8")
                )

            def log_message(self, format, *args):
                return

        self.stdout.write(f"Mo trinh duyet tai URL sau de dang nhap Gmail gui OTP:\n{auth_url}\n")
        try:
            webbrowser.open(auth_url)
        except Exception:
            pass

        server = HTTPServer(("127.0.0.1", port), CallbackHandler)
        server.handle_request()
        server.server_close()

        if captured.get("error"):
            raise CommandError(f"Google OAuth tra ve loi: {captured['error']}")
        if captured.get("state") != state or not captured.get("code"):
            raise CommandError("State khong khop hoac khong nhan duoc authorization code.")

        token_data = exchange_code_for_tokens(code=captured["code"], redirect_uri=redirect_uri)
        refresh_token = (token_data.get("refresh_token") or "").strip()
        access_token = (token_data.get("access_token") or "").strip()
        if not refresh_token:
            raise CommandError("Google khong tra ve refresh_token. Hay thu thu hoi quyen cu roi chay lai.")

        sender_email = fetch_gmail_profile_email(access_token) if access_token else ""
        GmailOAuthCredential.objects.all().delete()
        GmailOAuthCredential.objects.create(sender_email=sender_email, refresh_token=refresh_token)
        self.stdout.write(
            self.style.SUCCESS(f"Ket noi Gmail API thanh cong: {sender_email or '(da luu refresh_token)'}")
        )
