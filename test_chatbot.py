"""Excel-driven chatbot tester.

1. Start the app:   uvicorn app.main:app --port 8000
2. Run this:        python test_chatbot.py

It reads questions from tests/sample_questions.xlsx (creating it with a default set
on first run), sends each to the running bot, and writes the answer, the tool used,
and the response time back into the SAME sheet. Prints per-query and average timings.

Requires: pip install openpyxl requests
"""
import time
from pathlib import Path


import requests
from openpyxl import Workbook, load_workbook

API = "http://localhost:8000/chat"
XLSX = Path("tests") / "sample_questions.xlsx"

# Grouped sample questions covering every implemented logic path.
DEFAULT_QUESTIONS = [
    # structured_query: gainers / losers
    "Who are the top 5 gainers today?",
    "Top 10 gainers",
    "Which stocks performed worst today?",
    "Show me today's top losers",
    "Which stock fell the most today?",
    "Best performing stock today",
    # structured_query: price / data
    "What is today's price of Infosys?",
    "Price of TCS",
    "What is the open and close value of Nifty?",
    # structured_query: summary
    "Summarize today's Nifty 50 movement",
    "Did Nifty go up or down today?",
    # rag_retrieval: documents
    "What did Reliance recently announce?",
    "What did Infosys announce?",
    "Tell me about risks mentioned in the latest annual report",
    "Which companies mentioned sustainability?",
    # prediction
    "Predict tomorrow's price for TCS",
    "Will Nifty go up tomorrow?",
    # recommendation
    "Which stock should I buy tomorrow?",
    "Recommend a stock to buy",
    # edge cases
    "What is the price of ZZZZ?",
    "What can you do?",
]

HEADERS = ["question", "answer", "tool_used", "response_time_s"]


def ensure_workbook() -> None:
    if XLSX.exists():
        return
    XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "tests"
    ws.append(HEADERS)
    for q in DEFAULT_QUESTIONS:
        ws.append([q, "", "", ""])
    wb.save(XLSX)
    print(f"Created {XLSX} with {len(DEFAULT_QUESTIONS)} sample questions.")


def _col(ws, name: str) -> int:
    headers = [c.value for c in ws[1]]
    if name not in headers:
        idx = len(headers) + 1
        ws.cell(row=1, column=idx, value=name)
        return idx
    return headers.index(name) + 1


def main() -> None:
    ensure_workbook()
    wb = load_workbook(XLSX)
    ws = wb.active
    qcol, acol, tcol, rcol = (_col(ws, h) for h in HEADERS)

    times = []
    for row in range(2, ws.max_row + 1):
        q = ws.cell(row=row, column=qcol).value
        if not q:
            continue
        t0 = time.perf_counter()
        try:
            resp = requests.post(API, json={"message": q}, timeout=300)
            resp.raise_for_status()
            data = resp.json()
            answer, tool = data.get("answer", ""), data.get("tool_used", "")
        except Exception as exc:  # noqa: BLE001
            answer, tool = f"ERROR: {exc}", "error"
        dt = round(time.perf_counter() - t0, 2)
        times.append(dt)
        ws.cell(row=row, column=acol, value=answer)
        ws.cell(row=row, column=tcol, value=tool)
        ws.cell(row=row, column=rcol, value=dt)
        print(f"[{dt:6.2f}s] {tool:16} | {q[:55]}")

    wb.save(XLSX)
    if times:
        print(f"\n{len(times)} queries | avg {sum(times) / len(times):.2f}s | "
              f"min {min(times):.2f}s | max {max(times):.2f}s")
    print(f"Saved results -> {XLSX}")


if __name__ == "__main__":
    main()
