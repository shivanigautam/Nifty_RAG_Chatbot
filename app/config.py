"""Central configuration. All values can be overridden via environment variables
or a .env file. Nothing secret is hard-coded."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ---- MongoDB (metadata + ingestion logs) ----
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "nifty_rag"

    # ---- Qdrant (vector store) ----
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection: str = "nifty_chunks"

    # ---- Embeddings (open source) ----
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384  # bge-small-en-v1.5 output dimension

    # ---- LLM (open source, served locally by Ollama) ----
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b-instruct"  # good at JSON/tool routing; or "llama3.1:8b"
    llm_timeout: int = 240
    use_llm_router: bool = True     # keyword routing is primary; LLM only for ambiguous queries

    # ---- NSE ----
    nse_base_url: str = "https://www.nseindia.com"

    # ---- Pipeline behaviour ----
    pdf_dir: str = "data/pdfs"
    chunk_size: int = 800           # characters per chunk
    chunk_overlap: int = 120
    max_companies: int = 50          # cap companies processed for PDFs (raise for full run)
    ingest_pdfs: bool = True        # set False to skip slow PDF stage during dev
    request_delay: float = 0.6      # polite delay between NSE calls (seconds)
    doc_lookback_days: int = 30     # ingest documents updated within this many days
    doc_seed_per_company: int = 2   # if none are recent, seed this many most-recent docs (0 = off)
    doc_max_per_company: int = 3    # hard cap on PDFs ingested per company per run

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()