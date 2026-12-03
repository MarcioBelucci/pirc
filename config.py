import os
from pathlib import Path

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    sqlite_path = Path(os.environ.get("SHOPWISE_DATABASE_PATH") or os.path.join(BASE_DIR, "shopwise.db")).resolve()
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{sqlite_path.as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = os.environ.get("SHOPWISE_SECRET_KEY")
    ADMIN_PASSWORD = os.environ.get("SHOPWISE_ADMIN_PASSWORD")
