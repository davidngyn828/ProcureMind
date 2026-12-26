"""The served application: uvicorn app.asgi:app"""

from app.config import Settings
from app.main import create_app

app = create_app(Settings())
