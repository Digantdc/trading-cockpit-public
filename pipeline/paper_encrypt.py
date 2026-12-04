"""Publish the paper book to the PUBLIC site as an encrypted blob only you can open.

    python3 pipeline/paper_encrypt.py                 # web_public/data/paper.enc.json
    python3 pipeline/paper_encrypt.py --check         # verify a build round-trips

THE PROBLEM. markets.digantdc.com is a static Cloudflare Pages site: every visitor
gets byte-identical files, so "visible to me, invisible to everyone else" cannot be
done by choosing what to upload. build_public.sh therefore ships an EMPTY paper.json
and off-localhost the tab falls back to the browser's own localStorage — which means
the book only exists on the one machine that typed it, and loses alpha vs SPY, alpha
vs sector and MFE/MAE because a browser cannot compute them.

THE FIX. Upload the fully-scored book as ciphertext. AES-256-GCM under a key derived
from a passphrase with PBKDF2-HMAC-SHA256; the passphrase never leaves this Mac and
is never written into web_public/. Anyone who downloads paper.enc.json gets 40KB of
noise. The tab asks for the passphrase once per device, derives the same key in
WebCrypto, and decrypts in the browser — so the published book keeps every pipeline
column instead of degrading to the browser scorer.

GCM is authenticated, so a tampered or truncated file fails to decrypt rather than
silently yielding wrong rows. The salt and IV are fresh on every build, which is why
two builds of an unchanged book produce different ciphertext — that is correct, not
churn.

PASSPHRASE, first match wins:
    1. $PAPER_PASSPHRASE
    2. sp500-dashboard/.paper-passphrase   (first line; chmod 600; never published)
If neither exists this SKIPS cleanly (exit 0) so the nightly pipeline never breaks
and the live site simply keeps the empty book.
"""
import argparse
import base64
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

DIR = Path(__file__).resolve().parent.parent
SCORED = DIR / "web" / "paper_placeholder"          # replaced below
SCORED = DIR / "web" / "data" / "paper.json"
OUT = DIR / "web_public" / "data" / "paper.enc.json"
PASS_FILE = DIR / ".paper-passphrase"
SALT_FILE = DIR / ".paper-salt"
ITERATIONS = 250_000                                 # ~0.2s in WebCrypto on a phone
b64 = lambda b: base64.b64encode(b).decode()


def passphrase():
    p = os.environ.get("PAPER_PASSPHRASE")
    if p and p.strip():
        return p.strip()
    if PASS_FILE.exists():
        first = PASS_FILE.read_text().splitlines()
        if first and first[0].strip():
            return first[0].strip()
    return None


def derive(pw, salt):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt,
                      iterations=ITERATIONS).derive(pw.encode())


def salt_bytes():
    """STABLE across builds, on purpose.

    The key is derived from (passphrase, salt), and each browser caches the DERIVED
    key so you type the passphrase once per device. A fresh salt every build would
    change the key every build — and since the pipeline rebuilds nightly, every device
    would be asked to re-authenticate every morning. So the salt is generated once and
    kept next to the passphrase.

    The IV below is still random per encryption, and that is the part that actually
    matters: reusing an IV under one key breaks GCM catastrophically, whereas a fixed
    salt only forfeits cross-user rainbow-table resistance — meaningless for a single
    high-entropy passphrase at 250k PBKDF2 iterations. Delete .paper-salt to rotate;
    every device will then need the passphrase once more."""
    if SALT_FILE.exists():
        raw = base64.b64decode(SALT_FILE.read_text().strip())
        if len(raw) == 16:
            return raw
    raw = os.urandom(16)
    SALT_FILE.write_text(base64.b64encode(raw).decode() + "\n")
    SALT_FILE.chmod(0o600)
    print(f"paper_encrypt: generated a new salt at {SALT_FILE.name} — "
          "every device will need the passphrase once more")
    return raw


def build(doc, pw):
    salt, iv = salt_bytes(), os.urandom(12)
    ct = AESGCM(derive(pw, salt)).encrypt(iv, json.dumps(doc).encode(), None)
    return {"v": 1, "kdf": "PBKDF2", "hash": "SHA-256", "iter": ITERATIONS,
            "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}


def main():
    ap = argparse.ArgumentParser(description="encrypt the paper book for the public site")
    ap.add_argument("--check", action="store_true", help="round-trip the result and report")
    a = ap.parse_args()

    pw = passphrase()
    if not pw:
        print("paper_encrypt: no passphrase ($PAPER_PASSPHRASE or .paper-passphrase) "
              "— skipping, public site keeps the empty book")
        return
    if not SCORED.exists():
        print(f"paper_encrypt: {SCORED} not found — run engine_paper.py first; skipping")
        return

    doc = json.loads(SCORED.read_text())
    n = len(doc.get("rows") or [])
    if not n:
        print("paper_encrypt: book is empty — nothing to publish")
        if OUT.exists():
            OUT.unlink()
            print(f"paper_encrypt: removed stale {OUT.name}")
        return

    OUT.parent.mkdir(parents=True, exist_ok=True)
    blob = build(doc, pw)
    OUT.write_text(json.dumps(blob))
    print(f"paper_encrypt: wrote {OUT} — {n} trades, {OUT.stat().st_size:,} bytes ciphertext")

    if a.check:
        m = json.loads(OUT.read_text())
        key = derive(pw, base64.b64decode(m["salt"]))
        back = json.loads(AESGCM(key).decrypt(base64.b64decode(m["iv"]),
                                              base64.b64decode(m["ct"]), None))
        assert len(back["rows"]) == n, "round-trip row count mismatch"
        # structural: the published envelope carries only crypto parameters
        assert set(m) <= {"v", "kdf", "hash", "iter", "salt", "iv", "ct"}, \
            f"unexpected key in the published blob: {sorted(set(m) - {'v','kdf','hash','iter','salt','iv','ct'})}"
        # content: no field name or quoted ticker survives in the RAW ciphertext bytes.
        # (Searching base64 text instead would be meaningless — a 2-letter ticker like
        # PH turns up in 58KB of base64 by chance, which is what the first version of
        # this check got wrong.)
        raw = base64.b64decode(m["ct"])
        probes = [b'"symbol"', b'"scoreboard"', b'"entry_date"']
        probes += [f'"{r["symbol"]}"'.encode() for r in back["rows"]]
        leaked = sorted({pr.decode() for pr in probes if pr in raw})
        assert not leaked, f"plaintext visible in ciphertext: {leaked}"
        # and a wrong passphrase must FAIL, not silently return junk
        try:
            AESGCM(derive(pw + "x", base64.b64decode(m["salt"]))).decrypt(
                base64.b64decode(m["iv"]), base64.b64decode(m["ct"]), None)
            raise AssertionError("a wrong passphrase decrypted the file")
        except Exception as e:
            if isinstance(e, AssertionError):
                raise
        print(f"paper_encrypt: --check OK — {len(back['rows'])} rows decrypt; "
              f"0 of {len(probes)} plaintext probes found in {len(raw):,} bytes of "
              "ciphertext; wrong passphrase rejected")


if __name__ == "__main__":
    main()
