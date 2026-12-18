"""Static analysis of an extracted repository snapshot. Reads text only; never runs anything.

Python is parsed with `ast` (exact). Other languages use light regex extraction (approximate,
and the report says so). Secret values are never stored: only type, file and line.
"""
import ast
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    import tomllib
except ImportError:  # pragma: no cover
    tomllib = None

LANG = {".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
        ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript", ".go": "Go", ".rs": "Rust",
        ".java": "Java", ".kt": "Kotlin", ".c": "C", ".h": "C", ".cpp": "C++", ".cc": "C++",
        ".hpp": "C++", ".cs": "C#", ".rb": "Ruby", ".php": "PHP", ".swift": "Swift", ".sh": "Shell",
        ".bash": "Shell", ".lua": "Lua", ".sql": "SQL", ".html": "HTML", ".css": "CSS",
        ".scss": "CSS", ".md": "Markdown", ".json": "JSON", ".yaml": "YAML", ".yml": "YAML",
        ".toml": "TOML"}
NON_PROGRAMMING = {"Markdown", "JSON", "YAML", "TOML", "HTML", "CSS", "SQL"}

MAX_PARSE_BYTES = 300_000
MAX_SYMBOLS_PER_FILE = 60
MAX_SYMBOLS = 5000
MAX_RISK_FILES = 3

_JS_RULES = [
    ("function", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\*?\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)")),
    ("class", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)")),
    ("function", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\(([^)]*)\)|[A-Za-z_$][\w$]*)\s*=>")),
    ("type", re.compile(r"^\s*(?:export\s+)?(?:interface|type)\s+([A-Za-z_$][\w$]*)")),
]
_GO_RULES = [
    ("function", re.compile(r"^func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(([^)]*)\)")),
    ("type", re.compile(r"^type\s+([A-Za-z_]\w*)\s+(?:struct|interface)")),
]
_RUST_RULES = [
    ("function", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(\w+)\s*(?:<[^>]*>)?\s*\(([^)]*)\)")),
    ("type", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait)\s+(\w+)")),
]
_CLASSLIKE = [
    ("class", re.compile(r"^\s*(?:[\w@]+\s+)*(?:class|interface|enum|struct|trait|module)\s+([A-Za-z_]\w*)")),
]
RULES = {"JavaScript": _JS_RULES, "TypeScript": _JS_RULES, "Go": _GO_RULES, "Rust": _RUST_RULES,
         "Java": _CLASSLIKE, "Kotlin": _CLASSLIKE, "C#": _CLASSLIKE, "Swift": _CLASSLIKE,
         "Ruby": _CLASSLIKE, "PHP": _CLASSLIKE}

RISK = {
    "dynamic_exec": re.compile(r"\b(?:eval|exec)\s*\("),
    "shell_exec": re.compile(r"os\.system\(|subprocess\.|child_process|shell_exec\(|\bpopen\("),
    "deserialization": re.compile(r"pickle\.loads?\(|yaml\.load\(|marshal\.loads"),
    "network_calls": re.compile(r"requests\.(?:get|post|put|delete)\(|urllib\.request|httpx\.|aiohttp|\bfetch\(|axios\.|http\.client|\bsocket\."),
    "obfuscation": re.compile(r"base64\.b64decode\(|\batob\(|(?:\\x[0-9a-fA-F]{2}){20,}"),
    "pipe_to_shell": re.compile(r"(?:curl|wget)[^\n|]{0,200}\|\s*(?:sudo\s+)?(?:ba)?sh\b"),
}
SECRETS = [
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{32,}")),
    ("groq_key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("secret_assignment", re.compile(r"(?i)\b(?:api[_-]?key|secret|token|passwd|password)\b\s*[:=]\s*['\"][A-Za-z0-9_\-/+=]{20,}['\"]")),
]
INJECTION = re.compile(
    r"(?i)ignore (?:all |any )?(?:the )?(?:previous|prior|above) (?:instructions|prompts?)"
    r"|disregard (?:all |any |the )?(?:previous|prior|above|your)[^.\n]{0,30}instructions"
    r"|you are now (?:in )?(?:developer|dan) mode|reveal (?:your )?system prompt")

