"""Asks an AI model for a reply. Free models only: Gemini first, Groq if Gemini is busy."""
import json
import os
import time
import urllib.request
from pathlib import Path

WEEK2_ENV = Path(__file__).resolve().parents[3] / "software-factory" / ".env"  # the keys stay in one place


def _key(name):
    if os.environ.get(name):
        return os.environ[name]
    for line in WEEK2_ENV.read_text().splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].split(" #", 1)[0].strip().strip("\"'")
    return None


MODELS = [
    ("gemini-3.1-flash-lite", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    ("openai/gpt-oss-120b", "https://api.groq.com/openai/v1", "GROQ_API_KEY"),
]
MORE = [(m, MODELS[0][1], MODELS[0][2]) for m in ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.8-flash")] + [("qwen/qwen3.8-27b", MODELS[1][1], MODELS[1][2])]


def ask(messages, use=None, max_tokens=1500, thinking=None):
    """use: model names from an agent card, in order. Returns {text, model, tokens_in, tokens_out, seconds, errors}."""
    errors = []
    for model, url, key_name in [m for name in use for m in MODELS + MORE if m[0] == name] if use else MODELS:
        for _ in range(2):
            t0 = time.time()
            req = urllib.request.Request(
                url + "/chat/completions", method="POST",
                data=json.dumps({"model": model, "messages": messages, "max_tokens": max_tokens,
                                 **({"reasoning_effort": thinking} if thinking else {})}).encode(),
                headers={"Authorization": f"Bearer {_key(key_name)}", "Content-Type": "application/json",
                         "User-Agent": "sales-agent/1"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    out = json.loads(r.read())
                text = out["choices"][0]["message"].get("content")
                if not text:
                    raise ValueError("empty answer")
                use = out.get("usage") or {}
                return {"text": text.strip(), "model": model, "tokens_in": use.get("prompt_tokens"),
                        "tokens_out": use.get("completion_tokens"), "seconds": round(time.time() - t0, 1), "errors": errors}
            except Exception as err:
                errors.append(f"{model}: {err}")
                time.sleep(2)
    raise RuntimeError("no model answered: " + "; ".join(errors))
