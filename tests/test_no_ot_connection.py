"""Phase 1 safety rule: the code base must not contain any industrial-control protocol client."""

import ast
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = {
    "pymodbus",
    "pyModbusTCP",
    "minimalmodbus",
    "c104",
    "lib60870",
    "iec104",
    "opcua",
    "asyncua",
    "pycomm3",
    "snap7",
    "python-snap7",
    "cpppo",
    "pydnp3",
    "bacpypes",
}


def _name(requirement: str) -> str:
    for separator in "<>=!~;[ ":
        requirement = requirement.split(separator)[0]
    return requirement.strip().lower()


def test_no_industrial_protocol_dependency() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    requirements = list(project["project"]["dependencies"])
    for group in project.get("dependency-groups", {}).values():
        requirements.extend(group)
    names = {_name(r) for r in requirements}
    assert not names & {f.lower() for f in FORBIDDEN}


def test_no_industrial_protocol_import() -> None:
    forbidden = {f.lower().replace("-", "_") for f in FORBIDDEN}
    for path in (ROOT / "backend" / "src").rglob("*.py"):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                assert module.split(".")[0].lower() not in forbidden, f"{path}: {module}"
