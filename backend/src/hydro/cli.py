"""Operator commands. Uploads go through the same database, approval and audit flow as the API.

hydro upload FILE --id QT-VH-01 --title "..." --group van_hanh --as admin1
hydro approve QT-VH-01 1 --as lead1          # runs ingestion inline
hydro verify-audit
hydro evaluate eval/questions.json [--judge] [--yes]
hydro report-template mau-bao-cao.xlsx
hydro briefing [--day 2026-11-09] [--send]
hydro reconcile bao-cao-thu-cong.xlsx --start 2026-11-01 --end 2026-11-30
hydro backup /backups/2026-11-10        # database, vectors, files + manifest with SHA-256
hydro restore-test /backups/2026-11-10  # restore into scratch copies, compare, clean up
hydro restore /backups/2026-11-10 --yes # overwrite the current data
hydro export-tenant default /export/default
"""

import argparse
import hashlib
import json
import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from hydro.adapters.audit_log import record_event, tenant_records
from hydro.adapters.backup import BackupError, backup, export_tenant, restore, restore_drill
from hydro.adapters.conversion import ConversionFailed, to_pdf
from hydro.adapters.database import Database
from hydro.adapters.document_store import add_version, get_version, set_version_status
from hydro.adapters.excel_reports import parse_report, report_template
from hydro.adapters.file_store import FileStore
from hydro.adapters.llm import GatewayAnswerWriter, GatewayQueryExpander, StructuredChat
from hydro.adapters.metric_catalog import load_catalog
from hydro.adapters.operations_store import metric_values
from hydro.adapters.pdf import read_pdf
from hydro.api.deps import get_retriever
from hydro.config import get_settings
from hydro.models.audit import AuditEvent
from hydro.models.auth import User
from hydro.models.documents import Classification
from hydro.services.audit import first_broken_record
from hydro.services.briefing import briefing_text, reconcile
from hydro.services.documents import check_approval, check_upload
from hydro.services.evaluation import summarize
from hydro.workers.briefing import compute_briefing, report_day, run_daily_briefing
from hydro.workers.evaluate import evaluate, load_questions
from hydro.workers.tasks import run_ingestion
from hydro.workers.zalo import build_assistant

CALLS_PER_QUESTION = 4  # expansion + embedding + rerank + answer; the judge adds one more


def _event(actor: str, action: str, resource: str, **details: str | int) -> AuditEvent:
    return AuditEvent(
        tenant_id=get_settings().tenant_id,
        actor_id=actor,
        action=action,
        resource=resource,
        at=datetime.now(UTC),
        details={"channel": "cli", **details},
    )


def _upload(args: argparse.Namespace) -> None:
    settings = get_settings()
    classification = Classification(args.classification)
    check_upload(classification)
    data = Path(args.file).read_bytes()
    filename = Path(args.file).name
    pdf = to_pdf(data, filename, settings)
    read_pdf(pdf)
    original_sha256 = hashlib.sha256(data).hexdigest()
    sha256 = hashlib.sha256(pdf).hexdigest()
    store = FileStore(settings.storage_root)
    store.put(settings.tenant_id, original_sha256, data)
    store.put(settings.tenant_id, sha256, pdf)
    with Database(settings).tenant(settings.tenant_id) as connection:
        version = add_version(
            connection,
            settings.tenant_id,
            args.id,
            args.title,
            args.group,
            classification,
            sha256,
            filename,
            len(data),
            args.actor,
            original_sha256,
            filename,
        )
        record_event(
            connection,
            _event(args.actor, "document.uploaded", f"document:{args.id}:v{version.version}"),
        )
    print(version.model_dump_json(indent=2))


def _approve(args: argparse.Namespace) -> None:
    settings = get_settings()
    approver = User(
        id=args.actor,
        tenant_id=settings.tenant_id,
        name=args.actor,
        roles=frozenset({settings.document_approver_role}),
    )
    with Database(settings).tenant(settings.tenant_id) as connection:
        record = get_version(connection, args.id, args.version)
        if record is None:
            raise SystemExit("Không tìm thấy phiên bản tài liệu")
        check_approval(record, approver, settings.separate_approver)
        set_version_status(connection, args.id, args.version, "approved", approved_by=args.actor)
        record_event(
            connection,
            _event(args.actor, "document.approved", f"document:{args.id}:v{args.version}"),
        )
    run_ingestion(settings.tenant_id, args.id, args.version)
    with Database(settings).tenant(settings.tenant_id) as connection:
        indexed = get_version(connection, args.id, args.version)
    print(indexed.model_dump_json(indent=2) if indexed else "")


