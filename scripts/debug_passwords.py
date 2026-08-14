import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Check bcrypt version
try:
    import bcrypt
    print(f"bcrypt version: {bcrypt.__version__}")
except Exception as e:
    print(f"bcrypt error: {e}")

# Check what's in the database
from app.core.database import SessionLocal
from sqlalchemy import text

db = SessionLocal()
try:
    rows = db.execute(text("SELECT id, username, password FROM users LIMIT 5")).mappings().all()
    for r in rows:
        pwd = str(r['password'])
        is_bcrypt = pwd.startswith('$2')
        print(f"  id={r['id']} username='{r['username']}' password_starts='{pwd[:20]}...' is_bcrypt={is_bcrypt} len={len(pwd)}")
        
        # Try verifying with bcrypt directly
        if is_bcrypt:
            try:
                result = bcrypt.checkpw(b"test", pwd.encode('utf-8'))
                print(f"    bcrypt.checkpw works: {result}")
            except Exception as e:
                print(f"    bcrypt.checkpw error: {e}")
finally:
    db.close()
