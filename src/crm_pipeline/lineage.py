"""Column-level lineage parser.

Reads every SQL file in the pipeline, extracts CREATE TABLE … AS SELECT
patterns, and builds a directed acyclic graph (DAG) of column-level
dependencies: raw → staging → mart.

No external dependencies — uses regex-based parsing tuned to the SQL
patterns actually used in this project.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import SQL_DIR


# ── Layer classification ─────────────────────────────────────────────

def _layer(table: str) -> str:
    if table.startswith("raw_"):
        return "raw"
    if table.startswith("stg_") or table.startswith("dim_"):
        return "staging"
    if table.startswith("fact_"):
        return "mart"
    return "other"


# ── SQL parsing helpers ──────────────────────────────────────────────

_CREATE_RE = re.compile(
    r"CREATE\s+(?:TEMP\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s+AS\b",
    re.IGNORECASE,
)

_SELECT_COL_RE = re.compile(
    r"""
    (?:^|,)\s*                     # start or comma separator
    (?:
        # aliased expression:  <expr> AS <alias>
        (.+?)\s+AS\s+(\w+)
        |
        # bare column, possibly table-qualified:  t.col  or  col
        ((?:\w+\.)?\w+)
    )
    \s*(?=,|\s*$|\s*FROM\b)
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Match FROM / JOIN … table references
_TABLE_REF_RE = re.compile(
    r"(?:FROM|JOIN)\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?",
    re.IGNORECASE,
)


def _strip_comments(sql: str) -> str:
    """Remove SQL line comments."""
    return re.sub(r"--[^\n]*", "", sql)


def _extract_select_body(sql: str) -> str | None:
    """Return the outer-most SELECT…FROM body from a CREATE TABLE … AS SELECT."""
    # Find the final SELECT that feeds the CREATE TABLE
    # Walk backward from the last SELECT to handle CTEs
    upper = sql.upper()
    # Find all SELECT positions
    selects = [m.start() for m in re.finditer(r"\bSELECT\b", upper)]
    if not selects:
        return None

    # For the main table, we want the last top-level SELECT (after any CTEs)
    # Heuristic: find the last SELECT that is NOT inside parentheses
    depth = 0
    last_top_select = None
    for i, ch in enumerate(sql):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        elif depth == 0 and i in selects:
            last_top_select = i

    if last_top_select is None:
        last_top_select = selects[-1]

    return sql[last_top_select:]


