"""Download the DataCo supply chain dataset (CC BY 4.0) from Mendeley Data into raw/."""
import hashlib
import sys
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "raw"
URL = ("https://data.mendeley.com/public-files/datasets/8gx2fvg2k6/files/"
       "72784be5-36d3-44fe-b75d-0edbf1999f65/file_downloaded")
FILE = RAW / "DataCoSupplyChainDataset.csv"
UTF8 = RAW / "orders_utf8.csv"
SHA256 = "fa6d022ed437155e1a2f0378710602848703c8a7f203f7ff5d77805bf8480aa6"


def main() -> None:
    RAW.mkdir(exist_ok=True)
    if not FILE.exists():
        request = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request) as response, FILE.open("wb") as out:
            while chunk := response.read(1 << 20):
                out.write(chunk)
    digest = hashlib.sha256(FILE.read_bytes()).hexdigest()
    if digest != SHA256:
        sys.exit(f"{FILE.name}: checksum {digest} does not match the expected file")
    # The file is Latin-1 and holds characters DuckDB's reader rejects, so re-encode it.
    UTF8.write_text(FILE.read_text(encoding="latin-1"), encoding="utf-8")
    print(f"{UTF8.name} ready")


if __name__ == "__main__":
    main()
