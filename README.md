# Hydro Assistant

Trợ lý AI cho nhà máy thủy điện, Giai đoạn 1: trợ lý tri thức vận hành – kỹ thuật, bảng điều hành và bản tin 6h30, trợ lý HR – hành chính. Kế hoạch chi tiết: [PLAN.md](PLAN.md).

## Chạy thử

```bash
uv sync
cp .env.example .env            # điền mật khẩu và địa chỉ LLM gateway
docker compose up -d qdrant     # thêm postgres, keycloak... khi cần
uv run pytest -q                # test không cần dịch vụ ngoài
uv run python -m hydro.cli ingest tai-lieu.pdf --id QT-VH-01 \
    --title "Quy trình vận hành tổ máy" --group van_hanh --approved
uv run uvicorn hydro.api.app:app --reload
```

## Kiểm tra chất lượng

```bash
uv run ruff check . && uv run ruff format --check . && uv run basedpyright && uv run pytest -q
```
