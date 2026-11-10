"""Small builders shared by tests."""

from hydro.models.auth import User
from hydro.models.documents import Chunk, Classification, DocumentMeta

SHA = "a" * 64


def meta(**overrides: object) -> DocumentMeta:
    values: dict[str, object] = {
        "id": "QT-VH-01",
        "tenant_id": "default",
        "title": "Quy trình vận hành tổ máy",
        "group": "van_hanh",
        "classification": Classification.ALLOWED,
        "version": 1,
        "sha256": SHA,
        "approved": True,
    }
    values.update(overrides)
    return DocumentMeta.model_validate(values)


def chunk(text: str, page: int = 1, group: str = "van_hanh", doc: str = "QT-VH-01") -> Chunk:
    return Chunk(
        id=f"{doc}:v1:p{page}:0",
        tenant_id="default",
        document_id=doc,
        document_title=f"Tài liệu {doc}",
        version=1,
        group=group,
        page=page,
        part=0,
        section_path=("Chương 3", "Xử lý sự cố"),
        text=text,
    )


def user(*roles: str) -> User:
    return User(id="u1", tenant_id="default", name="Trưởng ca", roles=frozenset(roles))


def minimal_pdf(page_texts: list[str], outline: list[tuple[str, int]]) -> bytes:
    """A tiny PDF with one Helvetica text line per page and a flat outline (ASCII only)."""
    objects: list[str] = []
    page_count = len(page_texts)
    first_page = 3
    font = first_page + 2 * page_count
    outlines = font + 1
    kids = " ".join(f"{first_page + 2 * i} 0 R" for i in range(page_count))
    objects.append(f"<< /Type /Catalog /Pages 2 0 R /Outlines {outlines} 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>")
    for i, text in enumerate(page_texts):
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font} 0 R >> >> /Contents {first_page + 2 * i + 1} 0 R >>"
        )
        objects.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    items = [outlines + 1 + i for i in range(len(outline))]
    objects.append(
        f"<< /Type /Outlines /First {items[0]} 0 R /Last {items[-1]} 0 R /Count {len(items)} >>"
    )
    for i, (title, page) in enumerate(outline):
        links = f"/Parent {outlines} 0 R"
        if i > 0:
            links += f" /Prev {items[i - 1]} 0 R"
        if i < len(items) - 1:
            links += f" /Next {items[i + 1]} 0 R"
        objects.append(
            f"<< /Title ({title}) {links} /Dest [{first_page + 2 * (page - 1)} 0 R /Fit] >>"
        )
    out = "%PDF-1.4\n"
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out.encode("latin-1")))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out.encode("latin-1"))
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")
