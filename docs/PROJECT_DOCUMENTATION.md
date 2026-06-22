# Project Documentation — Nifty 50 Agentic RAG Chatbot

This document explains the whole project from end to end: what it does, how it
works, every major technique we used, and **why** we chose it. It is written in two
layers — a plain-language explanation anyone can follow, and a technical note for
engineers. If you are not technical, read the "In plain terms" parts and skip the
"In technical terms" parts; you will still understand the entire system.

---

## 1. What this project is (in one paragraph)

**In plain terms:** Every day, this system automatically collects stock-market
information about India's 50 biggest companies (the "Nifty 50") — their prices, who
went up, who went down, and any official documents the companies published that day,
such as announcements and annual reports. It reads and remembers all of that, and
then lets you *chat* with it in plain English: "Who were today's top gainers?",
"What did Reliance announce?", "Summarise the market today." It answers using the
real data it collected, not guesses.

**In technical terms:** It is a daily ETL + RAG pipeline. Structured market data and
unstructured PDF documents are ingested from NSE, normalised, embedded, and stored in
a vector database (for meaning-based search) and MongoDB (for exact facts and logs).
A FastAPI service exposes an agentic chatbot that routes each question to the right
tool and composes a grounded answer using a locally-hosted open-source LLM.

---

## 2. The big picture — how information flows

Think of the system as a **newsroom with a librarian and a smart assistant**:

1. **Reporters** go out every day and gather the news (the *scrapers*).
2. A **sub-editor** cleans up what the reporters bring back (the *cleaner*).
3. A **librarian** files everything so it can be found later — exact facts go in one
   cabinet, and the meaning of long documents goes in a special "meaning-based" shelf
   (the *databases*).
4. A **smart assistant** at the front desk takes your question, decides which cabinet
   or shelf to check, looks it up, and gives you a clear answer (the *agent + LLM*).

```
   NSE website  ──►  Scrapers  ──►  Cleaner  ──►  Databases  ──►  Assistant  ──►  You
  (the source)     (reporters)   (sub-editor)   (librarian)    (front desk)
```

Everything that happens in steps 1–3 is the **ingestion pipeline** (run once a day).
Step 4 is the **chatbot** (runs whenever you ask a question).

---

## 3. Where the data comes from, and the trick we had to use

**In plain terms:** All data comes from the official National Stock Exchange (NSE)
website. The catch: the NSE website does not like robots reading it directly. If you
just ask for the data, it slams the door (an "access denied" error). So we first make
our program behave like a normal person opening the website in a browser — it "visits
the homepage" to get a visitor pass (a *cookie*), and only then asks for the data. If
the door gets slammed mid-way, it quietly gets a new pass and tries again.

**In technical terms:** NSE renders its tables from cookie-protected JSON API
endpoints (e.g. `/api/option-chain-indices`, `/api/equity-stockIndices`). A cold
request returns HTTP 401/403. `nse_session.py` warms a `requests.Session` by hitting
the homepage and the option-chain page first to collect cookies, sends browser-like
headers (`User-Agent`, `Referer`, `Accept`), and uses `tenacity` for exponential-
backoff retries, re-warming the session on auth failure.

**Why this approach instead of scraping the visible web page?** Reading the hidden
data feed is faster, far more reliable, and gives clean structured numbers. Scraping
the visible HTML table would break every time NSE changed its page layout, and would
require a heavy browser automation tool. Going to the data feed directly is the single
most important engineering decision in the whole project.

---

## 4. The three kinds of data we collect

| What | Example questions it answers | Plain description |
|------|------------------------------|-------------------|
| **Option chain** | (advanced trading data) | A table of options prices and trading interest around the Nifty index. |
| **Company stats** | "Top gainers?", "Price of Infosys?" | The daily price and movement of all 50 companies. |
| **Company documents** | "What did Reliance announce?", "Risks in ITC's report?" | Official PDFs: announcements, annual reports, sustainability (BRSR) reports. |

