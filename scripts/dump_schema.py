"""Dump actual MySQL table schemas to compare with SQLAlchemy models."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.database import SessionLocal
from sqlalchemy import text

db = SessionLocal()

tables = ['users', 'lkw', 'chassi', 'fahrer', 'tasks', 'vacations', 'notifications',
          'message_lkw', 'message_chassi', 'kunden', 'dienstleistung', 'departments',
          'detach_locations', 'dispo_orders', 'auth_tokens',
          'inventory_items', 'inventory_categories', 'inventory_units', 'inventory_transactions',
          'fault_reports', 'inspections', 'vehicle_documents', 'vehicle_history',
          'user_module_access']

for table in tables:
    try:
        cols = db.execute(text(f"SHOW COLUMNS FROM `{table}`")).fetchall()
        print(f"\n=== {table} ===")
        for c in cols:
            print(f"  {c[0]:30s} {c[1]:20s} {'NULL' if c[2]=='YES' else 'NOT NULL':8s} {c[3] or '':5s} {c[4] or ''}")
    except Exception as e:
        print(f"\n=== {table} === TABLE NOT FOUND: {e}")

db.close()
