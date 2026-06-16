from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    db_url: str                      # required — no default
    anthropic_api_key: str = ""      # optional — used when llm_provider="anthropic"
    xai_api_key: str = ""            # optional — used when llm_provider="grok"
    llm_provider: str = "grok"       # default provider: "grok"|"anthropic"|"openai"
    log_level: str = "INFO"
    env: str = "development"

    model_config = {"env_file": ".env"}


settings = Settings()   # fails immediately if required vars missing
