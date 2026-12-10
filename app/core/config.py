from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_env: str = "development"
    app_name: str = "SeekCourse"
    seekdb_path: str = "./data/seekdb"
    seekdb_database: str = "seekcourse"
    jwt_secret: str
    teacher_invite_code: str
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_model_revision: str = "unverified"
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

@lru_cache
def get_settings() -> Settings:
    return Settings()
