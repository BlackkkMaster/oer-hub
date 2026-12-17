from io import BytesIO
from pathlib import Path

from docx import Document
from pypdf import PdfReader

MAX_INDEX_BYTES = 50 * 1024 * 1024
MAX_INDEX_CHARS = 1_000_000


def extract_search_text(file_name, content):
    if not content or len(content) > MAX_INDEX_BYTES:
        return ""
    suffix = Path(file_name).suffix.lower()
    try:
        if suffix == ".pdf":
            reader = PdfReader(BytesIO(content))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif suffix == ".docx":
            document = Document(BytesIO(content))
            paragraphs = [paragraph.text for paragraph in document.paragraphs]
            cells = [
                cell.text
                for table in document.tables
                for row in table.rows
                for cell in row.cells
            ]
            text = "\n".join(paragraphs + cells)
        elif suffix in {".txt", ".md", ".csv", ".py", ".sql", ".tex"}:
            text = content.decode("utf-8", errors="replace")
        else:
            return ""
    except Exception:
        return ""
    return text[:MAX_INDEX_CHARS]


def index_local_material(material):
    if not material.file:
        return
    material.file.open("rb")
    try:
        text = extract_search_text(material.file.name, material.file.read())
    finally:
        material.file.close()
    material.search_text = text
    material.save(update_fields=["search_text"])
