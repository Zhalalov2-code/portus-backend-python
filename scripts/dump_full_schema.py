"""
Dump the full schema (SHOW CREATE TABLE) of a database and compare it against
the SQLAlchemy models this FastAPI app expects.

Connection defaults come from .env (app.core.config.settings); override them
with CLI flags to point at the production database.

Example (remote prod):
    python scripts/dump_full_schema.py --host my.prod.host --user app --password 'pw' --db portusapp1

Output:
    * schema_dump.sql  -> complete DDL of every table
    * console report   -> which model tables/columns are MISSING or EXTRA vs the DB
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymysql

from app.core.config import settings
import app.models  # noqa: F401  (registers every model on Base.metadata)
from app.core.database import Base


def parse_args():
    p = argparse.ArgumentParser(description="Dump DB schema and diff against FastAPI models")
    p.add_argument("--host", default=settings.DB_HOST)
    p.add_argument("--port", type=int, default=settings.DB_PORT)
    p.add_argument("--user", default=settings.DB_USER)
    p.add_argument("--password", default=settings.DB_PASS)
    p.add_argument("--db", default=settings.DB_NAME)
    p.add_argument("--out", default="schema_dump.sql", help="Where to write the full DDL")
    return p.parse_args()


def connect(args):
    return pymysql.connect(
        host=args.host,
        port=args.port,
        user=args.user,
        password=args.password,
        database=args.db,
        charset="utf8mb4",
    )


def db_table_names(conn):
    with conn.cursor() as cur:
        cur.execute("SHOW TABLES")
        return [row[0] for row in cur.fetchall()]


def db_columns(conn, table):
    with conn.cursor() as cur:
        cur.execute(f"SHOW COLUMNS FROM `{table}`")
        return [row[0] for row in cur.fetchall()]


def table_ddl(conn, table):
    with conn.cursor() as cur:
        cur.execute(f"SHOW CREATE TABLE `{table}`")
        row = cur.fetchone()
        return row[1] if row and len(row) > 1 else None


def main():
    args = parse_args()
    conn = connect(args)
    try:
        db_tables = db_table_names(conn)

        # 1. Full DDL dump
        with open(args.out, "w", encoding="utf-8") as f:
            for t in sorted(db_tables):
                ddl = table_ddl(conn, t)
                if ddl:
                    f.write(f"-- Table: {t}\n{ddl};\n\n")
        print(f"[ok] Full DDL written to {args.out} ({len(db_tables)} tables)\n")

        # 2. Comparison vs models
        model_tables = {t.name: t for t in Base.metadata.sorted_tables}
        db_table_set = set(db_tables)

        print("=== MISSING TABLES (in models, not in DB) ===")
        missing_tables = [t for t in model_tables if t not in db_table_set]
        if missing_tables:
            for t in sorted(missing_tables):
                print(f"  {t}")
        else:
            print("  (none)")

        print("\n=== EXTRA TABLES (in DB, not in models) ===")
        extra_tables = sorted(db_table_set - set(model_tables))
        if extra_tables:
            for t in extra_tables:
                print(f"  {t}")
        else:
            print("  (none)")

        print("\n=== COLUMN DIFFS (model table vs DB) ===")
        any_diff = False
        for name, model_table in sorted(model_tables.items()):
            if name not in db_table_set:
                continue
            model_cols = {c.name for c in model_table.columns}
            db_cols = set(db_columns(conn, name))
            missing = model_cols - db_cols
            extra = db_cols - model_cols
            if missing or extra:
                any_diff = True
                print(f"\n  {name}:")
                if missing:
                    print(f"    MISSING in DB: {sorted(missing)}")
                if extra:
                    print(f"    EXTRA in DB:   {sorted(extra)}")
        if not any_diff:
            print("  (all model columns present, no diffs)")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
