"""Run this FIRST to confirm your environment is ready:  python verify_setup.py

It checks, one by one, that every piece is reachable and prints a clear OK/FAIL line,
so you know exactly what to fix before running the pipeline or chatbot."""
import sys

OK = "\033[92mOK \033[0m"
FAIL = "\033[91mFAIL\033[0m"


def check(name: str, fn) -> bool:
    try:
        fn()
        print(f"[{OK}] {name}")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[{FAIL}] {name}\n       -> {exc}")
        return False


def main() -> None:
    print("Verifying Nifty 50 RAG Chatbot setup...\n")
    results = []

    # 1. Core imports (catches 'No module named app' and missing packages)
    def _imports():
        import app.config  # noqa: F401
        import app.scrapers.nse_session  # noqa: F401
        import app.ingestion.pipeline  # noqa: F401
        import app.agent.router  # noqa: F401
    results.append(check("Python imports (app package + dependencies)", _imports))

    from app.config import settings

    # 2. MongoDB
    def _mongo():
        from app.storage.mongo import mongo
        mongo.ping()
    results.append(check(f"MongoDB reachable at {settings.mongo_uri}", _mongo))

    # 3. Qdrant
    def _qdrant():
        from app.storage.vectorstore import vector_store
        vector_store.ping()
    results.append(check(f"Qdrant reachable at {settings.qdrant_host}:{settings.qdrant_port}", _qdrant))

    # 4. Ollama + model
    def _ollama():
        import requests
        r = requests.get(f"{settings.ollama_base_url}/api/tags", timeout=10)
        r.raise_for_status()
        models = [m["name"] for m in r.json().get("models", [])]
        if not any(settings.ollama_model.split(":")[0] in m for m in models):
            raise RuntimeError(
                f"model '{settings.ollama_model}' not pulled. Run: ollama pull {settings.ollama_model}. "
                f"Available: {models or 'none'}"
            )
    results.append(check(f"Ollama + model '{settings.ollama_model}'", _ollama))

    # 5. Embedding model (downloads on first run; may take a minute)
    def _embed():
        from app.ingestion.embedder import embed_query
        v = embed_query("test")
        assert len(v) == settings.embedding_dim
    results.append(check(f"Embedding model '{settings.embedding_model}'", _embed))

    print()
    if all(results):
        print("All checks passed. You can run:  python run_pipeline.py")
        sys.exit(0)
    print("Some checks failed. Fix the FAIL lines above, then re-run this script.")
    sys.exit(1)


if __name__ == "__main__":
    main()
