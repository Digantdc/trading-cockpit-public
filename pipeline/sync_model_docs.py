#!/usr/bin/env python3
"""sync_model_docs.py — copy each model's DEVELOPMENT.md / VALIDATION.md into web/data/mrm_docs/<ID>/ (2026-10-13).

The Model Hub cards link to data/mrm_docs/<ID>/DEVELOPMENT.md. Models whose folder carries a suffix
(models/M-019-rv-forecaster, models/M-020-crash-odds) were never copied, so their links 404'd. The ID is the
leading M-0xx / T-0xx token of the folder name. Idempotent: copies only when the source is newer or the target
is missing. Never deletes. Usage: python3 pipeline/sync_model_docs.py [--check]
"""
import os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "models")
DST = os.path.join(ROOT, "web", "data", "mrm_docs")
DOCS = ("DEVELOPMENT.md", "VALIDATION.md")
ID_RE = re.compile(r"^([MT]-\d{3})(?:$|[-_])")


def main(check=False):
    copied, seen = 0, 0
    for name in sorted(os.listdir(SRC)):
        m = ID_RE.match(name)
        if not m:
            continue
        mid = m.group(1)
        for doc in DOCS:
            s = os.path.join(SRC, name, doc)
            if not os.path.isfile(s):
                continue
            seen += 1
            d = os.path.join(DST, mid, doc)
            if os.path.isfile(d) and os.path.getmtime(d) >= os.path.getmtime(s):
                continue
            if check:
                print(f"would copy {name}/{doc} -> mrm_docs/{mid}/")
            else:
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copy2(s, d + ".tmp"); os.replace(d + ".tmp", d)
            copied += 1
    print(f"sync_model_docs: {seen} docs seen, {copied} {'to copy' if check else 'copied'}")


if __name__ == "__main__":
    main(check="--check" in sys.argv[1:])
