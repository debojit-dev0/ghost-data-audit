"""Optional second opinion for request texts the keyword rules cannot place.

Off by default. Enable with `python3 main.py --use-llm` and an
ANTHROPIC_API_KEY in the environment. On the supplied 550 requests the rules
place every text, so this never fires there; it exists for languages or
phrasings the lexicon has not seen.
"""

import json
import os
import urllib.request
from pathlib import Path

PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "intent_classifier.md"
API_URL = "https://api.anthropic.com/v1/messages"


class UsageLedger:
    def __init__(self):
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.models = set()


LEDGER = UsageLedger()


def make_fallback():
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        print("  ! --use-llm given but ANTHROPIC_API_KEY is not set; falling back to rules only")
        return None
    model = os.environ.get("GHOST_AUDIT_MODEL", "claude-haiku-5-5")
    system = PROMPT_FILE.read_text(encoding="utf-8")

    def ask(text):
        body = json.dumps({
            "model": model, "max_tokens": 5, "system": system,
            "messages": [{"role": "user", "content": text}],
        }).encode()
        req = urllib.request.Request(API_URL, data=body, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
        LEDGER.calls += 1
        LEDGER.models.add(model)
        LEDGER.input_tokens += data.get("usage", {}).get("input_tokens", 0)
        LEDGER.output_tokens += data.get("usage", {}).get("output_tokens", 0)
        answer = "".join(part.get("text", "") for part in data.get("content", []))
        return answer.strip().upper().startswith("DELETE")

    return ask
