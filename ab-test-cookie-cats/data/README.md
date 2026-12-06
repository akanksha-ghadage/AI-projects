# Data

`cookie_cats.csv`: the public Cookie Cats A/B test dataset (Tactile Entertainment), as published on Kaggle ("Mobile Games A/B Testing - Cookie Cats") and in the DataCamp project of the same name. 90,189 rows, one per player who installed the game during the test.

| Column | Meaning |
|---|---|
| `userid` | Unique player id |
| `version` | `gate_30` (control) or `gate_40` (treatment) |
| `sum_gamerounds` | Rounds played in the first 14 days after install |
| `retention_1` | Did the player come back 1 day after install? |
| `retention_7` | Did the player come back 7 days after install? |
