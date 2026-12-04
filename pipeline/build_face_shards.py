#!/usr/bin/env python3
"""Slim per-face feeds of fundamentals.json and valuation.json (lane B2, 2026-10-16).

Opening a Markets face pulled the whole fundamentals.json (20 MB) or valuation.json (12 MB), and
eight scanner tabs pulled valuation.json on first open (TABS[tab].withCapital in web/app.js). This
writes three DERIVED files beside the full ones; the full files are never touched, and every other
reader (the pipeline engines, QA, build_home, build_macro_grid, the warehouse) keeps reading them.

  fundamentals_face.json  every row of fundamentals.json, only the keys the browser reads
  valuation_face.json     every row of valuation.json, only the keys the browser reads
  valuation_scan.json     every row of valuation.json, only VAL_SCAN_KEYS (◆ Capital read + market)

WHICH KEYS (face shards). mergeFundamentals / mergeValuation Object.assign the WHOLE payload row onto
the Markets row, and that merged row is then read by the faces, the sector and country aggregates,
the ▦ Metrics faces on other tabs (wlCopyMarkets) and the Company view (web/company*.js). So a face
shard keeps every row key that any web/*.js or web/*.html file names as a token, plus
  - bs_basis / cf_basis / is_basis, which fyMark() reads as r[k + '_basis'] — a constructed key no
    token scan can see (that construction is REVIEWED_AFFIXES['_basis']);
  - every payload key that an UNREVIEWED computed-key construction could reach: a `+ '_x'` suffix or
    `'x_' +` prefix literal (or the template-literal forms) keeps every key with that suffix/prefix,
    so a future r[c.key + '_g'] fails safe (kept, wider file) instead of printing blanks.
The rule runs at build time against the live web/ sources: a column added tomorrow that reads a key
dropped today brings it back on the next build with no edit here.

SHAPE. Same envelope as the source (every top-level key, same order) — only `rows` is slimmed, so
loadFundamentals / loadValuation (`x && x.rows`) and every rows[symbol] lookup work unchanged; same
symbol set and order; each row's kept keys in source order with identical values. One extra envelope
key, `shard`, records what the file was cut from (source bytes + sha1 + as_of) and what was dropped.
valuation_scan.json carries only as_of / fetched_at / region / n / rows / shard.

Atomic (tmp + fsync + os.replace) and byte-idempotent (an unchanged shard is not rewritten).
--check rebuilds in memory, proves field-for-field equality of the ON-DISK shards against the full
files, checks they still hold every key the browser reads and are current, and prints raw and
gzip -6 sizes. Exit 0 = all good, 1 = a shard is missing / unequal / stale, 2 = bad input.

Usage:  python3 pipeline/build_face_shards.py [--check] [--data-dir D] [--out-dir O] [--web-dir W]
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / 'web' / 'data'
WEB_DIR = ROOT / 'web'

# Keys read through a constructed name, kept whatever the token scan says.
ALWAYS_KEEP = ('bs_basis', 'cf_basis', 'is_basis')          # fyMark(): r[k + '_basis'], k in bs|cf|is

# Computed-key affixes already reviewed, so they do NOT trigger the fail-safe keep below.
REVIEWED_AFFIXES = {
    '_basis': "fyMark(r, kind): kind.split('+') over the literals 'bs' | 'cf' | 'is' only -> ALWAYS_KEEP",
}

# valuation_scan.json, for the withCapital fold onto the eight scanner tabs' rows (loadTab). In the
# current web/app.js NOTHING reads a Capital field off a scanner row: the ▦ Metrics ◆ Capital face
# copies m_-keys from the MARKETS row since 2026-09-17 (wlCopyMarkets) and loads its own payload
# (needCap). So the fold needs at most the ◆ Capital read — the ten Capital columns the owner's
# sleeve presets name (web/col_presets.js SWING + VALUE), in rotValCols() column order — plus every
# key that COLLIDES with a field the host rows already carry, because Object.assign overwrites it:
# today only `market` (picks.json writes 'IN', valuation.json 'India', 55 rows), guarded by
# tests/test_build_face_shards.py against the live tab files.
VAL_SCAN_KEYS = ('vdict', 'roic_spread', 'implied_x', 'ev_ebitda_now', 'req_cagr', 'hurdle',
                 'implied_g', 'fdep', 'wacc', 'accruals', 'market')
SCAN_ENVELOPE = ('as_of', 'fetched_at', 'region', 'n')

# (output, source, kind)
SHARDS = (
    ('fundamentals_face.json', 'fundamentals.json', 'face'),
    ('valuation_face.json', 'valuation.json', 'face'),
    ('valuation_scan.json', 'valuation.json', 'scan'),
)

_TOKEN = re.compile(r'[A-Za-z0-9_$]+')
_SUFFIX = (re.compile(r"""\+\s*(['"`])(_[A-Za-z0-9_]+)\1"""),         # x + '_p'
           re.compile(r"""\$\{[^}`]+\}(_[A-Za-z0-9_]+)"""))             # `${x}_p`
_PREFIX = (re.compile(r"""(['"`])([A-Za-z0-9_]*[A-Za-z0-9]_)\1\s*\+"""),  # 'm_' + x
           re.compile(r"""(?<![A-Za-z0-9_$])([A-Za-z][A-Za-z0-9_]*_)\$\{"""))  # `m_${x}`


class InputError(Exception):
    pass


def web_sources(web_dir: Path) -> dict:
    """name -> text of every top-level web/*.js and web/*.html (the scripts index.html loads)."""
    files = sorted(Path(web_dir).glob('*.js')) + sorted(Path(web_dir).glob('*.html'))
    if not files:
        raise InputError(f'no *.js / *.html under {web_dir} — refusing to guess which keys the browser reads')
    return {p.name: p.read_text(encoding='utf-8', errors='replace') for p in files}


class Usage:
    """What the browser code can reach: identifier tokens + unreviewed computed-key affixes."""

    def __init__(self, sources: dict):
        self.files = sorted(sources)
        self.tokens, suffixes, prefixes = set(), set(), set()
        for text in sources.values():
            self.tokens.update(_TOKEN.findall(text))
            for rx in _SUFFIX:
                suffixes.update(m.group(m.lastindex) for m in rx.finditer(text))
            for rx in _PREFIX:
                prefixes.update(m.group(m.lastindex) for m in rx.finditer(text))
        self.suffixes = sorted(suffixes - set(REVIEWED_AFFIXES))
        self.prefixes = sorted(prefixes - set(REVIEWED_AFFIXES))

    def why(self, key: str):
        """Reason the key must be kept, or None when no browser code can reach it."""
        if key in self.tokens:
            return 'named'
        if key in ALWAYS_KEEP:
            return 'constructed'
        for s in self.suffixes:
            if key.endswith(s) and key != s:
                return 'suffix ' + s
        for p in self.prefixes:
            if key.startswith(p) and key != p:
                return 'prefix ' + p
        return None


def row_keys(rows: dict) -> list:
    """Union of row keys, first-seen order."""
    seen = {}
    for r in rows.values():
        for k in r:
            seen.setdefault(k, None)
    return list(seen)


def load_source(path: Path):
    """(raw bytes, envelope) of a full file; InputError unless it is {..., rows: {symbol: {..}}}."""
    if not path.is_file():
        raise InputError(f'{path} is missing')
    raw = path.read_bytes()
    try:
        env = json.loads(raw)
    except ValueError as e:
        raise InputError(f'{path.name} is not valid JSON: {e}') from None
    if not isinstance(env, dict) or not isinstance(env.get('rows'), dict) or not env['rows']:
        raise InputError(f'{path.name}: expected an envelope with a non-empty rows{{symbol: row}} dict')
    if not all(isinstance(r, dict) for r in env['rows'].values()):
        raise InputError(f'{path.name}: every rows[symbol] must be an object')
    return raw, env


def plan(kind: str, env: dict, usage: Usage):
    """(keep, dropped, reasons): kept keys in first-seen source order."""
    keys = row_keys(env['rows'])
    if kind == 'scan':
        reasons = {k: ('scan' if k in VAL_SCAN_KEYS else None) for k in keys}
    else:
        reasons = {k: usage.why(k) for k in keys}
    keep = [k for k in keys if reasons[k]]
    return keep, [k for k in keys if not reasons[k]], reasons


def project(kind: str, env: dict, keep: list, dropped: list, src_name: str, raw: bytes) -> dict:
    ks = frozenset(keep)
    rows = {sym: {k: v for k, v in r.items() if k in ks} for sym, r in env['rows'].items()}
    if kind == 'scan':
        out = {k: env[k] for k in SCAN_ENVELOPE if k in env}
        out['rows'] = rows
    else:
        out = {k: (rows if k == 'rows' else v) for k, v in env.items() if k != 'shard'}
    desc = {
        'of': src_name, 'as_of': env.get('as_of'), 'src_bytes': len(raw),
        'src_sha1': hashlib.sha1(raw).hexdigest(), 'keys': len(keep),
        'rule': ('VAL_SCAN_KEYS — the ◆ Capital read + host-colliding keys' if kind == 'scan' else
                 'row keys any web/*.js|html names, + bs/cf/is_basis (fyMark), + unreviewed computed-key affixes'),
        'built_by': 'pipeline/build_face_shards.py',
    }
    if kind == 'scan':
        desc['kept'] = list(keep)
    else:
        desc['dropped'] = list(dropped)
    out['shard'] = desc
    return out


def dump(obj: dict, ascii_only: bool) -> bytes:
    """Compact, like the source files (common.write_json); ASCII-escaped when the source is."""
    return json.dumps(obj, separators=(',', ':'), ensure_ascii=ascii_only).encode('utf-8')


def write_atomic(path: Path, data: bytes) -> bool:
    """tmp + fsync + os.replace; False (and no write) when the file already holds exactly these bytes."""
    try:
        if path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.tmp{os.getpid()}')
    try:
        with open(tmp, 'wb') as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return True


def same(a, b) -> bool:
    """Deep, type-strict equality (True is not 1, 1 is not 1.0); NaN equals NaN; dict key ORDER counts."""
    if type(a) is not type(b):
        return False
    if isinstance(a, float):
        return a == b or (math.isnan(a) and math.isnan(b))
    if isinstance(a, dict):
        return list(a) == list(b) and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def verify(kind: str, src: dict, shard: dict):
    """Independent proof that `shard` is an exact column projection of `src`.

    K = the union of keys the shard's rows hold. Proves: same symbols in the same order; every shard
    row == the source row restricted to K (same keys, same order, type-strict equal values); the
    envelope equals the source's. Returns (problems, K, fields_compared)."""
    problems = []
    if not isinstance(shard, dict) or not isinstance(shard.get('rows'), dict):
        return ['shard has no rows{} object'], [], 0
    want_env = [k for k in SCAN_ENVELOPE if k in src] if kind == 'scan' else [k for k in src if k not in ('rows', 'shard')]
    got_env = [k for k in shard if k not in ('rows', 'shard')]
    if got_env != want_env:
        problems.append(f'envelope keys differ: shard {got_env} vs source {want_env}')
    for k in want_env:
        if k in shard and not same(src[k], shard[k]):
            problems.append(f'envelope {k!r} differs from the source')
    if kind == 'face' and [k for k in shard if k != 'shard'] != [k for k in src if k != 'shard']:
        problems.append('envelope key order differs from the source')
    sr, hr = src['rows'], shard['rows']
    K = row_keys(hr)
    ks = frozenset(K)
    if list(sr) != list(hr):
        problems.append(f'symbol set/order differs (source {len(sr)}, shard {len(hr)})')
    bad, fields = [], 0
    for sym, row in sr.items():
        got = hr.get(sym)
        want = [(k, v) for k, v in row.items() if k in ks]
        fields += len(want)
        if not isinstance(got, dict) or [k for k, _ in want] != list(got) \
                or not all(same(v, got[k]) for k, v in want):
            bad.append(sym)
    if bad:
        problems.append(f'{len(bad)} rows differ from the source, e.g. {bad[:5]}')
    return problems, K, fields


def _mb(n: int) -> str:
    return f'{n / 1e6:.2f}'


def _gz(data: bytes) -> int:
    return len(gzip.compress(data, compresslevel=6, mtime=0))


def build(data_dir: Path = DATA_DIR, out_dir: Path = None, web_dir: Path = WEB_DIR, write: bool = True,
          log=print) -> dict:
    """Derive every shard; write them unless write=False. Returns {out_name: info}."""
    data_dir, web_dir = Path(data_dir), Path(web_dir)
    out_dir = Path(out_dir) if out_dir else data_dir
    usage = Usage(web_sources(web_dir))
    sources, results = {}, {}
    for out_name, src_name, kind in SHARDS:
        if src_name not in sources:
            sources[src_name] = load_source(data_dir / src_name)
        raw, env = sources[src_name]
        keep, dropped, reasons = plan(kind, env, usage)
        if kind == 'scan':
            missing = [k for k in VAL_SCAN_KEYS if k not in keep]
            if missing:
                log(f'build_face_shards: WARN {src_name} rows carry none of {missing} — scan shard is short')
        shard = project(kind, env, keep, dropped, src_name, raw)
        data = dump(shard, raw.isascii())
        wrote = write_atomic(out_dir / out_name, data) if write else None
        results[out_name] = dict(kind=kind, src=src_name, src_raw=raw, src_env=env, shard=shard,
                                 data=data, keep=keep, dropped=dropped, reasons=reasons,
                                 n_keys=len(row_keys(env['rows'])), wrote=wrote)
    return results


def check(data_dir: Path = DATA_DIR, out_dir: Path = None, web_dir: Path = WEB_DIR, log=print) -> int:
    """Prove the on-disk shards; print sizes. 0 = all good, 1 = missing / unequal / stale."""
    out_dir = Path(out_dir) if out_dir else Path(data_dir)
    res = build(data_dir, out_dir, web_dir, write=False, log=log)
    ok = True
    log(f'{"shard":24s} {"keys":>7s} {"rows":>6s}  {"raw MB src -> shard":<22s} {"gzip-6 MB src -> shard":<22s} proof')
    for name, r in res.items():
        path = out_dir / name
        src_raw, env = r['src_raw'], r['src_env']
        sraw, sgz = len(src_raw), _gz(src_raw)
        if not path.is_file():
            ok = False
            log(f'{name:24s} MISSING — run pipeline/build_face_shards.py')
            continue
        disk = path.read_bytes()
        try:
            shard = json.loads(disk)
        except ValueError as e:
            ok = False
            log(f'{name:24s} INVALID JSON: {e}')
            continue
        problems, K, fields = verify(r['kind'], env, shard)
        lacking = [k for k in r['keep'] if k not in set(K)]
        extra = [k for k in K if k not in set(r['keep'])]
        if lacking:
            problems.append(f'lacks keys the browser reads now: {lacking}')
        if extra:
            problems.append(f'carries keys no longer kept: {extra}')
        stale = disk != r['data']
        if stale and not problems:
            problems.append('stale: the full file (or web/ code) changed since this shard was built')
        ok = ok and not problems
        draw, dgz = len(disk), _gz(disk)
        sizes = (f'{_mb(sraw)} -> {_mb(draw)} ({(draw - sraw) / sraw:+.0%})',
                 f'{_mb(sgz)} -> {_mb(dgz)} ({(dgz - sgz) / sgz:+.0%})')
        verdict = f'OK — {fields:,} fields equal, {len(env["rows"]):,} rows, same order' if not problems \
            else 'FAIL — ' + '; '.join(problems)
        log(f'{name:24s} {len(K):>3d}/{r["n_keys"]:<3d} {len(shard.get("rows", {})):>6d}  {sizes[0]:<22s} {sizes[1]:<22s} {verdict}')
    for name in sorted({r['src'] for r in res.values()}):
        r = next(x for x in res.values() if x['src'] == name)
        if r['kind'] == 'face':
            log(f'  {name}: dropped {len(r["dropped"])} keys no web/*.js|html code can reach: {", ".join(r["dropped"])}')
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--check', action='store_true', help='prove the on-disk shards and print sizes; write nothing')
    ap.add_argument('--data-dir', default=str(DATA_DIR), help='where the full files are (default web/data)')
    ap.add_argument('--out-dir', default=None, help='where the shards go (default = --data-dir)')
    ap.add_argument('--web-dir', default=str(WEB_DIR), help='browser sources to scan for keys (default web)')
    a = ap.parse_args(argv)
    t0 = time.time()
    try:
        if a.check:
            rc = check(a.data_dir, a.out_dir, a.web_dir)
            print(f'build_face_shards --check: {"PASS" if rc == 0 else "FAIL"} in {time.time() - t0:.1f}s')
            return rc
        res = build(a.data_dir, a.out_dir, a.web_dir, write=True)
    except InputError as e:
        print(f'build_face_shards: ERROR {e}', file=sys.stderr)
        return 2
    for name, r in res.items():
        print(f'build_face_shards: {name:24s} {len(r["keep"]):>3d}/{r["n_keys"]:<3d} keys '
              f'{len(r["shard"]["rows"]):,} rows  {_mb(len(r["data"]))} MB (full {_mb(len(r["src_raw"]))} MB)  '
              f'{"written" if r["wrote"] else "unchanged"}')
    print(f'build_face_shards: done in {time.time() - t0:.1f}s')
    return 0


if __name__ == '__main__':
    sys.exit(main())
