import os
from pathlib import Path
class Settings:
    database_url = os.getenv("DATABASE_URL", "sqlite:///./career_studio.db")
    storage_dir = Path(os.getenv("STORAGE_DIR", "./storage"))
    owner_id = os.getenv("OWNER_ID", "local-owner")

settings = Settings()
