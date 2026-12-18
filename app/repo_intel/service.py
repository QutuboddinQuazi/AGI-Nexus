"""RepoIntel: fetch -> extract -> analyse -> store; then card / search / excerpt from disk."""
import json
import shutil
import time
from pathlib import Path

from app.repo_intel import analyzer, card, github
from app.repo_intel.github import RepoError


class RepoIntel:
    def __init__(self, base_dir="data/repos", fetch=None):
        self.base = Path(base_dir)
        self._fetch = fetch or github.download_zip

    # ---- ids and paths ----
    def resolve(self, text):
        parsed = github.parse_github_url(text)
        rid = github.repo_id(parsed["owner"], parsed["repo"], parsed["ref"])
        return parsed, rid

    def _dir(self, rid):
        return self.base / rid

    def _load(self, rid, name):
        try:
            return json.loads((self._dir(rid) / name).read_text())
        except (OSError, ValueError):
            return None

    def _write(self, rid, name, data):
        folder = self._dir(rid)
        folder.mkdir(parents=True, exist_ok=True)
        temp = folder / (name + ".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False))
        temp.replace(folder / name)

    # ---- operations ----
    def analyze(self, text, refresh=False, max_chars=card.DEFAULT_CARD_CHARS):
        parsed, rid = self.resolve(text)
        summary = None if refresh else self._load(rid, "analysis.json")
        cached = summary is not None
        index = self._load(rid, "index.json") if cached else None
        if summary is None or index is None:
            cached = False
            started = time.time()
            data = self._fetch(parsed["owner"], parsed["repo"], parsed["ref"])
            folder = self._dir(rid)
            snapshot = folder / "snapshot"
            if snapshot.exists():
                shutil.rmtree(snapshot)
            stats = github.extract_snapshot(data, snapshot)
            if stats["files_extracted"] == 0:
                raise RepoError("archive contained no readable text files")
            meta = {**parsed, "commit": stats["commit"], "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "archive_bytes": len(data), "skipped": stats["skipped"],
                    "sensitive_files": stats["sensitive_files"], "truncated": stats["truncated"]}
            summary, index = analyzer.analyze_tree(snapshot, meta)
            summary["seconds"] = round(time.time() - started, 2)
            self._write(rid, "index.json", index)
            self._write(rid, "analysis.json", summary)
        text_card = card.render_card(summary, index, max_chars)
        return {"repo": rid, "cached": cached, "card": text_card, "files": summary["files"],
                "raw_chars": summary["raw_chars"], "card_chars": len(text_card),
                "primary_language": summary["primary_language"], "languages": summary["languages"],
                "secrets_found": len(summary["secrets_found"]), "license": summary["license"]["guess"]}

    def _need(self, text):
        _, rid = self.resolve(text)
        summary, index = self._load(rid, "analysis.json"), self._load(rid, "index.json")
        if summary is None or index is None:
            raise RepoError("this repository has not been analysed yet: run analyze_repo first")
        return rid, summary, index

    def repo_card(self, text, max_chars=card.DEFAULT_CARD_CHARS):
        _, summary, index = self._need(text)
        return card.render_card(summary, index, max_chars)

    def search(self, text, query, limit=12, max_chars=4000):
        rid, _, index = self._need(text)
        return card.search(index, self._dir(rid) / "snapshot", query, limit, max_chars)

    def read_excerpt(self, text, path, start=1, end=None):
        rid, _, _ = self._need(text)
        return card.excerpt(self._dir(rid) / "snapshot", path, start, end)

    def list_repos(self):
        rows = []
        if self.base.is_dir():
            for folder in sorted(self.base.iterdir()):
                summary = self._load(folder.name, "analysis.json") if folder.is_dir() else None
                if summary:
                    meta = summary.get("meta", {})
                    rows.append(f"{meta.get('owner')}/{meta.get('repo')}"
                                + (f" @ {meta['ref']}" if meta.get("ref") else "")
                                + f" - {summary['files']} files, {summary['primary_language'] or 'n/a'}, "
                                  f"license {summary['license']['guess']}")
        return "\n".join(rows) if rows else "no repositories analysed yet"