The first two are **structured** (neat rows and numbers). The third is
**unstructured** (long PDF documents full of paragraphs). These two types need very
different handling — which is the second big idea in this project (see Section 7).

---

## 5. Reading the PDFs — and the "OCR" safety net

**In plain terms:** Company documents are PDFs. Most PDFs have real, selectable text
inside, so we can read them directly. But some PDFs are really just *photos of pages*
(a scanned document). You can't copy text out of a photo. For those, we use **OCR**
("Optical Character Recognition") — the same technology that lets your phone read text
from a picture. It looks at the image and figures out the letters. So no matter which
kind of PDF a company uploads, we can still read it.

**In technical terms:** `pdf_extract.py` uses `pdfplumber` for native text extraction.
If a page yields fewer than ~30 characters, we assume it is image-based, rasterise it,
and run `pytesseract` (Tesseract OCR). The PDF is also saved to local disk, as the
assignment requires reports to be stored locally.

**Why a fallback instead of always using OCR?** OCR is slow and slightly error-prone.
Native text extraction is instant and perfect, so we use it whenever possible and only
fall back to OCR when we have to. Best of both worlds.

---

## 6. Turning text into something a computer can "understand"

This is the heart of a RAG system, so it gets a careful explanation.

### 6a. Chunking — cutting documents into bite-sized pieces

**In plain terms:** An annual report can be 300 pages. If you asked a question, you
wouldn't want the system to hand you the whole book — you'd want the one relevant
paragraph. So we cut each document into small overlapping pieces ("chunks"), roughly a
few paragraphs each. The overlap means we never accidentally split an important
sentence right down the middle.

**In technical terms:** `chunker.py` splits on blank lines, packs paragraphs into
~800-character windows with ~120-character overlap, and hard-splits any oversized
paragraph. Overlap preserves context across chunk boundaries.

### 6b. Embeddings — turning meaning into numbers

**In plain terms:** Computers don't understand words, but they're great with numbers.
An **embedding** is a way of turning a piece of text into a list of numbers that
captures its *meaning*. The clever part: two pieces of text that *mean* similar things
get *similar* numbers — even if they use completely different words. So "the company
is going green" and "sustainability initiatives" end up close together. This is what
lets you ask a question in your own words and still find the right paragraph.

**In technical terms:** We use the open-source `BAAI/bge-small-en-v1.5` model via
`sentence-transformers` to produce 384-dimensional normalised vectors. bge models take
an instruction prefix on the query side only; passages are embedded as-is. The model
runs locally on CPU — no API, no cost.

**Why this model?** It is small, fast, runs on a normal computer without a GPU, and
still gives strong retrieval quality. It is fully open source. Bigger models exist but
are overkill for this assignment.

### 6c. Vector database — a search engine for meaning

**In plain terms:** Once every chunk is a list of numbers, we store them in a special
database (Qdrant) that is built to answer one question very fast: "which stored pieces
of text are *closest in meaning* to this new question?" That's how the bot finds the
right paragraphs out of thousands.

**In technical terms:** `vectorstore.py` wraps **Qdrant**, storing each chunk's vector
with rich payload metadata (company, doc_type, source_url, dates). Search uses cosine
similarity and supports metadata filtering (e.g. restrict to one company). Distance
metric is cosine because embeddings are normalised.

**Why a vector database instead of normal search?** Ordinary search matches exact
keywords. If a report says "carbon footprint" and you ask about "emissions", keyword
search misses it — meaning-based (vector) search finds it. This is the core technology
behind "RAG".

---

## 7. The single most important design decision: numbers vs. narrative

**In plain terms:** There are two kinds of questions:

- **Exact-number questions:** "Who are the top 5 gainers?" There is one correct answer,
  and it comes from sorting a table. You should never *guess* this from meaning-based
  search — you compute it precisely.
