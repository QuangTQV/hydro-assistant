"""Load the metric catalog configuration file."""

from pathlib import Path

from pydantic import ValidationError

from hydro.models.operations import MetricCatalog


class CatalogInvalid(ValueError):
    """The metric catalog file is missing or malformed."""


def load_catalog(path: Path) -> MetricCatalog:
    try:
        catalog = MetricCatalog.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as exc:
        raise CatalogInvalid(f"Cannot load metric catalog {path}") from exc
    codes = [m.code for m in catalog.metrics]
    if len(codes) != len(set(codes)):
        raise CatalogInvalid("Metric codes must be unique")
    return catalog
