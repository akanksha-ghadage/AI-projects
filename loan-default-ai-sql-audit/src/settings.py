from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORTS = ROOT / "reports"
DATABASE = DATA / "credit.duckdb"
SOURCE_ZIP = DATA / "uci-350.zip"
SOURCE_URL = "https://archive.ics.uci.edu/static/public/350/default+of+credit+card+clients.zip"
LIMIT_BANDS = ["Under 50k", "50k to under 100k", "100k to under 200k", "200k and above"]
DELAY_BANDS = ["0 months", "1 month", "2 months", "3+ months"]