- **Meaning questions:** "What risks did ITC mention?" There is no single number; you
  need to *understand* paragraphs of text. This is where meaning-based search shines.

So the system uses **two different databases on purpose**:
- **MongoDB** holds the exact facts (prices, changes) — questions like gainers/losers
  are answered by sorting these, guaranteeing correctness.
- **Qdrant** (the vector database) holds the *meaning* of documents — questions about
  announcements and reports are answered by searching these.

**In technical terms:** Routing numeric/factual queries to a MongoDB sort and narrative
queries to vector retrieval avoids the classic RAG failure mode where "top 5 gainers"
returns fuzzy, wrong results because it was forced through semantic search. Structured
truth lives in Mongo; semantic recall lives in Qdrant.

**Why two databases?** Using the right tool for each job. Forcing everything through
one would make exact answers unreliable and waste the strengths of each store. This is
exactly the kind of practical engineering judgement the assignment rewards.

---

## 8. The chatbot — how a question becomes an answer

**In plain terms:** When you ask something, a smart assistant ("the agent") does three
things:

1. **Decides what kind of question it is** — a price/ranking question, a document
   question, or a prediction. (This is called *routing*.)
2. **Looks up the answer** using the matching tool — sort the table, search the
   documents, or run the prediction.
3. **Writes a clear reply** based only on what it found, so it doesn't make things up.

**In technical terms:** `router.py` asks the LLM to classify the message into one of
three tools and emit JSON (`structured_query`, `rag_retrieval`, `prediction`), with a
keyword-based fallback if the LLM is unavailable. The chosen tool runs, and the LLM
then composes a final answer grounded strictly in the tool's JSON output.

### The three tools

| Tool | Handles | Source of truth |
|------|---------|-----------------|
| `structured_query` | price, top gainers/losers, market summary | MongoDB (exact) |
| `rag_retrieval` | announcements, annual reports, sustainability, risks | Qdrant (meaning) |
| `prediction` | "predict tomorrow's price", "will Nifty go up?" | simple heuristic |

**About the prediction tool:** The assignment explicitly says prediction *accuracy
does not matter* — it is testing system design, not forecasting. So we use a simple,
clearly-labelled heuristic ("not financial advice"). Building a real forecasting model
would add complexity without serving the goal.

### Why use an LLM (large language model)?

**In plain terms:** The LLM is the part that understands your everyday English and
writes the human-sounding reply. It is the "brain" that turns raw lookup results into a
sentence. Importantly, we don't let it invent numbers — it only phrases the facts the
tools found.

**In technical terms:** We run the LLM locally through **Ollama** (e.g. Qwen2.5 or
Llama 3.1). Keeping the LLM behind a thin wrapper (`llm.py`) means the model can be
swapped by changing one setting. Temperature is low (0.2) for consistent, factual
phrasing.

**Why a local open-source LLM instead of a paid API?** Your requirement was "open
source everything." A local model means no API keys, no per-question cost, full privacy
(data never leaves your machine), and it works offline. The trade-off — local models
are a bit slower and less polished than top paid models — is acceptable here because the
LLM only *phrases* answers; the facts come from the databases.

---

## 9. The daily pipeline, step by step

**In plain terms:** Once a day, the system:

1. Gets today's prices for all 50 companies and saves them.
2. Gets the option-chain table and saves it.
3. Writes a short plain-English summary of the day and remembers its *meaning* (so
   "summarise the market" has something to find).
4. For each company, checks if it published any new document *today*. If yes, it
   downloads the PDF, reads it (with OCR if needed), cuts it into chunks, turns each
   chunk into meaning-numbers, and stores them.
5. Writes a log of exactly what it did — how many companies, how many PDFs, any errors.

**In technical terms:** `pipeline.py` orchestrates fetch → clean → upsert (Mongo) →
embed → upsert (Qdrant), records per-document metadata, and writes a run record to the
`ingestion_logs` collection. It can be triggered by `python run_pipeline.py` or the
`POST /run-ingestion` API endpoint.

