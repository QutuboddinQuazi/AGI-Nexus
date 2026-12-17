"""Permanently allow executables to run as MCP servers.

Running this script is the owner's explicit approval. With no arguments it
allows the Python interpreter currently running this script. Extra arguments
are added as additional executables. Use --show to print the current list.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = Path(os.environ.get("AGI_NEXUS_MCP_ALLOWLIST_FILE", ROOT / "data" / "mcp" / "allowlist.json"))


def load():
    try:
        data = json.loads(PATH.read_text())
        items = data.get("allowed_executables", [])
        return [i for i in items if isinstance(i, str)]
    except (OSError, ValueError, AttributeError):
        return []


def main(argv):
    current = load()
    if "--show" not in argv:
        wanted = [a for a in argv if not a.startswith("--")] or [sys.executable]
        for item in wanted:
            real = os.path.realpath(item)
            if real not in current:
                current.append(real)
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(json.dumps({"allowed_executables": current}, indent=2) + "\n")
    print("MCP allowlist file:", PATH)
    for item in current:
        print(" -", item)


if __name__ == "__main__":
    main(sys.argv[1:])
