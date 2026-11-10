"""Runtime configuration. Every endpoint, credential and limit comes from the environment."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HYDRO_", env_file=".env", extra="ignore")

    tenant_id: str = "default"
    environment: Literal["production", "development"] = "production"
    # "dev" trusts X-Dev-User / X-Dev-Roles headers; it is refused outside development.
    auth_mode: Literal["oidc", "dev"] = "oidc"

    # Admin connection (migrations). The app switches to the non-owner role `hydro_app` in
    # every transaction so row-level security applies.
    database_url: SecretStr = SecretStr("postgresql+psycopg://hydro@127.0.0.1:5433/hydro")
    storage_root: Path = Path("storage")
    redis_url: str = "redis://127.0.0.1:6380/0"
    # Run background tasks inline (tests and single-process development).
    tasks_inline: bool = False

    document_admin_role: str = "quan_tri_tai_lieu"
    document_approver_role: str = "phe_duyet_tai_lieu"
    separate_approver: bool = True
    upload_max_bytes: int = Field(default=200 * 1024 * 1024, ge=1024)

    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "knowledge_chunks"

    # Optional encrypted credential directory (llm_key.json + Fernet key files). When set, the
    # endpoint and key of both chat and embeddings come from it and the plain keys are ignored.
    credential_dir: Path | None = None

    llm_base_url: str = "http://127.0.0.1:4000/v1"
    llm_auth_header: Literal["authorization", "api-key"] = "authorization"
    llm_reasoning_effort: Literal["none", "minimal", "low", "medium", "high"] | None = None
    llm_max_output_tokens: int = Field(default=4000, ge=256)
    llm_api_key: SecretStr = SecretStr("")
    llm_answer_model: str = ""
    llm_timeout_seconds: float = Field(default=50.0, gt=0)

    embedding_base_url: str = "http://127.0.0.1:4000/v1"
    embedding_api_key: SecretStr = SecretStr("")
    embedding_model: str = "bge-m3"
    embedding_dimension: int = Field(default=1024, gt=0)
    embedding_batch_size: int = Field(default=32, gt=0)

    oidc_issuer: str = "http://127.0.0.1:8080/realms/hydro"
    oidc_audience: str = "hydro-api"
    # Reject tokens whose authentication did not include OTP (amr claim), so every API call is
    # backed by MFA even if a realm setting is changed by mistake.
    oidc_require_mfa: bool = True

    # Role name -> document groups that role may read. Applied inside the search query.
    role_groups: dict[str, list[str]] = Field(default_factory=dict)

    ocr_enabled: bool = True
    ocr_command: str = "tesseract"
    ocr_languages: str = "vie+eng"
    # Page segmentation 4 keeps label/value rows of specification tables on one line, which
    # mode 3 splits into separate columns; prose pages read the same in both.
    ocr_page_segmentation: int = Field(default=4, ge=0, le=13)
    ocr_dpi: int = Field(default=300, ge=100, le=600)
    ocr_workers: int = Field(default=4, ge=1, le=32)
    ocr_timeout_seconds: float = Field(default=120.0, gt=0)

    # Pages next to the best hits are added to the context (procedures and tables span pages).
    neighbor_pages: int = Field(default=1, ge=0, le=3)
    neighbor_hits: int = Field(default=3, ge=0, le=10)
    context_max_chunks: int = Field(default=12, ge=1, le=40)

    # Operations dashboard and 6:30 briefing (Giải pháp 02).
    metric_catalog_path: Path = Path("config/metrics.json")
    operations_input_role: str = "nhap_so_lieu"
    briefing_hour: int = Field(default=6, ge=0, le=23)
    briefing_minute: int = Field(default=30, ge=0, le=59)
    briefing_commentary: bool = True
    briefing_email_recipients: list[str] = Field(default_factory=list)
    briefing_zalo_recipients: list[str] = Field(default_factory=list)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_sender: str = ""
    zalo_api_url: str = "https://openapi.zalo.me/v3.0/oa/message/cs"
    zalo_access_token: SecretStr = SecretStr("")
    # A TrueType font with Vietnamese glyphs (e.g. DejaVuSans.ttf) for PDF exports.
    pdf_font_path: Path | None = None

    # HR assistant (Giải pháp 03). The attendance connector uses a read-only account; the two
    # queries are written for the plant's attendance system during the survey and receive the
    # named parameters :employee_id, :year, :month_start and :month_end.
    hr_catalog_path: Path = Path("config/hr.json")
    attendance_database_url: SecretStr | None = None
    attendance_leave_sql: str = ""
    attendance_timesheet_sql: str = ""

    # Usage KPIs (YC 3.2.4) and the Zalo channel.
    kpi_roles: list[str] = Field(default_factory=lambda: ["lanh_dao", "quan_tri_he_thong"])
    licensed_accounts: int = Field(default=100, ge=1)
    zalo_app_id: str = ""
    zalo_oa_secret: SecretStr = SecretStr("")
    zalo_link_code_minutes: int = Field(default=10, ge=1, le=60)

    # Abuse and cost controls (YC 10.6): per-user request limits on AI endpoints and a daily
    # token threshold per tenant that raises an alert once per day.
    rate_limit_per_minute: int = Field(default=10, ge=1)
    rate_limit_per_day: int = Field(default=300, ge=1)
    daily_token_alert: int = Field(default=2_000_000, ge=1)
    alert_email_recipients: list[str] = Field(default_factory=list)

    # Malware scanning of every upload (YC 10.5) through clamd (INSTREAM). When required, uploads
    # are refused while the scanner is unreachable.
    clamav_host: str = ""
    clamav_port: int = 3310
    malware_scan_required: bool = True

    # Mask personal data in answers as well as in questions (YC 6.5.3, 10.7).
    mask_answer_output: bool = True

    # Office documents are converted to PDF so every citation has a real page number.
    office_convert_command: str = "soffice"
    office_convert_timeout_seconds: float = Field(default=180.0, gt=0)

    # Backups (YC 6.4 item 8): pg_dump/pg_restore must match the server major version.
    pg_dump_command: str = "pg_dump"
    pg_restore_command: str = "pg_restore"

    chunk_max_chars: int = Field(default=1800, ge=200)
    chunk_overlap_chars: int = Field(default=200, ge=0)
    query_expansion: bool = True
    # One model call ranks the fused candidates by relevance to the question before the cut.
    rerank: bool = True
    rerank_candidates: int = Field(default=20, ge=5, le=50)
    retrieval_limit: int = Field(default=8, ge=1, le=40)
    retrieval_prefetch: int = Field(default=40, ge=1, le=200)
    question_max_chars: int = Field(default=2000, ge=10)

    @model_validator(mode="after")
    def _dev_auth_only_in_development(self) -> "Settings":
        if self.auth_mode == "dev" and self.environment != "development":
            raise ValueError("HYDRO_AUTH_MODE=dev requires HYDRO_ENVIRONMENT=development")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
