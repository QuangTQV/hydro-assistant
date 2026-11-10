"""Bearer-token authentication against the OIDC provider (Keycloak: SSO + MFA live there)."""

from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, ValidationError

from hydro.config import Settings, get_settings
from hydro.models.auth import User

_bearer = HTTPBearer(auto_error=False)


class _RealmAccess(BaseModel):
    roles: list[str] = Field(default_factory=list)


class _Claims(BaseModel):
    sub: str
    name: str = ""
    preferred_username: str = ""
    tenant: str | None = None
    realm_access: _RealmAccess = Field(default_factory=_RealmAccess)


@lru_cache
def _jwks(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/protocol/openid-connect/certs")


def verify_token(token: str, settings: Settings) -> User:
    try:
        key = _jwks(settings.oidc_issuer).get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
        )
        claims = _Claims.model_validate(payload)
    except (jwt.PyJWTError, ValidationError) as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Phiên đăng nhập không hợp lệ") from exc
    return User(
        id=claims.sub,
        tenant_id=claims.tenant or settings.tenant_id,
        name=claims.name or claims.preferred_username,
        roles=frozenset(claims.realm_access.roles),
    )


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Cần đăng nhập")
    return verify_token(credentials.credentials, settings)
