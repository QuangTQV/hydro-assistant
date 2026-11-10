"""Zalo conversation flow and webhook against a real database."""

import hashlib
import json
import secrets
from pathlib import Path

from fastapi.testclient import TestClient

from hydro.adapters.database import Database
from hydro.api.app import create_app
from hydro.api.deps import get_database, get_zalo_dispatch
from hydro.config import Settings, get_settings
from hydro.models.auth import User
from hydro.models.hr import HrAnswer, TicketSuggestion
from hydro.workers.zalo import handle_message, issue_link_code


def _catalog_settings(tmp_path: Path) -> Settings:
    path = tmp_path / "hr.json"
    path.write_text(
        json.dumps(
            {
                "departments": [
                    {"code": "tchc", "name": "Phòng TCHC", "handler_role": "can_bo_tchc"}
                ],
                "categories": [
                    {"code": "nghi_phep", "name": "Nghỉ phép", "department": "tchc", "sla_days": 2},
                    {"code": "tu_van", "name": "Tư vấn", "department": "tchc", "sla_days": 2},
                ],
            }
        )
    )
    return Settings.model_validate({"hr_catalog_path": str(path)})


def test_link_ask_and_create_ticket(database: Database, tmp_path: Path) -> None:
    settings = _catalog_settings(tmp_path)
    tenant = f"nm-{secrets.token_hex(4)}"
    employee = User(
        id="nv1", tenant_id=tenant, name="NV", roles=frozenset({"hanh_chinh"}), employee_id="NV001"
    )
    replies: list[str] = []
    asked: list[User] = []

    def assistant(question: str, user: User) -> HrAnswer:
        asked.append(user)
        return HrAnswer(
            kind="ticket_suggestion",
            message="Cần TCHC xử lý.",
            suggestion=TicketSuggestion(
                category="nghi_phep",
                category_name="Nghỉ phép",
                department_name="Phòng TCHC",
                title="Nghỉ phép 20/11",
            ),
        )

    def run(text: str) -> None:
        handle_message(database, tenant, "zalo-u1", text, assistant, replies.append, settings)

    run("Tôi muốn nghỉ phép")
    assert replies[-1].startswith("Tài khoản Zalo này chưa được liên kết")
    run("LIENKET 000000")
    assert replies[-1].startswith("Mã liên kết không đúng")
    code = issue_link_code(settings, database, employee).code
    run(f"LIENKET {code}")
    assert replies[-1].startswith("Đã liên kết")
    run(f"LIENKET {code}")
    assert replies[-1].startswith("Mã liên kết không đúng")  # one-time code
    run("Tôi muốn nghỉ phép 20/11")
    assert asked[-1].employee_id == "NV001" and asked[-1].roles == frozenset({"hanh_chinh"})
    assert replies[-1].endswith("Nhắn TAO PHIEU để tạo phiếu.")
    run("tạo phiếu")
    assert replies[-1].startswith("Đã tạo phiếu PYC-")
    run("TAO PHIEU")
    assert replies[-1] == "Chưa có yêu cầu nào đang chờ tạo phiếu."


def _signed(body: dict[str, object], secret: str) -> tuple[bytes, str]:
    raw = json.dumps(body).encode()
    mac = hashlib.sha256(b"app1" + raw + str(body["timestamp"]).encode() + secret.encode())
    return raw, f"mac={mac.hexdigest()}"


def test_webhook_checks_signature_and_ignores_retries(database: Database) -> None:
    dispatched: list[tuple[str, str, str]] = []
    app = create_app()
    settings = Settings.model_validate(
        {
            "zalo_app_id": "app1",
            "zalo_oa_secret": "s3cret",
            "tenant_id": f"nm-{secrets.token_hex(3)}",
        }
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_database] = lambda: database
    app.dependency_overrides[get_zalo_dispatch] = lambda: (
        lambda t, e, x: dispatched.append((t, e, x))
    )
    client = TestClient(app)
    event = {
        "app_id": "app1",
        "event_name": "user_send_text",
        "timestamp": "1731200000",
        "sender": {"id": "zalo-u9"},
        "message": {"text": "Tôi còn mấy ngày phép?", "msg_id": "m1"},
    }
    raw, signature = _signed(event, "s3cret")
    url = "/api/zalo/webhook"
    assert (
        client.post(url, content=raw, headers={"X-ZEvent-Signature": "mac=bad"}).status_code == 401
    )
    first = client.post(url, content=raw, headers={"X-ZEvent-Signature": signature})
    assert first.json() == {"status": "accepted"}
    again = client.post(url, content=raw, headers={"X-ZEvent-Signature": signature})
    assert again.json() == {"status": "duplicate"}
    assert dispatched == [(settings.tenant_id, "zalo-u9", "Tôi còn mấy ngày phép?")]
