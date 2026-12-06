# Run live SQL and reproduce the audit

## Local model

The recorded audit used [Qwen2.5-Coder-3B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct-GGUF/tree/f74adce6aa16316c625447af059dbebe4983757c) with [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13026). Download the GGUF file for that revision. Start a local server:

```bash
llama-server --model /path/to/qwen2.5-coder-3b-instruct-q4_k_m.gguf \
  --alias qwen2.5-coder-3b-instruct-q4_k_m --host 127.0.0.1 --port 8080 \
  --ctx-size 6144 --parallel 3 --no-ui
```

If Metal cannot initialize, append `--device none --n-gpu-layers 0` to use CPU inference. From the project root, with the virtual environment active:

```bash
export SQL_MODEL_BASE_URL=http://127.0.0.1:8080/v1
export SQL_MODEL_NAME=qwen2.5-coder-3b-instruct-q4_k_m
python -m streamlit run app/streamlit_app.py
```

Run the audit after building the DuckDB file and installing the full project requirements:

```bash
python -m src.audit --out reports/audit-rerun --workers 3 \
  --backend "llama.cpp b13026" --model-revision f74adce6aa16316c625447af059dbebe4983757c
```

The runner creates a fresh output folder and records both runs. Compare each failing result with the answer key before assigning its primary error. Save the review as JSON using the structure of `audit/reviews.json` and generate a scoreboard:

```bash
python -m src.score_audit --run reports/audit-rerun --reviews /path/to/new-reviews.json
```

Temperature zero requests greedy generation. Different backends or quantizations can still change the output. Save the raw responses and compare both error kinds before reporting a new score.

## App controls

- The app exposes only four precomputed aggregate tables from a separate database. The runtime accepts a single validated DuckDB SELECT, uses a read-only connection with external access and extension autoload disabled, applies a six-second query timer, and returns at most 200 rows.
- Live generation sends the provided question and public aggregate schema to the configured endpoint. The query builder and saved examples work without a model or credentials.
- Configure a provider in the host's private secrets or environment. The example in `.streamlit/secrets.example.toml` lists the names. With a paid provider, set a spending limit on the account and verify it before enabling public generation. The app caps output tokens and defaults to a global 40 live requests per UTC day, with at least three seconds between attempts.
- `SQL_USAGE_DB` should point to persistent storage for the SQLite usage counter. Use one app instance per database file. An ephemeral filesystem can reset the count after a restart. For a host without persistent storage, keep free-form generation off until a durable limiter or provider-side quota is available.
- `CREDIT_LOCAL_DRILLDOWN=1` enables the optional dashboard drill-down after the local risk pipeline writes `data/holdout_accounts.csv`. The Ask tab still queries aggregates. Leave this setting off in public deployments.
- On Streamlit Community Cloud, select `loan-default-ai-sql-audit/app/streamlit_app.py` for a project in the portfolio repo and choose Python 3.12. The app's adjacent requirements file contains the app dependencies. Enter provider credentials in Advanced settings if live generation has been approved.
- Review the portfolio drafts and public aggregate files before pushing to a branch that auto-deploys.

[Streamlit secrets documentation](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)
