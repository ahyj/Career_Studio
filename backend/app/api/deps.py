from collections.abc import Generator
from app.db.session import SessionLocal
def db() -> Generator:
    session = SessionLocal()
    try: yield session
    finally: session.close()
