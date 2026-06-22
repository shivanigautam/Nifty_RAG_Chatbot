"""Thin wrapper around a locally-served open-source LLM (Ollama). Keeping all LLM
calls behind this class means you can swap models or providers by editing one file."""
import json
import logging

import requests

from app.config import settings

logger = logging.getLogger(__name__)


class LLM:
    def __init__(self) -> None:
        self.base = settings.ollama_base_url.rstrip("/")
        self.model = settings.ollama_model

    def chat(self, system: str, user: str, json_mode: bool = False) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": {"temperature": 0},
            "keep_alive": "30m",  # keep model warm in RAM between requests (speed only)
        }
        if json_mode:
            payload["format"] = "json"
        resp = requests.post(f"{self.base}/api/chat", json=payload, timeout=settings.llm_timeout)
        resp.raise_for_status()
        return resp.json()["message"]["content"].strip()

    def chat_json(self, system: str, user: str) -> dict:
        raw = self.chat(system, user, json_mode=True)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("LLM did not return valid JSON: %s", raw[:200])
            return {}


llm = LLM()