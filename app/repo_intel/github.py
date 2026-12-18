"""Safe GitHub snapshot fetcher: public repos only, zip download, hardened extraction.

Rules (Batch 11): never execute repository code, never extract secrets, never trust paths
inside the archive, bound every size, only talk to GitHub hosts.
"""
import fnmatch
import re
import stat
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlparse

MAX_ZIP_BYTES = 40 * 1024 * 1024      # compressed download
MAX_ENTRIES = 50000                   # entries inside the archive
MAX_FILES = 6000                      # extracted files
MAX_FILE_BYTES = 1024 * 1024          # per extracted text file
MAX_TOTAL_BYTES = 80 * 1024 * 1024    # all extracted files together
TIMEOUT = 25
ALLOWED_HOSTS = {"codeload.github.com", "github.com"}

_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "site-packages", ".tox",
             ".mypy_cache", ".pytest_cache", ".idea", "vendor"}
LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Cargo.lock",
             "composer.lock", "Pipfile.lock", "go.sum", "uv.lock"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".svgz", ".pdf", ".zip",
              ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".jar", ".war", ".class", ".pyc", ".pyo",
              ".so", ".dll", ".dylib", ".exe", ".bin", ".o", ".a", ".wasm", ".ttf", ".otf", ".woff",
              ".woff2", ".eot", ".mp3", ".mp4", ".mov", ".avi", ".wav", ".ogg", ".onnx", ".gguf",
              ".safetensors", ".pt", ".pth", ".npy", ".npz", ".parquet", ".sqlite", ".db"}
SENSITIVE_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
                      "id_ecdsa*", ".npmrc", ".pypirc", "credentials.json", "secrets.*", "*.keystore")
SENSITIVE_OK = {".env.example", ".env.sample", ".env.template", ".env.dist"}


class RepoError(Exception):
    """A request or archive that must be refused (message is safe to show)."""


def parse_github_url(text):
    """Accept https://github.com/o/r[.git][/tree/ref], github.com/o/r, or o/r. Else refuse."""
    if not isinstance(text, str) or not text.strip() or len(text) > 300:
        raise RepoError("a GitHub repository link is required")
    raw = text.strip()
    if "://" in raw:
        parsed = urlparse(raw)
        if parsed.scheme != "https" or parsed.hostname not in ("github.com", "www.github.com"):
            raise RepoError("only https://github.com links are allowed")
        if parsed.username or parsed.password or parsed.port or parsed.query or parsed.fragment:
            raise RepoError("link must not contain credentials, port, query or fragment")
        path = parsed.path
    else:
        path = raw
        if path.startswith(("github.com/", "www.github.com/")):
            path = path.split("/", 1)[1]
    parts = [p for p in path.strip("/").split("/") if p != ""]
    if len(parts) < 2:
        raise RepoError("link must look like https://github.com/owner/repo")
    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    ref = ""
    if len(parts) > 2:
        if parts[2] != "tree" or len(parts) < 4:
            raise RepoError("only repository root or /tree/<branch> links are supported")
        ref = "/".join(parts[3:])
    if not _OWNER_RE.match(owner) or not _REPO_RE.match(repo) or repo in (".", ".."):
        raise RepoError("invalid owner or repository name")
    if ref and (not _REF_RE.match(ref) or ".." in ref or ref.startswith(("-", "/")) or "//" in ref):
        raise RepoError("invalid branch or tag name")
    return {"owner": owner, "repo": repo, "ref": ref}


def repo_id(owner, repo, ref=""):
    safe_ref = re.sub(r"[^A-Za-z0-9._-]", "_", ref) if ref else "HEAD"
    return f"{owner}__{repo}__{safe_ref}"


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlparse(newurl)
        if target.scheme != "https" or target.hostname not in ALLOWED_HOSTS:
            raise RepoError("download redirected to a host that is not allowed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_zip(owner, repo, ref="", opener=None):
    """Download the repository archive (bounded). Public repositories only, no credentials."""
    url = f"https://codeload.github.com/{owner}/{repo}/zip/{ref or 'HEAD'}"
    opener = opener or urllib.request.build_opener(_SafeRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": "AGI-Nexus-RepoIntel/1.0"})
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            chunks, size = [], 0
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_ZIP_BYTES:
                    raise RepoError(f"repository archive is larger than {MAX_ZIP_BYTES // (1024 * 1024)} MB")
                chunks.append(chunk)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RepoError("repository or branch not found (public repositories only)") from None
        raise RepoError(f"GitHub download failed (HTTP {exc.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RepoError(f"GitHub download failed: {type(exc).__name__}") from None
    return b"".join(chunks)


def _sensitive(name):
    if name in SENSITIVE_OK:
        return False
    return any(fnmatch.fnmatch(name.lower(), pat) for pat in SENSITIVE_PATTERNS)


def _clean_relative(raw):
    """Archive member path -> safe relative path (top folder removed) or None."""
    if "\\" in raw or "\x00" in raw or any(ord(c) < 32 for c in raw):
        return None
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        return None
    parts = raw.split("/")[1:]  # drop the "<repo>-<ref>/" folder
    if not parts or any(p in ("", ".", "..") for p in parts):
        return None
    return "/".join(parts)


def extract_snapshot(zip_bytes, dest):
    """Extract only safe, small, text files into `dest`. Returns stats (never file contents)."""
    import io
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    skipped = {"binary": 0, "too_large": 0, "lockfile": 0, "vendor_dirs": 0,
               "symlink": 0, "unsafe_path": 0, "sensitive": 0, "limit": 0}
    sensitive_files, files, total, truncated = [], 0, 0, False
    try:
        archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise RepoError("downloaded data is not a valid zip archive") from None
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise RepoError("archive has too many entries")
        commit = ""
        comment = (archive.comment or b"").decode("ascii", "ignore").strip()
        if re.fullmatch(r"[0-9a-f]{40}", comment):
            commit = comment
        for info in infos:
            if info.is_dir():
                continue
            if stat.S_ISLNK(info.external_attr >> 16):
                skipped["symlink"] += 1
                continue
            rel = _clean_relative(info.filename)
            if rel is None:
                skipped["unsafe_path"] += 1
                continue
            parts = rel.split("/")
            name = parts[-1]
            if any(p in SKIP_DIRS for p in parts[:-1]):
                skipped["vendor_dirs"] += 1
                continue
            if _sensitive(name):
                skipped["sensitive"] += 1
                if len(sensitive_files) < 20:
                    sensitive_files.append(rel)
                continue
            if name in LOCKFILES or name.endswith(".min.js") or name.endswith(".min.css"):
                skipped["lockfile"] += 1
                continue
            if Path(name).suffix.lower() in BINARY_EXT:
                skipped["binary"] += 1
                continue
            if info.file_size > MAX_FILE_BYTES:
                skipped["too_large"] += 1
                continue
            if files >= MAX_FILES or total >= MAX_TOTAL_BYTES:
                skipped["limit"] += 1
                truncated = True
                continue
            target = (root / rel).resolve()
            if not target.is_relative_to(root):
                skipped["unsafe_path"] += 1
                continue
            with archive.open(info) as source:
                data = source.read(MAX_FILE_BYTES + 1)  # bound even if the header lies
            if len(data) > MAX_FILE_BYTES:
                skipped["too_large"] += 1
                continue
            if b"\x00" in data[:4096]:
                skipped["binary"] += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            files += 1
            total += len(data)
    return {"commit": commit, "files_extracted": files, "bytes_extracted": total,
            "skipped": skipped, "sensitive_files": sensitive_files, "truncated": truncated}
