"""Endpoint and key of the OpenAI-compatible model provider (LLM gateway, Azure OpenAI v1, ...).

Keys can come from the environment or from an encrypted credential directory holding
`llm_key.json` and two Fernet files. The decrypted key stays inside this adapter's objects.
"""

from pathlib import Path
from typing import Literal

import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from hydro.config import Settings


class ProviderConfigError(RuntimeError):
    """The provider credential is missing, unreadable or malformed."""


class ProviderAccess(BaseModel):
    model_config = ConfigDict(frozen=True)

    base_url: str
    api_key: SecretStr
    auth_header: Literal["authorization", "api-key"]

    def headers(self) -> dict[str, str]:
        key = self.api_key.get_secret_value()
        if self.auth_header == "api-key":
            return {"api-key": key}
        return {"Authorization": f"Bearer {key}"}

    def client(self, timeout: float) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, headers=self.headers(), timeout=timeout)


class _CredentialEntry(BaseModel):
    api_base: str
    deployment: str
    public_key_file: str
    private_key_file: str


class _CredentialFile(BaseModel):
    openai: _CredentialEntry


class _DirectoryCredential(BaseModel):
    model_config = ConfigDict(frozen=True)

    access: ProviderAccess
    deployment: str


def v1_root(api_base: str) -> str:
    """`https://<resource>/openai/v1` from a resource, v1, Responses or embeddings URL."""
    base = api_base.rstrip("/")
    for suffix in ("/responses", "/embeddings", "/chat/completions"):
        base = base.removesuffix(suffix)
    return base if base.endswith("/openai/v1") else base + "/openai/v1"


def _directory_credential(directory: Path) -> _DirectoryCredential:
    root = directory.resolve()
    try:
        entry = _CredentialFile.model_validate_json((root / "llm_key.json").read_text()).openai
    except (OSError, ValidationError) as exc:
        raise ProviderConfigError("Credential directory has no valid llm_key.json") from exc
    public = (root / entry.public_key_file).resolve()
    private = (root / entry.private_key_file).resolve()
    if not public.is_relative_to(root) or not private.is_relative_to(root):
        raise ProviderConfigError("Credential key path escapes its directory")
    try:
        key = Fernet(public.read_bytes().strip()).decrypt(private.read_bytes()).decode().strip()
    except (OSError, InvalidToken, ValueError) as exc:
        raise ProviderConfigError("Unable to decrypt the provider key") from exc
    access = ProviderAccess(
        base_url=v1_root(entry.api_base), api_key=SecretStr(key), auth_header="api-key"
    )
    return _DirectoryCredential(access=access, deployment=entry.deployment)


def chat_access(settings: Settings) -> tuple[ProviderAccess, str]:
    """Access and model name for chat completions."""
    if settings.credential_dir is not None:
        credential = _directory_credential(settings.credential_dir)
        return credential.access, settings.llm_answer_model or credential.deployment
    if not settings.llm_answer_model:
        raise ProviderConfigError("HYDRO_LLM_ANSWER_MODEL is required without a credential dir")
    access = ProviderAccess(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        auth_header=settings.llm_auth_header,
    )
    return access, settings.llm_answer_model


def embedding_access(settings: Settings) -> ProviderAccess:
    if settings.credential_dir is not None:
        return _directory_credential(settings.credential_dir).access
    return ProviderAccess(
        base_url=settings.embedding_base_url,
        api_key=settings.embedding_api_key,
        auth_header=settings.llm_auth_header,
    )
