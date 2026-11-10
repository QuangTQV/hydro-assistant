# Hydro Assistant

Trợ lý AI cho nhà máy thủy điện, Giai đoạn 1:
- **01. Trợ lý tri thức vận hành – kỹ thuật:** hỏi – đáp có trích dẫn tên tài liệu và trang.
- **02. Bảng điều hành và bản tin 6h30.**
- **03. Trợ lý HR – hành chính:** kèm phiếu yêu cầu.

Kế hoạch và trạng thái: [PLAN.md](PLAN.md). Quy tắc code: [AGENTS.md](AGENTS.md).

## Chạy trên máy dev

```bash
uv sync
cp .env.example .env                       # điền mật khẩu, LLM, embedding (hoặc HYDRO_CREDENTIAL_DIR)
docker compose up -d postgres qdrant redis
uv run alembic upgrade head
HYDRO_ENVIRONMENT=development HYDRO_AUTH_MODE=dev HYDRO_TASKS_INLINE=true \
  uv run uvicorn hydro.api.app:app --reload
```

Giao diện web:

```bash
cd web && npm ci
NEXT_PUBLIC_AUTH_MODE=dev npm run dev        # http://localhost:3000, gọi API qua /api
```

Ở chế độ dev, người dùng được truyền qua các header `X-Dev-User`, `X-Dev-Roles` và `X-Dev-Employee`. Ngoài môi trường dev, ứng dụng dùng token OIDC (Keycloak, bắt buộc OTP):

```bash
docker compose up -d keycloak                    # nạp deploy/keycloak/hydro-realm.json
uv run python scripts/keycloak_mfa.py check      # kiểm tra bắt buộc OTP
uv run python scripts/keycloak_mfa.py report     # tài khoản chưa cài OTP
```

## Lệnh vận hành

```bash
uv run hydro upload quy-trinh.pdf --id QT-VH-01 --title "Quy trình vận hành" --group van_hanh --as admin1
uv run hydro approve QT-VH-01 1 --as lead1       # người duyệt phải khác người tải lên
uv run hydro evaluate eval/sample-questions.json --judge --yes
uv run hydro report-template mau-bao-cao.xlsx
uv run hydro briefing --day 2026-11-09           # xem bản tin; --send để gửi
uv run hydro reconcile bao-cao-thu-cong.xlsx --start 2026-11-01 --end 2026-11-30
uv run hydro verify-audit
uv run hydro backup /backups/2026-11-10          # CSDL + vector + tệp, manifest SHA-256
uv run hydro restore-test /backups/2026-11-10    # thử khôi phục vào bản sao tạm rồi đối chiếu
uv run hydro export-tenant default /export/default
```

`hydro evaluate` chấm cả câu kỹ thuật lẫn câu HR (`"assistant": "hr"`, `"expected_kind"`), ví dụ trong `eval/sample-hr-questions.json`. Lệnh luôn báo trước số lượt gọi mô hình; thêm `--yes` thì mới chạy.

## Triển khai bằng container

```bash
docker compose --profile app up -d --build       # hạ tầng + migrate, api, worker, beat, web
```

## Kiểm tra chất lượng

```bash
uv run ruff check . && uv run ruff format --check . && uv run basedpyright
HYDRO_TEST_DATABASE_URL=postgresql+psycopg://user:pass@127.0.0.1:5433/postgres uv run pytest -q
```

Test Postgres tự tạo một cơ sở dữ liệu tạm rồi xóa đi. Nếu không đặt `HYDRO_TEST_DATABASE_URL` thì các test này được bỏ qua.

## API chính

| Phân hệ | Đường dẫn |
|---|---|
| Tri thức | `POST /api/knowledge/ask` |
| Tài liệu | `POST /api/documents`, `POST /api/documents/{id}/versions/{v}/approve`, `POST /api/documents/{id}/withdraw`, `GET /api/documents`, `GET /api/documents/{id}/pages/{n}.png` |
| Điều hành | `POST /api/operations/reports`, `GET /api/operations/briefing`, `GET /api/operations/briefing/export.xlsx` và `export.pdf`, `GET /api/operations/metrics/{code}`, `GET /api/operations/sources/{sha256}` |
| HR | `POST /api/hr/ask`, `POST /api/tickets`, `GET /api/tickets`, `GET /api/tickets/{id}`, `POST /api/tickets/{id}/status` |
| Chung | `GET /api/me`, `POST /api/feedback`, `GET /api/kpi` |
| Zalo | `POST /api/zalo/link-code`, `POST /api/zalo/webhook` |
