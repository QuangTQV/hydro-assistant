"""Load the HR department and ticket category configuration."""

from pathlib import Path

from pydantic import ValidationError

from hydro.models.hr import HrCatalog


class HrCatalogInvalid(ValueError):
    """The HR catalog file is missing or inconsistent."""


def load_hr_catalog(path: Path) -> HrCatalog:
    try:
        catalog = HrCatalog.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as exc:
        raise HrCatalogInvalid(f"Cannot load HR catalog {path}") from exc
    departments = {d.code for d in catalog.departments}
    unknown = [c.code for c in catalog.categories if c.department not in departments]
    if unknown:
        raise HrCatalogInvalid(f"Categories with unknown department: {unknown}")
    if not any(c.code == "tu_van" for c in catalog.categories):
        raise HrCatalogInvalid("The catalog needs a 'tu_van' category for hand-offs")
    return catalog