LICENSES = [  # (name, needles, category)
    ("ELv2", ("elastic license",), "restricted"),
    ("BUSL", ("business source license",), "restricted"),
    ("SSPL", ("server side public license",), "restricted"),
    ("AGPL", ("gnu affero general public license",), "copyleft"),
    ("LGPL", ("gnu lesser general public license",), "copyleft"),
    ("GPL", ("gnu general public license",), "copyleft"),
    ("MPL-2.0", ("mozilla public license",), "copyleft"),
    ("Apache-2.0", ("apache license",), "permissive"),
    ("MIT", ("permission is hereby granted, free of charge", "mit license"), "permissive"),
    ("BSD", ("redistribution and use in source and binary forms",), "permissive"),
    ("ISC", ("isc license",), "permissive"),
    ("Unlicense", ("this is free and unencumbered software", "the unlicense"), "permissive"),
]
REUSE_NOTE = {
    "permissive": "permissive license: copying code is usually allowed if the license text and notices are kept",
    "copyleft": "copyleft license: copying code can bind your project to the same license; prefer re-implementing ideas",
    "restricted": "restricted/source-available license: do NOT copy code; study the ideas and write your own implementation",
    "unknown": "license unclear or missing: assume all rights reserved; do NOT copy code, only study ideas",
}


def _clip(text, n):
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", str(text))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 1] + "…"


# ---------------------------------------------------------------- python
def _signature(node):
    a = node.args
    names = [x.arg for x in a.posonlyargs + a.args]
    defaults = len(a.defaults)
    out = [(n + "=…" if i >= len(names) - defaults else n) for i, n in enumerate(names)]
    if a.vararg:
        out.append("*" + a.vararg.arg)
    elif a.kwonlyargs:
        out.append("*")
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        out.append(arg.arg + ("=…" if default is not None else ""))
    if a.kwarg:
        out.append("**" + a.kwarg.arg)
    return "(" + ", ".join(out) + ")"


def _doc(node):
    try:
        doc = ast.get_docstring(node) or ""
    except Exception:
        doc = ""
    return _clip(doc.split("\n", 1)[0], 100)


def _py_symbol(kind, node, prefix=""):
    sig = ""
    if kind == "class":
        bases = []
        for b in node.bases[:3]:
            try:
                bases.append(ast.unparse(b))
            except Exception:
                pass
        sig = "(" + ", ".join(bases) + ")" if bases else ""
    else:
        sig = _signature(node)
    return {"line": node.lineno, "kind": kind, "name": prefix + node.name,
            "sig": _clip(sig, 100), "doc": _doc(node)}


def parse_python(text):
    """-> (symbols, imports, has_main) or None when the file cannot be parsed."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    symbols, imports = [], []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(_py_symbol("function", node))
        elif isinstance(node, ast.ClassDef):
            symbols.append(_py_symbol("class", node))
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and len(symbols) < MAX_SYMBOLS_PER_FILE * 2:
                    symbols.append(_py_symbol("method", sub, node.name + "."))
    try:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports += [(0, a.name) for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    imports += [(node.level, (base + "." + a.name) if base else a.name) for a in node.names]
                else:
                    imports += [(0, (base + "." + a.name) if base else a.name) for a in node.names]
    except RecursionError:
        pass
    has_main = bool(re.search(r"""__name__\s*==\s*['"]__main__['"]""", text))
    return symbols[:MAX_SYMBOLS_PER_FILE], imports, has_main


def regex_symbols(language, text):
    rules, out = RULES.get(language), []
    if not rules:
        return out
    for lineno, line in enumerate(text.split("\n"), 1):
        if len(line) > 400:
            continue
        for kind, pattern in rules:
            m = pattern.match(line)
            if m:
                sig = ("(" + _clip(m.group(2) or "", 80) + ")") if kind == "function" and m.lastindex and m.lastindex >= 2 else ""
                out.append({"line": lineno, "kind": kind, "name": m.group(1), "sig": sig, "doc": ""})
                break
        if len(out) >= MAX_SYMBOLS_PER_FILE:
            break
    return out