**Why log every run?** The assignment requires it, and it is good practice: you can
always see when data was last refreshed and what changed. The logs are stored in
MongoDB.

**Why is the pipeline "idempotent" (safe to re-run)?** Each fact is saved by
`(date, type, company)` and each document by `(company, type, date)`, so running it
twice in one day updates rather than duplicates. This prevents messy double data.

---

## 10. How the pieces run together

| Component | Role | Technology (all open source) |
|-----------|------|------------------------------|
| Web/API service | Receives questions, serves the chat page | FastAPI + Uvicorn |
| Chat UI | Simple web page to type into | Plain HTML/JavaScript |
| Vector database | Meaning-based document search | Qdrant |
| Fact/log database | Exact numbers + run logs | MongoDB |
| Language model | Understands questions, writes replies | Ollama (Qwen2.5 / Llama 3.1) |
| Embedding model | Turns text into meaning-numbers | bge-small (sentence-transformers) |
| OCR | Reads scanned PDFs | Tesseract |
| Containers | Runs all of the above with one command | Docker / docker-compose |

**Why Docker?** It bundles the whole system — databases, model server, and app — so
anyone can start everything with a single command instead of installing each piece by
hand. This makes the project reproducible on any machine.

**Why FastAPI?** It is modern, fast, and automatically generates interactive API
documentation (at `/docs`), which makes the project easy to demonstrate and test.

---

## 11. Why the code is split into many small files

**In plain terms:** Instead of one giant file, the project is organised like a
well-arranged kitchen — each tool has its own drawer. Scrapers in one place, database
code in another, the chatbot brain in another. This makes it easy to find things, fix
one part without breaking others, and explain the system to someone new.

**In technical terms:** The package is split by responsibility (`scrapers`,
`ingestion`, `storage`, `agent`), configuration is centralised in `config.py` via
`pydantic-settings`, and secrets/settings come from environment variables (`.env`).
This is the "production-minded, not a notebook dump" structure the assignment asks for.

---

## 12. Honest limitations (so there are no surprises)

- **NSE can block automated access.** The session-warming and retry logic handle most
  cases, but a heavily rate-limited or geo-blocked network may still be refused. Dev
  toggles (`MAX_COMPANIES`, `REQUEST_DELAY`, `INGEST_PDFS`) help work around this.
- **Some document-feed field names are assumed.** The announcement/annual-report/BRSR
  feeds vary in shape; the field names may need a small adjustment against a live
  response. The code fails gracefully per-company if a field is missing.
- **Predictions are deliberately naive.** By design — accuracy is explicitly out of
  scope for this assignment.
- **Local LLM quality** is lower than top paid models, but sufficient because the LLM
  only phrases facts the databases provide.

---

## 13. Glossary (plain-language definitions)

- **Scraping** — automatically collecting data from a website.
- **Cookie / session** — a temporary "visitor pass" a website gives your browser so it
  recognises you on later requests.
- **Structured data** — neat tables of numbers (like a spreadsheet).
- **Unstructured data** — free-form text, like the paragraphs in a PDF report.
- **OCR** — technology that reads text out of an image or scanned page.
- **Chunking** — cutting a long document into small, searchable pieces.
- **Embedding** — turning text into a list of numbers that captures its meaning.
- **Vector database** — a search engine that finds text by *meaning*, not exact words.
- **RAG (Retrieval-Augmented Generation)** — first *retrieve* the relevant real text,
  then let the language model *generate* an answer based on it. This keeps answers
  grounded in real data instead of made up.
- **LLM (Large Language Model)** — the AI that understands and writes natural language.
- **Agent / routing** — logic that decides which tool to use for each question.
- **Idempotent** — safe to run repeatedly without creating duplicates.
- **API endpoint** — a web address your program can call to do something (e.g. run the
  pipeline or ask a question).
