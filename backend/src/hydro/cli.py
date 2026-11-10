"""Local operator commands: ingest an approved PDF into the knowledge index.

Example:
    uv run python -m hydro.cli ingest quy-trinh.pdf --id QT-VH-01 --title "Quy trình vận hành" \
        --group van_hanh --approved
"""

import argparse
import logging
from pathlib import Path

from qdrant_client import QdrantClient

from hydro.adapters.embeddings import Embedder
from hydro.adapters.vector_index import ChunkIndex
from hydro.config import get_settings
from hydro.models.documents import Classification, DocumentMeta
from hydro.workers.ingest import file_sha256, ingest_pdf


def _ingest(args: argparse.Namespace) -> None:
    settings = get_settings()
    data = Path(args.file).read_bytes()
    meta = DocumentMeta(
        id=args.id,
        tenant_id=settings.tenant_id,
        title=args.title,
        group=args.group,
        classification=Classification(args.classification),
        version=args.version,
        sha256=file_sha256(data),
        approved=args.approved,
    )
    embedder = Embedder(settings)
    client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None,
    )
    index = ChunkIndex(client, settings.qdrant_collection, embedder.dimension)
    report = ingest_pdf(data, meta, settings, embedder, index)
    print(report.model_dump_json(indent=2))


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(prog="hydro")
    commands = parser.add_subparsers(required=True)
    ingest = commands.add_parser("ingest", help="Nạp một tài liệu PDF đã được phê duyệt")
    ingest.add_argument("file")
    ingest.add_argument("--id", required=True)
    ingest.add_argument("--title", required=True)
    ingest.add_argument("--group", required=True)
    ingest.add_argument(
        "--classification", choices=[c.value for c in Classification], default="allowed"
    )
    ingest.add_argument("--version", type=int, default=1)
    ingest.add_argument("--approved", action="store_true")
    ingest.set_defaults(handler=_ingest)
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
