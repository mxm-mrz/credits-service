from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://credits:credits@localhost:5433/credits"
    generation_cost: int = 10

    # Пул должен быть не меньше числа одновременных запросов в тесте на гонку,
    # иначе запросы выстроятся в очередь в пуле и гонка не проявится.
    db_pool_size: int = 20
    db_max_overflow: int = 20


settings = Settings()