def _verify_audit(_: argparse.Namespace) -> None:
    settings = get_settings()
    with Database(settings).tenant(settings.tenant_id) as connection:
        records = tenant_records(connection, settings.tenant_id)
    broken = first_broken_record(records)
    print(
        f"{len(records)} bản ghi; "
        + ("chuỗi nguyên vẹn" if broken is None else f"hỏng tại {broken}")
    )
    if broken is not None:
        raise SystemExit(1)


def _evaluate(args: argparse.Namespace) -> None:
    settings = get_settings()
    questions = load_questions(Path(args.questions).read_bytes())
    hr_count = sum(1 for q in questions if q.assistant == "hr")
    judge = 1 if args.judge else 0
    # HR routing is one call; policy answers add the knowledge flow (counted as worst case).
    policy = sum(1 for q in questions if q.assistant == "hr" and q.expected_kind == "policy")
    knowledge = len(questions) - hr_count
    calls = knowledge * (CALLS_PER_QUESTION + judge) + hr_count * (1 + judge)
    calls += policy * CALLS_PER_QUESTION
    print(
        f"{len(questions)} câu hỏi ({hr_count} câu HR), khoảng {calls} lượt gọi mô hình/embedding."
    )
    if not args.yes:
        print("Thêm --yes để chạy.")
        return
    chat = StructuredChat(settings)
    expander = GatewayQueryExpander(chat) if settings.query_expansion else None
    hr_assistant = build_assistant(settings) if hr_count else None
    results = evaluate(
        questions,
        settings,
        get_retriever(),
        GatewayAnswerWriter(chat),
        expander,
        chat if args.judge else None,
        args.page_tolerance,
        hr_assistant,
    )
    summary = summarize(results)
    report = {
        "summary": summary.model_dump(),
        "results": [r.model_dump(mode="json") for r in results],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(summary.model_dump_json(indent=2))
    print(f"Chi tiết: {output}")


def _report_template(args: argparse.Namespace) -> None:
    Path(args.output).write_bytes(report_template())
    print(f"Đã tạo biểu mẫu {args.output}")


def _briefing(args: argparse.Namespace) -> None:
    settings = get_settings()
    db = Database(settings)
    if args.send:
        deliveries = run_daily_briefing(
            settings, db, settings.tenant_id, datetime.now(UTC), force=args.force
        )
        for delivery in deliveries:
            print(delivery.model_dump_json())
        return
    day = date.fromisoformat(args.day) if args.day else report_day(datetime.now(UTC))
    chat = StructuredChat(settings) if settings.briefing_commentary else None
    print(briefing_text(compute_briefing(settings, db, settings.tenant_id, day, chat)))


def _reconcile(args: argparse.Namespace) -> None:
    settings = get_settings()
    catalog = load_catalog(settings.metric_catalog_path)
    data = Path(args.file).read_bytes()
    known = {m.code for m in catalog.metrics}
    manual = parse_report(
        data, Path(args.file).name, hashlib.sha256(data).hexdigest(), known, date.today()
    ).values
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    manual = tuple(v for v in manual if start <= v.period <= end)
    with Database(settings).tenant(settings.tenant_id) as connection:
        system = metric_values(connection, start, end)
    rows = reconcile(system, manual, Decimal(args.tolerance))
    failed = [r for r in rows if r["ok"] != "True"]
    for row in failed:
        print(json.dumps(row, ensure_ascii=False))
    print(f"{len(rows) - len(failed)}/{len(rows)} giá trị khớp (sai lệch < {args.tolerance}%).")
    if failed:
        raise SystemExit(1)


def _backup(args: argparse.Namespace) -> None:
    manifest = backup(get_settings(), Path(args.target))
    print(manifest.model_dump_json(indent=2))


def _restore_test(args: argparse.Namespace) -> None:
    result = restore_drill(get_settings(), Path(args.source))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["tables_match"]:
        raise SystemExit(1)


def _restore(args: argparse.Namespace) -> None:
    if not args.yes:
        raise SystemExit("Khôi phục sẽ ghi đè dữ liệu hiện tại. Thêm --yes để xác nhận.")
    manifest = restore(get_settings(), Path(args.source))
    print(f"Đã khôi phục bản sao lưu lúc {manifest.created_at:%d/%m/%Y %H:%M} UTC.")


def _export_tenant(args: argparse.Namespace) -> None:
    counts = export_tenant(get_settings(), args.tenant, Path(args.target))
    print(json.dumps(counts, ensure_ascii=False, indent=2))


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(prog="hydro")
    commands = parser.add_subparsers(required=True)

    upload = commands.add_parser("upload", help="Tải tài liệu PDF lên (chờ phê duyệt)")
    upload.add_argument("file")
    upload.add_argument("--id", required=True)
    upload.add_argument("--title", required=True)
    upload.add_argument("--group", required=True)
    upload.add_argument(
        "--classification", choices=[c.value for c in Classification], default="allowed"
    )
    upload.add_argument("--as", dest="actor", required=True, help="Mã người tải lên")
    upload.set_defaults(handler=_upload)

    approve = commands.add_parser("approve", help="Phê duyệt và lập chỉ mục một phiên bản")
    approve.add_argument("id")
    approve.add_argument("version", type=int)
    approve.add_argument("--as", dest="actor", required=True, help="Mã người phê duyệt")
    approve.set_defaults(handler=_approve)

    verify = commands.add_parser("verify-audit", help="Kiểm tra chuỗi băm nhật ký kiểm toán")
    verify.set_defaults(handler=_verify_audit)

    evaluation = commands.add_parser("evaluate", help="Chấm bộ câu hỏi nghiệm thu")
    evaluation.add_argument("questions")
    evaluation.add_argument("--judge", action="store_true", help="Chấm nội dung bằng LLM")
    evaluation.add_argument("--page-tolerance", type=int, default=1)
    evaluation.add_argument("--output", default="storage/eval/report.json")
    evaluation.add_argument("--yes", action="store_true")
    evaluation.set_defaults(handler=_evaluate)

    template = commands.add_parser("report-template", help="Tạo biểu mẫu báo cáo vận hành")
    template.add_argument("output")
    template.set_defaults(handler=_report_template)

    daily = commands.add_parser("briefing", help="Xem hoặc gửi bản tin điều hành")
    daily.add_argument("--day", help="Ngày báo cáo YYYY-MM-DD (mặc định: hôm qua)")
    daily.add_argument("--send", action="store_true", help="Gửi theo danh sách người nhận")
    daily.add_argument("--force", action="store_true", help="Gửi lại dù đã gửi trong ngày")
    daily.set_defaults(handler=_briefing)

    check = commands.add_parser("reconcile", help="Đối chiếu với báo cáo thủ công")
    check.add_argument("file")
    check.add_argument("--start", required=True)
    check.add_argument("--end", required=True)
    check.add_argument("--tolerance", default="1")
    check.set_defaults(handler=_reconcile)

    save = commands.add_parser("backup", help="Sao lưu cơ sở dữ liệu, vector và tệp")
    save.add_argument("target")
    save.set_defaults(handler=_backup)

    drill = commands.add_parser("restore-test", help="Thử khôi phục vào bản sao tạm và đối chiếu")
    drill.add_argument("source")
    drill.set_defaults(handler=_restore_test)

    back = commands.add_parser("restore", help="Khôi phục đè lên dữ liệu hiện tại")
    back.add_argument("source")
    back.add_argument("--yes", action="store_true")
    back.set_defaults(handler=_restore)

    export = commands.add_parser("export-tenant", help="Xuất toàn bộ dữ liệu của một đơn vị")
    export.add_argument("tenant")
    export.add_argument("target")
    export.set_defaults(handler=_export_tenant)

    args = parser.parse_args()
    try:
        args.handler(args)
    except (BackupError, ConversionFailed, ValueError) as exc:
        raise SystemExit(f"Lỗi: {exc}") from exc


if __name__ == "__main__":
    main()
