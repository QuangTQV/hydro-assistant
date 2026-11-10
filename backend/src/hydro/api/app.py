"""HTTP application: routes only; business rules live in services, IO in adapters."""

from fastapi import FastAPI
from pydantic import BaseModel

from hydro.api import channels, documents, hr, knowledge, kpi, operations
from hydro.api.deps import CurrentUser, SettingsDep
from hydro.services.knowledge import user_scope


class Profile(BaseModel):
    id: str
    name: str
    roles: list[str]
    employee_id: str | None
    can_upload_documents: bool
    can_approve_documents: bool
    can_load_reports: bool
    can_view_kpi: bool
    knowledge_groups: list[str]


def create_app() -> FastAPI:
    app = FastAPI(title="Hydro Assistant", version="0.1.0")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/me")
    def me(user: CurrentUser, settings: SettingsDep) -> Profile:
        """Who is signed in and which screens their roles open (the UI hides, the API enforces)."""
        roles = user.roles
        return Profile(
            id=user.id,
            name=user.name,
            roles=sorted(roles),
            employee_id=user.employee_id,
            can_upload_documents=settings.document_admin_role in roles,
            can_approve_documents=settings.document_approver_role in roles,
            can_load_reports=settings.operations_input_role in roles,
            can_view_kpi=bool(roles & set(settings.kpi_roles)),
            knowledge_groups=sorted(user_scope(user, settings.role_groups).groups),
        )

    app.include_router(knowledge.router)
    app.include_router(documents.router)
    app.include_router(operations.router)
    app.include_router(hr.router)
    app.include_router(kpi.router)
    app.include_router(channels.router)
    return app


app = create_app()
