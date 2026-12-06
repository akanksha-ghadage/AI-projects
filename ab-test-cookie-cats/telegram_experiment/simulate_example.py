"""Generate a SIMULATED send log so analyze.py can be tried before real data exists.

The numbers are made up. Do not report them as results.
    python telegram_experiment/simulate_example.py > telegram_experiment/example_send_log_SIMULATED.csv
"""
import sys

import numpy as np
import pandas as pd

rng = np.random.default_rng(2026)
n_subs, days = 300, 18
rows = []
for sid in range(1000, 1000 + n_subs):
    variant = "A" if rng.random() < 0.5 else "B"
    propensity = rng.beta(1.2, 8)                    # some people click a lot, most rarely
    lift = 1.25 if variant == "B" else 1.0           # B truly 25% better (relative)
    for d in range(days):
        rows.append((sid, variant, f"2026-12-{d + 1:02d}", int(rng.random() < min(propensity * lift, 1))))
pd.DataFrame(rows, columns=["subscriber_id", "variant", "sent_at", "clicked"]).to_csv(sys.stdout, index=False)
