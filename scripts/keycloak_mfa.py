"""Keycloak MFA acceptance checks (YC 3.2.5: 100 % of accounts use MFA).

    uv run python scripts/keycloak_mfa.py check    # headless login: OTP setup forced, OTP on
                                                   # later logins, amr=otp, password grant refused
    uv run python scripts/keycloak_mfa.py report   # accounts without a configured OTP credential

Reads KEYCLOAK_ADMIN_PASSWORD from .env; prints no secrets. The check creates and deletes one
temporary user in the realm.
"""

import base64
import hashlib
import hmac
import html
import json
import re
import secrets
import struct
import sys
import time
import urllib.parse
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8080"
REALM = "hydro"
REDIRECT = "http://localhost:3000/callback"


def admin_headers() -> dict[str, str]:
    values = dict(
        line.split("=", 1)
        for line in Path(".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    token = httpx.post(
        f"{BASE}/realms/master/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": "admin",
            "password": values["KEYCLOAK_ADMIN_PASSWORD"],
        },
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def totp(raw_secret: str) -> str:
    digest = hmac.new(
        raw_secret.encode(), struct.pack(">Q", int(time.time()) // 30), hashlib.sha1
    ).digest()
    offset = digest[-1] & 15
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


class Browser:
    """Minimal browser: keeps Secure cookies on http://localhost and does not auto-redirect."""

    def __init__(self) -> None:
        self.client = httpx.Client(follow_redirects=False)
        self.cookies: dict[str, str] = {}

    def request(self, method: str, url: str, data: dict[str, str] | None = None) -> httpx.Response:
        cookie = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        response = self.client.request(method, url, data=data, headers={"Cookie": cookie})
        for raw in response.headers.get_list("set-cookie"):
            name, _, rest = raw.partition("=")
            self.cookies[name.strip()] = rest.split(";", 1)[0]
        while response.status_code == 302 and "login-actions" in response.headers["location"]:
            response = self.request("GET", response.headers["location"])
        return response


def form_action(page: str) -> str:
    found = re.search(r'<form[^>]+action="([^"]+)"', page)
    if found is None:
        raise SystemExit("Login page has no form")
    return html.unescape(found.group(1))


def claims_of(token: str) -> dict[str, object]:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def login(username: str, password: str, secret: str | None) -> tuple[dict[str, object], str]:
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    browser = Browser()
    query = urllib.parse.urlencode(
        {
            "client_id": "hydro-web",
            "response_type": "code",
            "scope": "openid",
            "redirect_uri": REDIRECT,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "check",
        }
    )
    page = browser.request("GET", f"{BASE}/realms/{REALM}/protocol/openid-connect/auth?{query}")
    response = browser.request(
        "POST", form_action(page.text), {"username": username, "password": password}
    )
    if "totpSecret" in response.text:
        found = re.search(r'name="totpSecret" value="([^"]+)"', response.text)
        assert found is not None
        secret = found.group(1)
        print("Lần đầu: bắt buộc cài OTP")
        response = browser.request(
            "POST",
            form_action(response.text),
            {"totp": totp(secret), "totpSecret": secret, "userLabel": "check"},
        )
    elif 'name="otp"' in response.text and secret is not None:
        print("Lần sau: đòi mã OTP sau mật khẩu")
        wrong = browser.request("POST", form_action(response.text), {"otp": "000000"})
        if wrong.status_code != 200:
            raise SystemExit("FAIL: mã OTP sai vẫn được chấp nhận")
        response = browser.request("POST", form_action(wrong.text), {"otp": totp(secret)})
    else:
        raise SystemExit("FAIL: đăng nhập không có bước OTP")
    if secret is None:
        raise SystemExit("FAIL: không lấy được khóa OTP")
    location = response.headers.get("location", "")
    code = urllib.parse.parse_qs(urllib.parse.urlparse(location).query)["code"][0]
    tokens = httpx.post(
        f"{BASE}/realms/{REALM}/protocol/openid-connect/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "hydro-web",
            "code": code,
            "redirect_uri": REDIRECT,
            "code_verifier": verifier,
        },
    ).json()
    return claims_of(tokens["access_token"]), secret


def check() -> None:
    headers = admin_headers()
    username = f"mfa-check-{secrets.token_hex(3)}"
    password = f"Kt-{secrets.token_hex(6)}A1"
    created = httpx.post(
        f"{BASE}/admin/realms/{REALM}/users",
        headers=headers,
        json={
            "username": username,
            "enabled": True,
            "email": f"{username}@example.invalid",
            "firstName": "Kiem",
            "lastName": "Tra",
            "attributes": {"employee_id": ["NV-CHECK"]},
            "credentials": [{"type": "password", "value": password, "temporary": False}],
        },
    )
    if created.status_code != 201:
        raise SystemExit(f"Không tạo được tài khoản thử: {created.status_code}")
    user_id = created.headers["location"].rsplit("/", 1)[1]
    try:
        _, secret = login(username, password, None)
        time.sleep(31)  # next OTP window: Keycloak refuses a reused code
        claims, _ = login(username, password, secret)
        if "otp" not in (claims.get("amr") or []):
            raise SystemExit("FAIL: token không có amr=otp")
        if "hydro-api" not in (claims.get("aud") or []):
            raise SystemExit("FAIL: token thiếu audience hydro-api")
        print("Token: amr=otp, audience hydro-api, employee_id =", claims.get("employee_id"))
        refused = httpx.post(
            f"{BASE}/realms/{REALM}/protocol/openid-connect/token",
            data={
                "grant_type": "password",
                "client_id": "hydro-web",
                "username": username,
                "password": password,
            },
        )
        if refused.status_code == 200:
            raise SystemExit("FAIL: đăng nhập bằng mật khẩu trực tiếp không bị chặn")
        print("Đăng nhập mật khẩu trực tiếp: bị từ chối")
        print("PASS")
    finally:
        httpx.delete(f"{BASE}/admin/realms/{REALM}/users/{user_id}", headers=headers)


def report() -> None:
    headers = admin_headers()
    users = httpx.get(
        f"{BASE}/admin/realms/{REALM}/users", headers=headers, params={"max": 1000}
    ).json()
    missing: list[str] = []
    for user in users:
        credentials = httpx.get(
            f"{BASE}/admin/realms/{REALM}/users/{user['id']}/credentials", headers=headers
        ).json()
        if not any(c["type"] == "otp" for c in credentials):
            missing.append(user["username"])
    configured = len(users) - len(missing)
    print(f"{configured}/{len(users)} tài khoản đã cài OTP.")
    for name in missing:
        print(f"  chưa cài OTP: {name}")


if __name__ == "__main__":
    {"check": check, "report": report}[sys.argv[1] if len(sys.argv) > 1 else "check"]()
