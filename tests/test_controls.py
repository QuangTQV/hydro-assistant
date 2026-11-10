import secrets
import socket
import struct
import threading
from collections.abc import Iterator

import pytest

from hydro.adapters.audit_log import tenant_records
from hydro.adapters.counters import MemoryCounters
from hydro.adapters.database import Database
from hydro.adapters.malware import ClamdScanner, ScannerUnavailable, ScanResult, parse_reply
from hydro.config import Settings
from hydro.models.knowledge import Answer, AnswerPoint, Citation, ModelUsage
from hydro.services.knowledge import masked_answer
from hydro.services.limits import decide
from hydro.workers.controls import UploadRejected, account_tokens, check_rate_limit, scan_upload


def test_limits_per_minute_then_per_day() -> None:
    assert decide(10, 300, 10, 10).allowed
    assert not decide(10, 300, 11, 11).allowed
    assert "hôm nay" in decide(10, 300, 1, 301).message


def test_eleventh_request_in_a_minute_is_refused() -> None:
    settings = Settings.model_validate({"rate_limit_per_minute": 10})
    counters = MemoryCounters()
    results = [check_rate_limit(settings, counters, "t", "u1").allowed for _ in range(11)]
    assert results == [True] * 10 + [False]
    assert check_rate_limit(settings, counters, "t", "u2").allowed  # per user


def test_token_alert_fires_once_per_day(database: Database) -> None:
    tenant = f"nm-{secrets.token_hex(4)}"
    settings = Settings.model_validate({"daily_token_alert": 1000})
    counters = MemoryCounters()
    call = ModelUsage(task="knowledge.answer", model="m", prompt_tokens=600, completion_tokens=0)
    for _ in range(4):
        account_tokens(settings, counters, database, tenant, [call])
    with database.tenant(tenant) as connection:
        actions = [r.event.action for r in tenant_records(connection, tenant)]
    assert actions == ["cost.threshold_exceeded"]


class Scanner:
    def __init__(self, result: ScanResult | None) -> None:
        self.result = result

    def scan(self, data: bytes) -> ScanResult:
        if self.result is None:
            raise ScannerUnavailable("down")
        return self.result


def test_scan_policy(database: Database) -> None:
    tenant = f"nm-{secrets.token_hex(4)}"
    required = Settings.model_validate({"malware_scan_required": True})
    optional = Settings.model_validate({"malware_scan_required": False})
    scan_upload(required, Scanner(ScanResult(clean=True)), database, tenant, "u", "a.pdf", b"x")
    with pytest.raises(UploadRejected):
        scan_upload(
            required,
            Scanner(ScanResult(clean=False, signature="Eicar")),
            database,
            tenant,
            "u",
            "a.pdf",
            b"x",
        )
    with pytest.raises(ScannerUnavailable):
        scan_upload(required, Scanner(None), database, tenant, "u", "a.pdf", b"x")
    scan_upload(optional, None, database, tenant, "u", "a.pdf", b"x")


def test_clamd_replies() -> None:
    assert parse_reply("stream: OK\0").clean
    infected = parse_reply("stream: Eicar-Test-Signature FOUND\0")
    assert not infected.clean and infected.signature == "Eicar-Test-Signature"
    with pytest.raises(ScannerUnavailable):
        parse_reply("INSTREAM size limit exceeded. ERROR\0")


@pytest.fixture
def fake_clamd() -> Iterator[tuple[int, list[bytes]]]:
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    received: list[bytes] = []

    def serve() -> None:
        connection, _ = server.accept()
        with connection:
            buffer = b""
            while not buffer.endswith(struct.pack("!L", 0)):
                buffer += connection.recv(65536)
            received.append(buffer)
            payload = buffer[len(b"zINSTREAM\0") :]
            body = payload[4:-4]
            reply = b"stream: Eicar-Test-Signature FOUND\0" if b"EICAR" in body else b"stream: OK\0"
            connection.sendall(reply)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    yield server.getsockname()[1], received
    server.close()


def test_clamd_instream_protocol(fake_clamd: tuple[int, list[bytes]]) -> None:
    port, received = fake_clamd
    scanner = ClamdScanner(
        Settings.model_validate({"clamav_host": "127.0.0.1", "clamav_port": port})
    )
    result = scanner.scan(b"X5O!P%@AP-EICAR-TEST")
    assert not result.clean
    assert received[0].startswith(b"zINSTREAM\0" + struct.pack("!L", 20))


def test_unreachable_scanner_is_reported() -> None:
    scanner = ClamdScanner(Settings.model_validate({"clamav_host": "127.0.0.1", "clamav_port": 1}))
    with pytest.raises(ScannerUnavailable):
        scanner.scan(b"data")


def test_personal_data_is_masked_in_answers() -> None:
    citation = Citation(
        document_id="D",
        document_title="T",
        version=1,
        page=1,
        section_path=(),
        quote="Liên hệ anh A, 0912345678, an.nv@nhamay.vn",
    )
    answer = Answer(
        status="answered",
        message="m",
        points=(AnswerPoint(text="Gọi 0912345678", citations=(citation,)),),
    )
    masked = masked_answer(answer)
    assert masked.points[0].text == "Gọi [SĐT]"
    assert "0912345678" not in masked.points[0].citations[0].quote
    assert "[EMAIL]" in masked.points[0].citations[0].quote
