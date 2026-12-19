"""Independence proof helpers (Blueprint 6.5): imports must be standard library or our own
capability modules only, no network modules, and the code must not be a copy of the original."""
import ast
import re
import sys
from pathlib import Path

NETWORK = {"socket", "ssl", "urllib", "http", "ftplib", "smtplib", "telnetlib", "xmlrpc", "imaplib", "poplib", "asyncio.streams"}
OWN_PREFIX = "app.capabilities"


def imports_of(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    names, dynamic = set(), False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
        elif isinstance(node, ast.Call):
            fn = node.func
            if (isinstance(fn, ast.Name) and fn.id == "__import__") or \
               (isinstance(fn, ast.Attribute) and fn.attr == "import_module"):
                dynamic = True
    return names, dynamic


def check_independence(paths):
    third, net, own, dyn = set(), set(), set(), []
    for p in paths:
        names, dynamic = imports_of(p)
        if dynamic:
            dyn.append(str(p))
        for n in names:
            top = n.split(".")[0]
            if n == OWN_PREFIX or n.startswith(OWN_PREFIX + "."):
                own.add(n)
            elif top in NETWORK:
                net.add(top)
            elif top not in sys.stdlib_module_names:
                third.add(n)
    return {"ok": not (third or net or dyn), "third_party": sorted(third), "network": sorted(net),
            "dynamic_imports": dyn, "own_modules": sorted(own)}


def _shingles(text, n=8):
    toks = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|\d+", text.lower())
    return {" ".join(toks[i:i + n]) for i in range(max(0, len(toks) - n + 1))}


def containment(native_text, original_texts, n=8):
    """Share of the native code's 8-token windows that also appear in the originals (0..1)."""
    mine = _shingles(native_text, n)
    if not mine:
        return 0.0
    theirs = set()
    for t in original_texts:
        theirs |= _shingles(t, n)
    return round(len(mine & theirs) / len(mine), 4)