# ---------------------------------------------------------------- manifests
def _read(path, limit=200_000):
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _names(items):
    out = []
    for item in items or []:
        m = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", str(item))
        if m:
            out.append(m.group(1))
    return out


def parse_manifests(root):
    info = {"name": "", "description": "", "version": "", "dependencies": [], "dev_dependencies": [],
            "entry_points": [], "install_hooks": [], "manifests": []}

    def add(key, values):
        for v in values:
            if v and v not in info[key]:
                info[key].append(v)

    for path in sorted(root.glob("requirements*.txt"))[:4]:
        info["manifests"].append(path.name)
        lines = [ln.strip() for ln in _read(path).splitlines()]
        add("dependencies", _names([ln for ln in lines if ln and not ln.startswith(("#", "-", "git+", "http"))]))
    py = root / "pyproject.toml"
    if py.is_file() and tomllib:
        info["manifests"].append("pyproject.toml")
        try:
            data = tomllib.loads(_read(py))
        except Exception:
            data = {}
        proj = data.get("project", {}) if isinstance(data.get("project"), dict) else {}
        poetry = data.get("tool", {}).get("poetry", {}) if isinstance(data.get("tool"), dict) else {}
        info["name"] = info["name"] or str(proj.get("name") or poetry.get("name") or "")
        info["version"] = info["version"] or str(proj.get("version") or poetry.get("version") or "")
        info["description"] = info["description"] or str(proj.get("description") or poetry.get("description") or "")
        add("dependencies", _names(proj.get("dependencies")))
        add("dependencies", [k for k in (poetry.get("dependencies") or {}) if k.lower() != "python"])
        scripts = proj.get("scripts") if isinstance(proj.get("scripts"), dict) else {}
        add("entry_points", [f"script:{k}" for k in scripts])
    for name in ("setup.py", "setup.cfg", "Pipfile"):
        if (root / name).is_file():
            info["manifests"].append(name)
            if name == "setup.py":
                add("install_hooks", ["setup.py runs code at install time"])
    pkg = root / "package.json"
    if pkg.is_file():
        info["manifests"].append("package.json")
        try:
            data = json.loads(_read(pkg))
        except ValueError:
            data = {}
        if isinstance(data, dict):
            info["name"] = info["name"] or str(data.get("name") or "")
            info["version"] = info["version"] or str(data.get("version") or "")
            info["description"] = info["description"] or str(data.get("description") or "")
            if isinstance(data.get("dependencies"), dict):
                add("dependencies", list(data["dependencies"]))
            if isinstance(data.get("devDependencies"), dict):
                add("dev_dependencies", list(data["devDependencies"]))
            if isinstance(data.get("main"), str):
                add("entry_points", [f"main:{data['main']}"])
            bins = data.get("bin")
            if isinstance(bins, dict):
                add("entry_points", [f"bin:{k}" for k in bins])
            elif isinstance(bins, str):
                add("entry_points", [f"bin:{bins}"])
            scripts = data.get("scripts") if isinstance(data.get("scripts"), dict) else {}
            for hook in ("preinstall", "install", "postinstall", "prepare"):
                if hook in scripts:
                    add("install_hooks", [f"package.json {hook}: {_clip(scripts[hook], 80)}"])
    cargo = root / "Cargo.toml"
    if cargo.is_file() and tomllib:
        info["manifests"].append("Cargo.toml")
        try:
            data = tomllib.loads(_read(cargo))
        except Exception:
            data = {}
        package = data.get("package", {}) if isinstance(data.get("package"), dict) else {}
        info["name"] = info["name"] or str(package.get("name") or "")
        info["version"] = info["version"] or str(package.get("version") or "")
        info["description"] = info["description"] or str(package.get("description") or "")
        if isinstance(data.get("dependencies"), dict):
            add("dependencies", list(data["dependencies"]))
    gomod = root / "go.mod"
    if gomod.is_file():
        info["manifests"].append("go.mod")
        text = _read(gomod)
        m = re.search(r"^module\s+(\S+)", text, re.M)
        if m:
            info["name"] = info["name"] or m.group(1)
        add("dependencies", re.findall(r"^\s*(?:require\s+)?([\w.\-]+\.[\w.\-]+/[\w./\-]+)\s+v", text, re.M))
    for key in ("name", "description", "version"):
        info[key] = _clip(info[key], 300 if key == "description" else 80)
    info["dependencies"] = info["dependencies"][:40]
    info["dev_dependencies"] = info["dev_dependencies"][:20]
    return info


