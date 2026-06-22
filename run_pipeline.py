"""Standalone pipeline runner: `python run_pipeline.py`"""
import json
import logging

from app.config import settings
from app.ingestion.pipeline import run

if __name__ == "__main__":
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    result = run(trigger="cli")
    print(json.dumps(result, indent=2, default=str))
