# Nifty 50 Agentic RAG Chatbot

An end-to-end, **100% open-source** system that ingests daily Nifty 50 market data
(structured tables + company PDFs), stores it in a vector database and MongoDB, and
serves an **agentic RAG chatbot** over FastAPI. No paid APIs, no keys — the LLM,
embeddings, and both databases run locally.

Full technical documentation and architecture diagrams are in [`docs/`](docs).

---

## Contents
1. [Prerequisites](#1-prerequisites)
2. [Option A — Run with Docker (recommended)](#2-option-a--run-with-docker-recommended)
3. [Option B — Run locally without Docker](#3-option-b--run-locally-without-docker)
4. [Verify your setup](#4-verify-your-setup)
5. [Run the ingestion pipeline](#5-run-the-ingestion-pipeline)
6. [Use the chatbot](#6-use-the-chatbot)
7. [See the extracted data in a database UI](#7-see-the-extracted-data-in-a-database-ui)
8. [Configuration](#8-configuration)
9. [Troubleshooting (import errors etc.)](#9-troubleshooting)
10. [Project structure](#10-project-structure)

---

## 1. Prerequisites

- **Docker + Docker Compose** (for the recommended path), **or** Python 3.11+ with
  MongoDB, Qdrant, and Ollama installed locally.
- ~6 GB free disk for the language model + embedding model on first run.

The system uses four services:

| Service | Purpose | Local URL |
|---------|---------|-----------|
| App (FastAPI) | API + chat UI | http://localhost:8000 |
| MongoDB | exact facts + logs | mongodb://localhost:27017 |
| Mongo Express | **web UI for MongoDB** | http://localhost:8081 |
| Qdrant | vector database | http://localhost:6333 |
| Qdrant Dashboard | **web UI for Qdrant** | http://localhost:6333/dashboard |
| Ollama | local LLM server | http://localhost:11434 |

---

## 2. Option A — Run with Docker (recommended)

This starts **everything** (app, both databases, both database UIs, and the LLM server)
with one command.

```bash
# 1. unzip / clone, then enter the folder
cd nifty-rag-chatbot

# 2. create your config file (defaults already point at the docker services)
cp .env.example .env

# 3. start all services
docker compose up -d --build

# 4. download the open-source LLM into Ollama (one time, ~4-5 GB)
docker compose exec ollama ollama pull qwen2.5:7b-instruct
#    Low on RAM? use a smaller model instead:
#      docker compose exec ollama ollama pull llama3.2:3b
#    then set OLLAMA_MODEL=llama3.2:3b in .env and run: docker compose up -d

# 5. populate the databases (first run also downloads the embedding model)
curl -X POST http://localhost:8000/run-ingestion-sync

# 6. open the chatbot
#    http://localhost:8000
```

Where the models come from:
- **LLM** is downloaded by `ollama pull` (step 4) and cached in the `ollama_data` volume.
- **Embedding model** (`bge-small-en-v1.5`) downloads automatically from Hugging Face the
  first time ingestion or a chat runs — no manual step needed.

---

## 3. Option B — Run locally without Docker

```bash
# 1. system packages for OCR
#    macOS:   brew install tesseract poppler
#    Ubuntu:  sudo apt install -y tesseract-ocr poppler-utils

# 2. python environment + install the project as a package
python3.11 -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                    # IMPORTANT: makes the `app` package importable everywhere
cp .env.example .env

# 3. start the backing services
docker run -d -p 27017:27017 --name mongo mongo:7
docker run -d -p 6333:6333  --name qdrant qdrant/qdrant
#    (optional) MongoDB web UI:
docker run -d -p 8081:8081 --name mongo-express \
  -e ME_CONFIG_MONGODB_URL=mongodb://host.docker.internal:27017 \
  -e ME_CONFIG_BASICAUTH_USERNAME=admin -e ME_CONFIG_BASICAUTH_PASSWORD=pass \
  mongo-express
#    install Ollama from https://ollama.com, then:
ollama pull qwen2.5:7b-instruct

# 4. verify everything is reachable (see next section)
python verify_setup.py

# 5. ingest data, then start the app
python run_pipeline.py
uvicorn app.main:app --reload --port 8000
```

> The `pip install -e .` step is the key fix for `ModuleNotFoundError: No module named 'app'`.
> It installs the project so `app` can be imported from any directory or IDE.

---

## 4. Verify your setup

Before anything else, run the checker. It tests imports and every service connection
and tells you exactly what to fix:

```bash
python verify_setup.py
```

Example output when all is well:

```
[OK ] Python imports (app package + dependencies)
[OK ] MongoDB reachable at mongodb://localhost:27017
[OK ] Qdrant reachable at localhost:6333
[OK ] Ollama + model 'qwen2.5:7b-instruct'
[OK ] Embedding model 'BAAI/bge-small-en-v1.5'

All checks passed. You can run:  python run_pipeline.py
```

---

## 5. Run the ingestion pipeline

This scrapes NSE, processes PDFs, and fills both databases. Two ways:

```bash
# A) from the command line
python run_pipeline.py

# B) via the API (background)
curl -X POST http://localhost:8000/run-ingestion

# B2) via the API (synchronous — returns a summary, best for first test/demo)
curl -X POST http://localhost:8000/run-ingestion-sync
```

The synchronous call returns a summary like:

```json
{
  "status": "success",
  "run_date": "2026-06-19",
  "equities_rows": 50,
  "option_chain_rows": 130,
  "pdfs_ingested": 3,
  "chunks_added": 27,
  "errors": []
}
```

Tip: for a fast first run, set `INGEST_PDFS=false` and `MAX_COMPANIES=5` in `.env` to
skip the slow PDF/OCR stage, then turn it back on.

---

## 6. Use the chatbot

**Web UI:** http://localhost:8000

**API:**
```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Who are the top 5 gainers today?"}'
```

Sample questions:
- "What is today's price of Infosys?"  → `structured_query`
- "Who are the top 5 gainers today?" / "Which stock performed worst?" → `structured_query`
- "Summarize today's Nifty 50 movement" → `structured_query`
- "What did Reliance announce today?" → `rag_retrieval`
- "Tell me about risks in ITC's latest annual report" → `rag_retrieval`
- "Predict tomorrow's price for TCS" → `prediction`

Interactive API docs: http://localhost:8000/docs

---

## 7. See the extracted data in a database UI

This is how you visually confirm the scraped data actually landed in the databases.

### MongoDB — via Mongo Express (structured facts, document metadata, logs)

1. Open **http://localhost:8081** (login: `admin` / `pass`).
2. Click the database **`nifty_rag`**.
3. You will see three collections:
   - **`facts`** — one row per company per day (price, % change, volume) plus the option
     chain. This is what answers "top gainers", "price of X", etc.
   - **`documents`** — metadata for every ingested PDF: company, doc type, source URL,
     update date, ingestion timestamp, number of chunks.
   - **`ingestion_logs`** — one record per pipeline run: when it ran, rows scraped, PDFs
     ingested, chunks added, and any errors.
4. Click a collection to browse documents. For example, in `facts` you can sort by
   `pctChange` to eyeball the day's gainers/losers exactly as the chatbot computes them.

> Prefer a desktop tool? **MongoDB Compass** (free) connects to
> `mongodb://localhost:27017` and shows the same `nifty_rag` database.

### Qdrant — via the built-in dashboard (document embeddings)

1. Open **http://localhost:6333/dashboard**.
2. Go to **Collections** → **`nifty_chunks`**.
3. Each point is one embedded text chunk. Click a point to see its **payload**:
   `company`, `doc_type`, `source_url`, `update_date`, `chunk_index`, and the chunk
   `text` itself. This is what `rag_retrieval` searches over.
4. The collection info shows the **vector size (384)** and the number of stored points,
   which grows as more documents are ingested.

> Quick check from the terminal instead:
> ```bash
> curl http://localhost:6333/collections/nifty_chunks            # counts + config
> curl http://localhost:27017                                    # mongo is reachable
> ```

### Locally downloaded PDFs

Every ingested report is saved under **`data/pdfs/`** in the project folder, so you can
open the original source documents directly.

---

## 8. Configuration

All settings live in `.env` (copy from `.env.example`). Key values:

| Variable | Default | Meaning |
|----------|---------|---------|
| `MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection |
| `QDRANT_HOST` / `QDRANT_PORT` | `localhost` / `6333` | Qdrant connection |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | local LLM server |
| `OLLAMA_MODEL` | `qwen2.5:7b-instruct` | which LLM to use |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | embedding model |
| `MAX_COMPANIES` | `5` | how many companies to process for PDFs (up to 50) |
| `INGEST_PDFS` | `true` | set `false` to skip the slow PDF/OCR stage |
| `REQUEST_DELAY` | `0.6` | polite delay between NSE calls (seconds) |

---

## 9. Troubleshooting

**`ModuleNotFoundError: No module named 'app'`**
You are running a file directly without installing the package. Fix:
```bash
pip install -e .            # run once, from the project root
```
Then always start things from the project root: `python run_pipeline.py`,
`uvicorn app.main:app`. Do **not** run inner files like `python app/ingestion/pipeline.py`.

**`ImportError` / missing package (e.g. sentence_transformers, qdrant_client)**
Install requirements into the active environment:
```bash
pip install -r requirements.txt
```
Make sure your virtualenv is activated (`source .venv/bin/activate`).

**App imports but a DB call errors** — the databases connect *lazily*, so import is fine
even when a service is down; the error appears when you actually run ingestion or chat.
Run `python verify_setup.py` to see which service is unreachable.

**`model ... not pulled`** — run `ollama pull qwen2.5:7b-instruct` (Docker:
`docker compose exec ollama ollama pull qwen2.5:7b-instruct`).

**First run is slow** — the embedding model downloads once (~130 MB) and the LLM loads
into memory. Subsequent runs are fast.

**NSE returns 401/403 or empty data** — NSE rate-limits bots. The session manager retries
automatically; if you are blocked, increase `REQUEST_DELAY` and lower `MAX_COMPANIES`.

---

## 10. Project structure

```
app/
  config.py            settings via pydantic-settings (.env)
  main.py              FastAPI app + routes
  scrapers/            nse_session, option_chain, equities, company_docs
  ingestion/           pdf_extract (+OCR), chunker, embedder, pipeline
  storage/             mongo, vectorstore (Qdrant)   <- lazy connections
  agent/               llm (Ollama), tools, router
  ui/index.html        minimal chat UI
verify_setup.py        checks imports + all service connections
run_pipeline.py        CLI ingestion entrypoint
pyproject.toml         makes `app` an installable package (pip install -e .)
docker-compose.yml     mongo + mongo-express + qdrant + ollama + app
docs/                  technical documentation + architecture diagrams
```