def _parse_column_list(select_body: str) -> list[dict]:
    """Parse the SELECT column list into [{alias, expr}]."""
    # Extract everything between SELECT and FROM
    m = re.search(r"\bSELECT\b\s+(.*?)\s+\bFROM\b", select_body, re.IGNORECASE | re.DOTALL)
    if not m:
        return []

    col_text = m.group(1).strip()
    if col_text.upper().startswith("DISTINCT"):
        col_text = col_text[8:].strip()

    # Split on commas, respecting parentheses
    cols = []
    depth = 0
    current = []
    for ch in col_text:
        if ch == '(':
            depth += 1
            current.append(ch)
        elif ch == ')':
            depth -= 1
            current.append(ch)
        elif ch == ',' and depth == 0:
            cols.append(''.join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        cols.append(''.join(current).strip())

    results = []
    for col_expr in cols:
        col_expr = col_expr.strip()
        if not col_expr or col_expr == '*':
            continue

        # Check for AS alias
        as_match = re.search(r'\bAS\s+(\w+)\s*$', col_expr, re.IGNORECASE)
        if as_match:
            alias = as_match.group(1)
            expr = col_expr[:as_match.start()].strip()
        else:
            # Bare column reference: t.col or col
            parts = col_expr.rsplit('.', 1)
            alias = parts[-1].strip()
            expr = col_expr.strip()

        results.append({"alias": alias, "expr": expr})

    return results


def _extract_source_columns(expr: str) -> list[str]:
    """Given an expression like 'COALESCE(d.amount, 0)', return source
    column refs like ['d.amount'].  Returns qualified (table.col) where
    possible."""
    # Find all word.word patterns (table.column)
    qualified = re.findall(r'\b([a-zA-Z_]\w*\.[a-zA-Z_]\w*)\b', expr)
    # Filter out things that look like function calls or keywords
    filtered = []
    for ref in qualified:
        tbl, col = ref.split('.')
        # Skip numeric-looking or keyword parts
        if col.upper() in ('NULL', 'TRUE', 'FALSE'):
            continue
        filtered.append(ref)
    return filtered


def _extract_table_aliases(select_body: str) -> dict[str, str]:
    """Return {alias: table_name} from FROM/JOIN clauses."""
    aliases = {}
    for m in _TABLE_REF_RE.finditer(select_body):
        table = m.group(1)
        alias = m.group(2) or table
        aliases[alias] = table
    return aliases


# ── Main lineage builder ─────────────────────────────────────────────

def build_lineage(sql_dir: Path = SQL_DIR) -> dict[str, Any]:
    """Parse all SQL files and return a lineage graph.

    Returns:
        {
            "nodes": [{"id": "table.column", "table": str, "column": str, "layer": str}],
            "edges": [{"source": "src_table.src_col", "target": "tgt_table.tgt_col"}],
            "tables": [{"name": str, "layer": str, "columns": [str]}]
        }
    """
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    tables: dict[str, dict] = {}

    # Collect all SQL files
    sql_files = sorted(sql_dir.rglob("*.sql"))

    # Also define raw tables (inferred from CSV column names)
    raw_tables = {
        "raw_users": ["user_id", "full_name", "region", "team", "hired_on"],
        "raw_accounts": ["account_id", "account_name", "industry", "segment", "owner_id", "created_at"],
        "raw_contacts": ["contact_id", "account_id", "first_name", "last_name", "email", "title", "created_at"],
        "raw_deals": ["deal_id", "account_id", "owner_id", "lead_source", "amount", "stage",
                       "created_at", "expected_close_date", "closed_at", "updated_at"],
        "raw_deal_stage_events": ["event_id", "deal_id", "stage", "changed_at"],
        "raw_activities": ["activity_id", "deal_id", "contact_id", "owner_id", "activity_type", "occurred_at"],
        "raw_marketing_spend": ["month", "lead_source", "spend"],
    }

    # Register raw table nodes
    for tbl, cols in raw_tables.items():
        tables[tbl] = {"name": tbl, "layer": "raw", "columns": cols}
        for col in cols:
            node_id = f"{tbl}.{col}"
            nodes[node_id] = {"id": node_id, "table": tbl, "column": col, "layer": "raw"}

    # Parse each SQL file
    for sql_file in sql_files:
        if sql_file.name == "data_quality.sql":
            continue
        if sql_file.name == "anomaly_detection.sql":
            continue

        sql = _strip_comments(sql_file.read_text())

        # Find all CREATE TABLE statements in this file
        for create_match in _CREATE_RE.finditer(sql):
            target_table = create_match.group(1)

            # Skip temp tables
            if re.search(r'CREATE\s+TEMP', sql[max(0, create_match.start()-5):create_match.start()+20], re.IGNORECASE):
                continue

            layer = _layer(target_table)
            if layer == "other":
                continue

            # Extract the SELECT body for this CREATE TABLE
            remaining = sql[create_match.end():]
            select_body = _extract_select_body(remaining)
            if not select_body:
                continue

            # Parse column list and table aliases
            columns = _parse_column_list(select_body)
            alias_map = _extract_table_aliases(select_body)

            col_names = [c["alias"] for c in columns]
            tables[target_table] = {"name": target_table, "layer": layer, "columns": col_names}

            # Register nodes and edges
            for col_info in columns:
                target_id = f"{target_table}.{col_info['alias']}"
                nodes[target_id] = {
                    "id": target_id,
                    "table": target_table,
                    "column": col_info["alias"],
                    "layer": layer,
                }

                # Find source column references
                source_refs = _extract_source_columns(col_info["expr"])
                for ref in source_refs:
                    tbl_alias, src_col = ref.split(".")
                    # Resolve alias to actual table name
                    src_table = alias_map.get(tbl_alias, tbl_alias)
                    source_id = f"{src_table}.{src_col}"

                    # Only add edge if source node exists or is a known table
                    if source_id in nodes or src_table in tables or src_table in raw_tables:
                        # Ensure source node exists
                        if source_id not in nodes:
                            src_layer = _layer(src_table)
                            nodes[source_id] = {
                                "id": source_id,
                                "table": src_table,
                                "column": src_col,
                                "layer": src_layer,
                            }
                        edges.append({"source": source_id, "target": target_id})

                # If no qualified refs found, try bare column name matching
                if not source_refs:
                    bare = col_info["alias"]
                    # Look for the column in source tables
                    for alias, src_table in alias_map.items():
                        if src_table in tables:
                            if bare in tables[src_table].get("columns", []):
                                source_id = f"{src_table}.{bare}"
                                if source_id not in nodes:
                                    nodes[source_id] = {
                                        "id": source_id,
                                        "table": src_table,
                                        "column": bare,
                                        "layer": _layer(src_table),
                                    }
                                edges.append({"source": source_id, "target": target_id})
                                break

    # Deduplicate edges
    seen_edges = set()
    unique_edges = []
    for e in edges:
        key = (e["source"], e["target"])
        if key not in seen_edges:
            seen_edges.add(key)
            unique_edges.append(e)

    return {
        "nodes": list(nodes.values()),
        "edges": unique_edges,
        "tables": list(tables.values()),
    }


def export_lineage(sql_dir: Path = SQL_DIR) -> dict[str, Any]:
    """Public API: return serializable lineage data for the dashboard."""
    return build_lineage(sql_dir)


if __name__ == "__main__":
    import json
    lineage = export_lineage()
    print(f"Tables: {len(lineage['tables'])}")
    print(f"Nodes:  {len(lineage['nodes'])}")
    print(f"Edges:  {len(lineage['edges'])}")
    for t in lineage["tables"]:
        print(f"  {t['layer']:8s} {t['name']} ({len(t['columns'])} cols)")
