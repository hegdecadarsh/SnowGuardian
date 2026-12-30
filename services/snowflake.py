import snowflake.connector
import pandas as pd
from pathlib import Path


def test_connection(account, username, password) -> tuple[bool, str]:
    try:
        conn = snowflake.connector.connect(
            account=account, user=username, password=password,
            role="SYSADMIN", login_timeout=10
        )
        conn.close()
        return True, ""
    except Exception as e:
        return False, str(e)


def run_query(conn, sql: str) -> pd.DataFrame:
    cursor = conn.cursor()
    try:
        cursor.execute(sql)
        cols = [d[0].lower() for d in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=cols)
    finally:
        cursor.close()


class SnowflakeAuditRunner:
    def __init__(self, account, username, password, warehouse=None):
        self.conn = snowflake.connector.connect(
            account=account, user=username, password=password,
            role="SYSADMIN",
            warehouse=warehouse or None,
        )

    def run_all(self) -> dict:
        queries_dir = Path(__file__).parent.parent / "queries"
        results = {}

        query_map = {
            "warehouse_spend":    ("cost.sql",       "warehouse_spend"),
            "idle_warehouses":    ("cost.sql",       "idle_warehouses"),
            "long_queries":       ("cost.sql",       "long_queries"),
            "cost_spikes":        ("cost.sql",       "cost_spikes"),
            "unused_tables":      ("waste.sql",      "unused_tables"),
            "storage_growth":     ("waste.sql",      "storage_growth"),
            "governance_grants":  ("governance.sql", "governance_grants"),
            "no_autosuspend":     ("governance.sql", "no_autosuspend"),
        }

        sql_cache = {}
        for key, (file, section) in query_map.items():
            if file not in sql_cache:
                sql_cache[file] = (queries_dir / file).read_text()
            sql = _extract(sql_cache[file], section)
            try:
                results[key] = run_query(self.conn, sql)
            except Exception as e:
                print(f"Query {key} failed: {e}")
                results[key] = pd.DataFrame()

        self.conn.close()
        return results


def _extract(content: str, section: str) -> str:
    lines, capturing = [], False
    for line in content.split("\n"):
        if line.strip() == f"-- @{section}":
            capturing = True
            continue
        if line.strip().startswith("-- @") and capturing:
            break
        if capturing:
            lines.append(line)
    return "\n".join(lines).strip()