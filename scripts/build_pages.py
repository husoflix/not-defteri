#!/usr/bin/env python3
"""Build static GitHub Pages output directory (`docs/`) from `frontend/`.

Injects `API_BASE_URL` into `docs/config.js`, writes `.nojekyll` and `404.html`,
and runs a strict secret/path safety check so no `.env` values or root `/static/`
paths can ever be published to GitHub Pages.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
DOCS_DIR = ROOT_DIR / "docs"

DEFAULT_API_BASE_URL = "https://not-defteri-zeta.vercel.app"

FORBIDDEN_PATTERNS = [
    re.compile(r"TURSO_AUTH_TOKEN", re.IGNORECASE),
    re.compile(r"TURSO_DATABASE_URL", re.IGNORECASE),
    re.compile(r"APP_SECRET_KEY", re.IGNORECASE),
    re.compile(r"\.turso\.io", re.IGNORECASE),
    re.compile(r"libsql://", re.IGNORECASE),
    re.compile(r"eyJhbGci"),
]


def _normalize_api_url(raw: str) -> str:
    url = raw.strip().rstrip("/")
    if not url:
        return DEFAULT_API_BASE_URL
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise ValueError(f"API_BASE_URL must start with http:// or https://, got: {url}")
    return url


def _audit_docs(docs_dir: Path) -> None:
    issues: list[str] = []
    for path in docs_dir.rglob("*"):
        if not path.is_file():
            continue
        if path.name.startswith(".env"):
            issues.append(f"Forbidden env file in docs: {path.relative_to(ROOT_DIR)}")
            continue
        if path.suffix.lower() not in {".html", ".css", ".js", ".json", ".svg", ".txt", ".md"}:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for pat in FORBIDDEN_PATTERNS:
            if pat.search(content):
                issues.append(f"Forbidden pattern '{pat.pattern}' found in {path.relative_to(ROOT_DIR)}")
        if path.name == "index.html" and "/static/" in content:
            issues.append(f"Legacy /static/ path found in {path.relative_to(ROOT_DIR)}")
        if path.name == "config.js" and '"__API_BASE_URL__"' in content:
            # Verify the placeholder was replaced (the comparison line stays inside config.js,
            # so check the assignment line specifically)
            if 'const BUILD_API_BASE_URL = "__API_BASE_URL__";' in content:
                issues.append("BUILD_API_BASE_URL placeholder was not replaced in docs/config.js")

    if issues:
        for msg in issues:
            print(f"[ERROR] {msg}", file=sys.stderr)
        sys.exit(1)


def build() -> None:
    if not FRONTEND_DIR.exists():
        print(f"[ERROR] Frontend directory not found: {FRONTEND_DIR}", file=sys.stderr)
        sys.exit(1)

    api_base_url = _normalize_api_url(os.getenv("API_BASE_URL", DEFAULT_API_BASE_URL))

    if DOCS_DIR.exists():
        shutil.rmtree(DOCS_DIR)
    shutil.copytree(FRONTEND_DIR, DOCS_DIR)

    # Inject API_BASE_URL into docs/config.js
    cfg_path = DOCS_DIR / "config.js"
    cfg_text = cfg_path.read_text(encoding="utf-8")
    target = 'const BUILD_API_BASE_URL = "__API_BASE_URL__";'
    replacement = f'const BUILD_API_BASE_URL = "{api_base_url}";'
    if target not in cfg_text:
        print("[ERROR] Could not locate BUILD_API_BASE_URL placeholder in frontend/config.js", file=sys.stderr)
        sys.exit(1)
    cfg_path.write_text(cfg_text.replace(target, replacement, 1), encoding="utf-8")

    # GitHub Pages markers & SPA fallback
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")
    shutil.copy2(DOCS_DIR / "index.html", DOCS_DIR / "404.html")

    _audit_docs(DOCS_DIR)
    print(f"Built docs/ successfully with API_BASE_URL={api_base_url}")


if __name__ == "__main__":
    build()
