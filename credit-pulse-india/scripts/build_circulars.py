"""Turn the RBI circular PDFs listed in data/raw/rbi_circulars/manifest.csv into page-tagged
chunks for search (data/rbi_circulars/chunks.json). Run: python -m scripts.build_circulars"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from pypdf import PdfReader

from src.rag import CHUNKS, chunk_pages

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "rbi_circulars"


def clean(text: str) -> str:
    text = text.replace(" ", " ")
    text = re.sub(r"-\n(\w)", r"\1", text)  # rejoin words hyphenated across lines
    return re.sub(r"\s+", " ", text).strip()


def main():
    chunks = []
    with open(RAW / "manifest.csv", newline="") as f:
        for row in csv.DictReader(f):
            pages = [clean(p.extract_text() or "") for p in PdfReader(RAW / row["file"]).pages]
            for page, text in chunk_pages(pages):
                chunks.append({"doc_id": row["doc_id"], "title": row["title"], "issued": row["issued"],
                               "url": row["url"], "page": page, "text": text})
            print(f"{row['doc_id']}: {len(pages)} pages")
    CHUNKS.parent.mkdir(parents=True, exist_ok=True)
    CHUNKS.write_text(json.dumps(chunks, indent=1, ensure_ascii=False))
    print(f"{len(chunks)} chunks -> {CHUNKS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
