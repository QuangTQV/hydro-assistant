import json
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from hydro.adapters.provider import ProviderConfigError, chat_access, embedding_access, v1_root
from hydro.config import Settings


def _credential_dir(root: Path, key: str = "secret-key") -> Path:
    fernet = Fernet.generate_key()
    (root / "public.key").write_bytes(fernet)
    (root / "private.key").write_bytes(Fernet(fernet).encrypt(key.encode()))
    (root / "llm_key.json").write_text(
        json.dumps(
            {
                "openai": {
                    "api_base": "https://res.services.ai.azure.com",
                    "deployment": "gpt-mini",
                    "public_key_file": "public.key",
                    "private_key_file": "private.key",
                }
            }
        )
    )
    return root


def test_v1_root_normalizes_known_suffixes() -> None:
    assert v1_root("https://r.openai.azure.com/") == "https://r.openai.azure.com/openai/v1"
    assert v1_root("https://r/openai/v1/responses") == "https://r/openai/v1"


def test_credential_directory_supplies_endpoint_key_and_deployment(tmp_path: Path) -> None:
    settings = Settings.model_validate({"credential_dir": str(_credential_dir(tmp_path))})
    access, model = chat_access(settings)
    assert access.base_url == "https://res.services.ai.azure.com/openai/v1"
    assert access.headers() == {"api-key": "secret-key"}
    assert model == "gpt-mini"
    assert "secret-key" not in repr(access)
    assert embedding_access(settings).base_url == access.base_url


def test_key_path_outside_the_directory_is_refused(tmp_path: Path) -> None:
    (tmp_path / "creds").mkdir()
    root = _credential_dir(tmp_path / "creds")
    data = json.loads((root / "llm_key.json").read_text())
    data["openai"]["private_key_file"] = "../stolen.key"
    (root / "llm_key.json").write_text(json.dumps(data))
    with pytest.raises(ProviderConfigError):
        chat_access(Settings.model_validate({"credential_dir": str(root)}))


def test_plain_settings_require_a_model_name() -> None:
    with pytest.raises(ProviderConfigError):
        chat_access(Settings.model_validate({"llm_answer_model": ""}))