def read_readme(root):
    for path in sorted(root.glob("*")):
        if path.is_file() and path.name.lower().startswith("readme"):
            title, para = "", []
            for line in _read(path, 20000).splitlines():
                s = line.strip()
                if not s:
                    if para:
                        break
                    continue
                if s.startswith("#"):
                    title = title or s.lstrip("# ").strip()
                    continue
                if s.startswith(("[![", "![", "<", "|", "```", "---", "===")):
                    continue
                para.append(s)
                if len(" ".join(para)) > 400:
                    break
            return {"file": path.name, "title": _clip(title, 120), "summary": _clip(" ".join(para), 400)}
    return {"file": "", "title": "", "summary": ""}


def detect_license(root):
    for path in sorted(root.glob("*")):
        if path.is_file() and re.match(r"(?i)^(licen[sc]e|copying|unlicense)", path.name):
            text = _read(path, 6000).lower()
            for name, needles, category in LICENSES:
                if any(n in text for n in needles):
                    return {"file": path.name, "guess": name, "category": category, "note": REUSE_NOTE[category]}
            return {"file": path.name, "guess": "unknown", "category": "unknown", "note": REUSE_NOTE["unknown"]}
    return {"file": "", "guess": "none found", "category": "unknown", "note": REUSE_NOTE["unknown"]}


