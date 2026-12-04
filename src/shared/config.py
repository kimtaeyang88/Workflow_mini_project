import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "")
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "google_genai")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gemini-3.6-flash")
    POSTGRES_DB_URI: str = os.getenv("POSTGRES_DB_URI", "")

settings = Settings()