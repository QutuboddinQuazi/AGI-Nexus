"""List the models your AI provider really offers and (with --auto) save good ones to .env.
Never prints the API key. Usage: python scripts/ai_models.py [--auto]"""
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFERRED = [
    "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai/gpt-oss-20b",
    "openai/gpt-oss-120b", "meta-llama/llama-4-scout-17b-16e-instruct", "qwen/qwen3-32b",
]
NOT_CHAT = ("whisper", "tts", "guard", "embed", "orpheus", "playai", "distil-whisper", "safeguard")


def load_env(path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def choose_models(ids, limit=2):
    chat = [i for i in ids if not any(bad in i.lower() for bad in NOT_CHAT)]
    picked = [m for m in PREFERRED if m in chat][:limit]
    for m in sorted(chat):
        if len(picked) >= limit:
            break
        if m not in picked:
            picked.append(m)
    return picked


def save_models(env_path, models):
    lines = env_path.read_text().splitlines() if env_path.exists() else []
    lines = [ln for ln in lines if not ln.startswith("AGI_NEXUS_AI_MODELS=")]
    lines.append("AGI_NEXUS_AI_MODELS='" + ",".join(models) + "'")
    env_path.write_text("\n".join(lines) + "\n")
    os.chmod(env_path, 0o600)


def main(argv):
    load_env(ROOT / ".env")
    base, key = os.environ.get("AGI_NEXUS_AI_BASE_URL", ""), os.environ.get("AGI_NEXUS_AI_API_KEY", "")
    if not base or not key:
        print("Missing AGI_NEXUS_AI_BASE_URL or AGI_NEXUS_AI_API_KEY in .env")
        return 1
    req = urllib.request.Request(base.rstrip("/") + "/models",
                                 headers={"Authorization": f"Bearer {key}", "User-Agent": "AGI-Nexus/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            ids = sorted(m["id"] for m in json.load(resp)["data"])
    except Exception as exc:
        print("LIST FAILED:", str(exc).replace(key, "***")[:300])
        return 2
    print(len(ids), "models:", ", ".join(ids))
    if "--auto" in argv:
        chosen = choose_models(ids)
        if not chosen:
            print("No chat model found.")
            return 3
        save_models(ROOT / ".env", chosen)
        print("Saved to .env:", ", ".join(chosen))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
