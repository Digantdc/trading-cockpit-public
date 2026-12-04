"""deploy.py — verify the public site matches local, and gate publishing on
owner approval.

WHY. Publishing today is `deploy_public.sh`: build web_public/ via
build_public.sh, then `wrangler pages deploy` to Cloudflare Pages project
digantdc-markets (live at https://markets.digantdc.com and
https://digantdc-markets.pages.dev). wrangler can exit 0 on a real failure,
and a freshly deployed build can flap at the CDN edge for ~30-60s, so "the
publish command returned 0" is not proof the live site matches what's on
disk. This module is the proof: `verify` fetches the live index.html, finds
every `?v=N` asset reference, and checks each one's version AND content
(md5) against the local copy in web/.

USAGE
  python3 -m cockpit.deploy verify [--url URL]
  python3 -m cockpit.deploy run --i-have-owner-approval [--url URL]
  python3 -m cockpit.deploy bump --dry-run
  from cockpit.deploy import verify, extract_versions

RULES (each one is load-bearing — read before changing)
1. `verify` is read-only: it only ever fetches (GET). It never builds, never
   deploys, never writes web/ or web_public/.
2. `run` refuses without --i-have-owner-approval (engagement rule: nothing
   reaches the public site without the owner's explicit "publish"). It is a
   thin wrapper — `PUBLISH_STRICT=1 ./deploy_public.sh` then `verify` — and
   notifies (critical, deduped) when either step fails.
3. `bump` never edits web/index.html. The main session owns that file; bump
   only prints what a version bump WOULD change.
4. CDN flap tolerance: a mismatch is retried up to 3 times, 20s apart,
   before verify declares it real.
5. No secrets: this module never reads .env directly and never prints an
   NTFY_TOPIC or other secret value — cockpit.notify owns that.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

try:  # python.org builds ship without system CAs — same fix as notify.py
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:  # pragma: no cover - fallback when certifi is absent
    _SSL = ssl.create_default_context()

from cockpit import notify
from cockpit.settings import ROOT, WEB_DIR

DEFAULT_LIVE_BASE = "https://markets.digantdc.com"
DEPLOY_SCRIPT = ROOT / "deploy_public.sh"
# Cloudflare's edge 403s the default urllib UA on this domain; a normal
# browser-style UA is all that's needed for a plain GET of our own public site.
_UA = "Mozilla/5.0 (compatible; cockpit-deploy-verify/1.0)"
# `?v=N` locally; `?v=N.<content hash>` on the public site (pipeline/stamp_public.py stamps the
# build so a forgotten bump can never pin a stale file for the year _headers lets caches keep it).
_ASSET_RE = re.compile(r'(?:href|src)="([^"?>]+)\?v=([0-9]+(?:\.[0-9a-f]+)?)"')


def extract_versions(html: str) -> dict:
    """{asset path: version string} for every `href/src="path?v=N"` in html,
    in first-seen order. Pure function — no I/O."""
    versions: dict = {}
    for m in _ASSET_RE.finditer(html or ""):
        versions.setdefault(m.group(1), m.group(2))
    return versions


def vnum(v):
    """The hand-bumped number of a `?v=` ref: only N is compared between local and live; the
    public hash suffix is what the md5 check covers (the live fetch uses the full stamped ref)."""
    return v.split(".", 1)[0] if isinstance(v, str) else v


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def _normalize_base(url: str) -> str:
    url = url.rstrip("/")
    if url.endswith("/index.html"):
        url = url[: -len("/index.html")]
    return url


def _fetch(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as resp:
        return resp.read()


# Assets build_public.sh strips from the PUBLIC index on purpose (2026-10-19): the live IBKR book lens is
# localhost-only, so its script and stylesheet are expected to be absent live. They are reported as 'private',
# never as a mismatch. Keep in step with the exclude/sed lines in build_public.sh.
PRIVATE_ASSETS = {"book_lens.js", "book_lens.css"}


def verify(url: str | None = None, retries: int = 3, delay: float = 20.0,
           root: Path = WEB_DIR) -> tuple:
    """Compare the live site's `?v=` refs + asset md5 against local web/.

    Returns (rc, rows). rc is 0 when every referenced asset's version AND
    (for .js/.css) content md5 match; 1 otherwise. A mismatch is retried up
    to `retries` times, `delay` seconds apart, to ride out CDN edge flap.
    """
    base = _normalize_base(url or DEFAULT_LIVE_BASE)
    local_html = (root / "index.html").read_text(encoding="utf-8")
    local_versions = extract_versions(local_html)

    rows: list = []
    all_match = False
    attempts = max(1, retries)
    for attempt in range(1, attempts + 1):
        rows = []
        all_match = True
        try:
            live_html = _fetch(f"{base}/index.html").decode("utf-8", "replace")
            live_versions = extract_versions(live_html)
        except Exception:
            all_match = False
            for asset, local_v in local_versions.items():
                rows.append({"asset": asset, "local_v": local_v, "live_v": None, "md5_match": None})
            if attempt < attempts:
                time.sleep(delay)
            continue

        for asset, local_v in local_versions.items():
            live_v = live_versions.get(asset)
            if asset in PRIVATE_ASSETS and live_v is None:
                rows.append({"asset": asset, "local_v": local_v, "live_v": None, "md5_match": None, "private": True})
                continue
            md5_match = None
            if asset.endswith((".js", ".css")):
                local_path = root / asset
                if local_path.is_file():
                    local_md5 = md5_bytes(local_path.read_bytes())
                    if live_v is not None:
                        try:
                            live_md5 = md5_bytes(_fetch(f"{base}/{asset}?v={live_v}"))
                            md5_match = (live_md5 == local_md5)
                        except Exception:
                            md5_match = False
            rows.append({"asset": asset, "local_v": vnum(local_v), "live_v": vnum(live_v), "md5_match": md5_match})
            if vnum(live_v) != vnum(local_v) or md5_match is False:
                all_match = False

        if all_match:
            break
        if attempt < attempts:
            time.sleep(delay)

    return (0 if all_match else 1), rows


def format_table(rows: list) -> str:
    if not rows:
        return "(no ?v= asset references found)"
    w = max(len(r["asset"]) for r in rows)
    header = f"{'asset':<{w}}  {'local_v':>8}  {'live_v':>8}  md5"
    lines = [header, "-" * len(header)]
    for r in rows:
        local_v, live_v = r["local_v"], r["live_v"]
        flag = "" if live_v == local_v else ("  private (stripped from the public build)" if r.get("private") else "  *v mismatch")
        if r["md5_match"] is None:
            md5s = "n/a"
        else:
            md5s = "ok" if r["md5_match"] else "MISMATCH"
        lines.append(f"{r['asset']:<{w}}  {str(local_v):>8}  {str(live_v):>8}  {md5s}{flag}")
    return "\n".join(lines)


def _run_deploy_public_sh() -> int:
    """Isolated so tests can mock the subprocess call cleanly. Never called
    by verify(), by bump(), or by anything in this file except cmd_run()
    after its approval gate."""
    env = dict(os.environ, PUBLISH_STRICT="1")
    proc = subprocess.run([str(DEPLOY_SCRIPT)], cwd=str(ROOT), env=env)
    return proc.returncode


def cmd_run(args) -> int:
    if not getattr(args, "approved", False):
        print(
            "deploy run: refused — pass --i-have-owner-approval. Nothing reaches the "
            "public site without the owner's explicit \"publish\" (engagement rule).",
            file=sys.stderr,
        )
        return 2

    print("deploy run: PUBLISH_STRICT=1 ./deploy_public.sh")
    deploy_rc = _run_deploy_public_sh()
    print(f"deploy run: deploy_public.sh exited {deploy_rc}; verifying…")
    verify_rc, rows = verify(url=getattr(args, "url", None))
    print(format_table(rows))
    rc = deploy_rc if deploy_rc != 0 else verify_rc
    if rc != 0:
        notify.send(
            "Publish failed",
            f"deploy run: deploy_public.sh rc={deploy_rc}, verify rc={verify_rc}. "
            "Live site may not match local web/.",
            critical=True, key="publish-failed", dedupe=180,
        )
    return rc


def cmd_bump(args) -> int:
    """Never edits web/index.html — the main session owns that file. Only
    prints which `?v=` references a bump would change."""
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    versions = extract_versions(html)
    if not versions:
        print("bump: no ?v= references found in web/index.html")
        return 0
    print(f"bump --dry-run: web/index.html has {len(versions)} versioned asset(s); "
          f"index.html is NOT edited (the main session owns it):")
    for asset, v in versions.items():
        try:
            nxt = str(int(v) + 1)
        except ValueError:
            nxt = "?"
        print(f"  {asset:<20} {v} -> {nxt}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="cockpit deploy",
        description="Verify the public site against local web/, or publish it (owner-approval gated).",
    )
    url_help = ("check this deployment URL instead of %s (e.g. a hashed Cloudflare "
                "Pages preview)" % DEFAULT_LIVE_BASE)
    # --url is defined both here (for a bare `deploy` / `deploy --verify-only`
    # invocation, which defaults to verify) AND on each subparser below —
    # argparse subparsers do NOT inherit a parent-only flag placed after the
    # subcommand token, so `deploy verify --url X` needs its own copy.
    ap.add_argument("--url", default=None, help=url_help)
    ap.add_argument("--verify-only", action="store_true",
                     help="explicit alias for the default 'verify' action")
    sub = ap.add_subparsers(dest="cmd")

    v = sub.add_parser("verify", help="compare live ?v= + asset md5 against local web/ (default)")
    v.add_argument("--url", default=None, help=url_help)

    r = sub.add_parser("run", help="PUBLISH_STRICT=1 ./deploy_public.sh, then verify; notifies on failure")
    r.add_argument("--i-have-owner-approval", action="store_true", dest="approved",
                    help="required — nothing publishes without this")
    r.add_argument("--url", default=None, help=url_help)

    b = sub.add_parser("bump", help="print which web/index.html ?v= refs a bump would change; never edits it")
    b.add_argument("--dry-run", action="store_true", help="no-op: bump only ever prints")
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)
    cmd = a.cmd or "verify"

    if cmd == "verify":
        rc, rows = verify(url=a.url)
        print(format_table(rows))
        print("OK — live matches local" if rc == 0 else "MISMATCH — live differs from local build")
        return rc
    if cmd == "run":
        return cmd_run(a)
    if cmd == "bump":
        return cmd_bump(a)
    ap.error(f"unknown command {cmd!r}")
    return 2  # pragma: no cover - ap.error() exits


if __name__ == "__main__":
    sys.exit(main())