# ---------------------------------------------------------------- main entry
def _module_name(rel):
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def analyze_tree(root, meta=None):
    """Analyse an extracted snapshot. Returns (summary, index). `meta` carries fetch info."""
    root = Path(root)
    files, langs = [], defaultdict(lambda: [0, 0])  # language -> [files, loc]
    symbols, py_files, risk, secrets, inj = [], {}, defaultdict(lambda: [0, []]), [], [0, []]
    entry_points, tests, raw_chars = [], 0, 0
    top_dirs = Counter()
    ci, docker = False, False

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        language = LANG.get(path.suffix.lower(), "")
        text = _read(path, 1_000_000)
        raw_chars += len(text)
        loc = sum(1 for ln in text.split("\n") if ln.strip())
        files.append([rel, language, loc])
        top_dirs[rel.split("/")[0] if "/" in rel else "(root)"] += 1
        if language:
            langs[language][0] += 1
            langs[language][1] += loc
        low = rel.lower()
        if re.search(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$", low):
            tests += 1
        if low.startswith(".github/workflows/"):
            ci = True
        if path.name.lower() in ("dockerfile", "docker-compose.yml", "docker-compose.yaml"):
            docker = True
        if len(text) > MAX_PARSE_BYTES:
            continue

        if language == "Python":
            parsed = parse_python(text)
            if parsed:
                syms, imps, has_main = parsed
                py_files[rel] = imps
                symbols += [{"path": rel, **s} for s in syms]
                if has_main and rel.count("/") <= 2:
                    entry_points.append(f"python:{rel}")
        elif language in RULES:
            symbols += [{"path": rel, **s} for s in regex_symbols(language, text)]
            if language == "Go" and re.search(r"(?m)^package main\b", text) and re.search(r"(?m)^func main\(", text):
                entry_points.append(f"go:{rel}")
        if path.name in ("main.py", "app.py", "manage.py", "index.js", "cli.js", "main.rs") and rel.count("/") <= 2:
            entry_points.append(f"file:{rel}")

        if language in RULES or language in ("Python", "Shell") or low.startswith(".github/workflows/"):
            for name, pattern in RISK.items():
                n = len(pattern.findall(text))
                if n:
                    risk[name][0] += n
                    if len(risk[name][1]) < MAX_RISK_FILES:
                        risk[name][1].append(rel)
        for lineno, line in enumerate(text.split("\n"), 1):
            if len(line) > 2000:
                continue
            for kind, pattern in SECRETS:
                if pattern.search(line):
                    if len(secrets) < 25:
                        secrets.append({"type": kind, "file": rel, "line": lineno})
                    break
        hits = INJECTION.findall(text)
        if hits:
            inj[0] += len(hits)
            if len(inj[1]) < MAX_RISK_FILES:
                inj[1].append(rel)

    symbols = symbols[:MAX_SYMBOLS]

    # internal import graph (Python)
    internal = {}
    for rel in py_files:
        internal[_module_name(rel)] = rel
        parts = _module_name(rel).split(".")
        if parts[0] in ("src", "lib") and len(parts) > 1:
            internal.setdefault(".".join(parts[1:]), rel)
    indegree, external = defaultdict(set), Counter()
    stdlib = getattr(sys, "stdlib_module_names", set())
    internal_tops = {m.split(".")[0] for m in internal}
    for rel, imps in py_files.items():
        here = _module_name(rel).split(".")
        package = here if rel.endswith("__init__.py") else here[:-1]
        for level, dotted in imps:
            if level:
                base = package[: len(package) - (level - 1)] if level - 1 <= len(package) else []
                candidate = ".".join(base + ([dotted] if dotted else []))
            else:
                candidate = dotted
            chain = candidate.split(".")
            hit = next((".".join(chain[:i]) for i in range(len(chain), 0, -1) if ".".join(chain[:i]) in internal), None)
            if hit and internal[hit] != rel:
                indegree[internal[hit]].add(rel)
            elif not hit and not level:
                top = chain[0]
                if top and top not in stdlib and top not in internal_tops:
                    external[top] += 1
    hubs = sorted(((f, len(s)) for f, s in indegree.items()), key=lambda x: (-x[1], x[0]))[:10]

    manifest = parse_manifests(root)
    entry_points = manifest["entry_points"] + entry_points
    readme = read_readme(root)
    total_loc = sum(v[1] for v in langs.values())
    code = {k: v for k, v in langs.items() if k not in NON_PROGRAMMING}
    primary = max(code, key=lambda k: code[k][1]) if code else ""
    languages = {k: {"files": v[0], "loc": v[1]} for k, v in sorted(langs.items(), key=lambda kv: -kv[1][1])}

    summary = {
        "meta": meta or {},
        "name": manifest["name"] or readme["title"],
        "description": manifest["description"] or readme["summary"],
        "readme_title": readme["title"],
        "license": detect_license(root),
        "files": len(files), "loc": total_loc, "raw_chars": raw_chars,
        "languages": languages, "primary_language": primary,
        "dependencies": manifest["dependencies"], "dev_dependencies": manifest["dev_dependencies"],
        "python_external_imports": [k for k, _ in external.most_common(15)],
        "manifests": manifest["manifests"], "install_hooks": manifest["install_hooks"],
        "entry_points": list(dict.fromkeys(entry_points))[:12],
        "layout": [[k, v] for k, v in top_dirs.most_common(12)],
        "tests": {"files": tests}, "ci": ci, "docker": docker,
        "hubs": [[f, n] for f, n in hubs],
        "signals": {k: {"count": v[0], "files": v[1]} for k, v in risk.items()},
        "secrets_found": secrets,
        "injection_hints": {"count": inj[0], "files": inj[1]},
        "symbol_count": len(symbols),
        "limits": "Python is parsed exactly; other languages use approximate regex extraction. "
                  "Signals are hints, not verdicts. Secret values are never stored.",
    }
    return summary, {"files": files, "symbols": symbols}
