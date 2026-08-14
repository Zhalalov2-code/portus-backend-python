import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.database import SessionLocal
from sqlalchemy import text

db = SessionLocal()
try:
    count = db.execute(text('SELECT COUNT(*) FROM lkw')).scalar()
    print('LKW count:', count)

    rows = db.execute(text('SELECT id_lkw, lkw_nummer FROM lkw ORDER BY id_lkw DESC LIMIT 5')).fetchall()
    print('Latest LKWs:')
    for row in rows:
        print(row)
finally:
    db.close()
