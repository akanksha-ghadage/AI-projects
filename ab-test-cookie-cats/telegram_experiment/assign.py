"""Randomly split Telegram subscribers into two alert formats (A and B).

Assignment is a salted hash of the subscriber id, so it is:
  * random with respect to anything about the subscriber,
  * stable (a subscriber always gets the same format, even if you re-run the script),
  * reproducible (anyone with the salt can check it).

Usage:
    python telegram_experiment/assign.py subscribers.csv assignments.csv --salt mandi-alert-v1

`subscribers.csv` needs one column: subscriber_id (the Telegram chat id).
"""
import argparse
import hashlib
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import abtest as ab  # noqa: E402


def variant_for(subscriber_id, salt: str) -> str:
    h = hashlib.sha256(f"{salt}:{subscriber_id}".encode()).hexdigest()
    return "A" if int(h[:8], 16) % 2 == 0 else "B"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("subscribers")
    ap.add_argument("out")
    ap.add_argument("--salt", default="mandi-alert-v1", help="Change the salt for every new experiment.")
    args = ap.parse_args()

    subs = pd.read_csv(args.subscribers)
    subs = subs.drop_duplicates("subscriber_id")
    subs["variant"] = subs.subscriber_id.map(lambda s: variant_for(s, args.salt))
    subs.to_csv(args.out, index=False)

    counts = subs.variant.value_counts().reindex(["A", "B"], fill_value=0)
    _, p = ab.srm_test(counts.tolist())
    print(f"Assigned {len(subs)} subscribers: A = {counts['A']}, B = {counts['B']} (balance check p = {p:.2f})")


if __name__ == "__main__":
    main()
