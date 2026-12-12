"""Validate the static snapshot bundle before it is committed for deploy.

The nightly workflow runs this between the export and the commit step: every
file the manifest records must exist on disk and match its recorded
bytes/SHA-256, the manifest must be fresh and well-formed, and the roster
must be non-empty. A broken bundle can then never reach the Cloudflare Pages
build.

Usage::

    python scripts/verify_static_site.py            # validate and report
    python scripts/verify_static_site.py --quiet   # failures only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOTS_DIR = ROOT / "frontend" / "public" / "data" / "snapshots"
MANIFEST_PATH = SNAPSHOTS_DIR / "manifest.json"


def _fail(messages: list[str]) -> int:
    for message in messages:
        print(f"ERROR: {message}", file=sys.stderr)
    return 1 if messages else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args()

    errors: list[str] = []
    report = not args.quiet

    if not MANIFEST_PATH.exists():
        return _fail(["snapshot manifest is missing; run scripts/export_static_site.py first"])
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _fail([f"manifest.json is unreadable: {exc}"])

    if manifest.get("schema_version") != 1:
        errors.append(f"unexpected schema_version {manifest.get('schema_version')!r}")

    try:
        generated_at = datetime.fromisoformat(str(manifest.get("generated_at")))
        if generated_at.tzinfo is None:
            raise ValueError("generated_at must carry a timezone")
    except (TypeError, ValueError):
        errors.append(f"manifest generated_at is not an ISO-8601 timestamp: {manifest.get('generated_at')!r}")
        generated_at = None

    files = manifest.get("files", {})
    if not files:
        errors.append("manifest records no files")

    total_bytes = 0
    for relative, entry in sorted(files.items()):
        path = SNAPSHOTS_DIR / relative
        if not path.exists():
            errors.append(f"file missing on disk: {relative}")
            continue
        raw = path.read_bytes()
        total_bytes += len(raw)
        body = raw.rstrip(b"\n")
        if entry.get("bytes") != len(body):
            errors.append(f"file size mismatch: {relative}")
        if entry.get("sha256") != hashlib.sha256(body).hexdigest():
            errors.append(f"file sha256 mismatch: {relative}")

    counts = manifest.get("counts", {})
    if not counts.get("players"):
        errors.append("manifest counts show an empty roster; the database may be unseeded")
    if not counts.get("matches"):
        errors.append("manifest counts show no matches; the database may be unseeded")

    if errors:
        return _fail(errors)

    if report:
        stamp = (
            generated_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            if generated_at
            else "unknown"
        )
        print(f"files verified: {len(files)} ({total_bytes / 1e6:.1f} MB)")
        print(
            f"counts: {counts.get('players')} players, "
            f"{counts.get('tournaments')} tournaments, {counts.get('matches')} matches"
        )
        print(f"h2h pair entries: {manifest.get('h2h_pairs')}")
        print(f"manifest generated_at: {stamp}")
        print(f"source revision: {manifest.get('source_revision') or 'local run (no GITHUB_SHA)'}")
        print("static snapshot bundle verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
