"""Read-only SQL guard: one SELECT, allowlisted tables and functions, read-only connection.

Adapted from the guard in ../loan-default-ai-sql-audit. The model's SQL never runs unless it
passes validate(), and even then it runs on a read-only DuckDB connection with external
access turned off, a row cap and a time limit."""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from threading import Timer

import duckdb
from sqlglot import exp, parse
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import traverse_scope

ALLOWED_FUNCTIONS = {
    "ABS", "AND", "AVG", "BOOL_AND", "BOOL_OR", "CAST", "CEIL", "COALESCE", "COUNT",
    "COUNT_IF", "DATE_DIFF", "DATE_TRUNC", "EXISTS", "EXTRACT", "FLOOR",
    "GREATEST", "IF", "LEAST", "LOWER", "MAX", "MIN", "MONTH", "NULLIF", "OR",
    "ROUND", "SIGN", "STRFTIME", "SUBSTRING", "SUM", "TIMESTAMP_TRUNC", "TRIM", "TRY_CAST",
    "UPPER", "YEAR", "DATE_PART", "QUARTER", "DAY", "STDDEV", "STDDEV_SAMP", "MEDIAN",
    "ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD", "FIRST_VALUE", "LAST_VALUE",
    "POWER", "POW", "SQRT", "LN", "EXP", "ARG_MAX", "ARG_MIN", "CONCAT", "LIKE", "ILIKE",
    "IN", "BETWEEN", "NOT", "MOD", "DIV", "LENGTH", "REPLACE", "STARTS_WITH", "STRPOS",
    "MAKE_DATE", "DATE_ADD", "DATE_SUB", "INTERVAL", "STRUCT", "TRY_DIVIDE", "QUANTILE_CONT",
    "CORR", "FIRST", "LAST", "ANY_VALUE", "LIST", "STRING_AGG", "GROUP_CONCAT",
}
ALLOWED_RELATIONS = {
    "fact_credit_monthly", "dim_sector", "fact_npa_bank_group", "fact_npa_sector_mix", "fact_npa_fsr",
    "v_credit_latest", "v_segment_share", "metric_definitions", "dq_results",
}
BLOCKED_NODES = {
    "Command", "Into", "Lambda", "Lateral", "Parameter", "Pivot",
    "Placeholder", "Pragma", "Unnest",
}


class QueryError(Exception):
    pass


def validate(sql, relations=ALLOWED_RELATIONS):
    if not sql or len(sql) > 12_000 or "\x00" in sql:
        raise QueryError("Expected one analytical SELECT of at most 12,000 characters.")
    try:
        statements = [statement for statement in parse(sql, read="duckdb") if statement]
        if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
            raise QueryError("Only one SELECT statement is allowed.")
        tree = statements[0]
        if any(with_.args.get("recursive") for with_ in tree.find_all(exp.With)):
            raise QueryError("Recursive queries are disabled.")
        if any(type(node).__name__ in BLOCKED_NODES for node in tree.walk()):
            raise QueryError("The query uses syntax outside the analytical subset.")
        for function in tree.find_all(exp.Func):
            if isinstance(function, exp.Case):
                continue
            name = function.name.upper() if isinstance(function, exp.Anonymous) else function.sql_name()
            if name not in ALLOWED_FUNCTIONS:
                raise QueryError(f"Function {name} is unavailable.")
        referenced = set()
        for scope in traverse_scope(tree):
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table):
                    if source.catalog or not isinstance(source.this, exp.Identifier):
                        raise QueryError("Relations must be named tables or views.")
                    referenced.add(id(source))
                    qualified = ".".join(part.lower() for part in (source.db, source.name) if part)
                    if qualified not in relations:
                        raise QueryError("Query references a relation outside this run's schema.")
        if not referenced or any(
            not isinstance(table.this, exp.Identifier) for table in tree.find_all(exp.Table)
        ):
            raise QueryError("Use a named relation from the supplied schema.")
        return tree.sql(dialect="duckdb", comments=False)
    except (SqlglotError, RecursionError) as exc:
        raise QueryError("Could not parse the result as DuckDB SQL.") from exc


def json_cell(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def run_query(database: Path, sql, relations=ALLOWED_RELATIONS, cap=500, timeout=6):
    normalized = validate(sql, relations)
    with duckdb.connect(
        str(database),
        read_only=True,
        config={
            "enable_external_access": "false",
            "autoload_known_extensions": "false",
            "autoinstall_known_extensions": "false",
            "memory_limit": "256MB",
            "threads": "1",
            "max_temp_directory_size": "0GB",
        },
    ) as conn:
        timer = Timer(timeout, conn.interrupt)
        timer.daemon = True
        timer.start()
        try:
            result = conn.execute(f"SELECT * FROM ({normalized}) AS answer LIMIT ?", [cap + 1])
            columns = [column[0] for column in result.description]
            rows = [[json_cell(cell) for cell in row] for row in result.fetchall()]
        except duckdb.InterruptException as exc:
            raise QueryError("The query exceeded the execution time limit.") from exc
        except duckdb.Error as exc:
            raise QueryError(str(exc)) from exc
        finally:
            timer.cancel()
            timer.join()
    if len(rows) > cap:
        raise QueryError(f"The result exceeds {cap} rows. Add a filter or aggregate the rows.")
    return {"columns": columns, "rows": rows, "executed_sql": normalized}
