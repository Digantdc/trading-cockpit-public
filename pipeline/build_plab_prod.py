#!/usr/bin/env python3
"""Product Lab ▸ PRODUCTION builder (2026-11-28).

Reads the research lanes' files state/plab/prod/P*.json (wave) and R*.json (refreshes) — one JSON array of company
objects each, schema state/briefs/plab-production-schema.md — validates them, keeps the newest as_of per symbol (a
later file wins a tie), adds the forward flag per period, and writes
    web/data/plab/prod/<SYM>.json   one file per company (read by web/plab_prod.js on the Product tab)
    web/data/plab/prod/index.json   coverage rows + the Buyers matrix (customers × suppliers)
Bad numbers / hosts / periods are dropped with a warning; a company with no output series or no sources is skipped
(its previous file stays). No network, no LLM, ~0.1 s.

    python3 pipeline/build_plab_prod.py            build
    python3 pipeline/build_plab_prod.py --check    validate only, print warnings
"""
import glob, json, os, re, sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "state", "plab", "prod")
OUT = os.path.join(ROOT, "web", "data", "plab", "prod")
PLAB_IDX = os.path.join(ROOT, "web", "data", "plab", "index.json")
BAD_HOST = re.compile(r"(finance\.yahoo\.com|seekingalpha\.com|fool\.com|marketbeat\.com|zacks\.com|investorplace\.com|"
                      r"benzinga\.com|tipranks\.com|stocktitan\.net|simplywall\.st|gurufocus\.com)", re.I)
RQ = re.compile(r"^(\d{4})Q([1-4])$")
RY = re.compile(r"^(\d{4})$")
BASIS = {"r", "g", "e", "d"}
ST = {"on_time", "early", "slipped", "pending", "cancelled"}
# customers named differently by different lanes → one row in the Buyers matrix
CANON = [
    (r"microsoft|\bmsft\b|azure", "Microsoft", "MSFT"), (r"amazon|\baws\b", "Amazon (AWS)", "AMZN"),
    (r"google|alphabet|\bgcp\b", "Google", "GOOGL"), (r"\bmeta\b|facebook", "Meta", "META"),
    (r"oracle|\boci\b", "Oracle", "ORCL"), (r"spacex|\bxai\b|x\.ai", "SpaceX (xAI)", "SPCX"),
    (r"openai|stargate", "OpenAI", ""), (r"anthropic", "Anthropic", ""), (r"coreweave", "CoreWeave", "CRWV"),
    (r"nebius", "Nebius", "NBIS"), (r"apple", "Apple", "AAPL"), (r"tesla", "Tesla", "TSLA"),
    (r"nvidia", "Nvidia", "NVDA"), (r"\bamd\b|advanced micro", "AMD", "AMD"), (r"bytedance", "ByteDance", ""),
    (r"\bdell\b", "Dell", "DELL"), (r"super ?micro|\bsmci\b", "Supermicro", "SMCI"), (r"hewlett|\bhpe\b", "HPE", "HPE"),
    (r"foxconn|hon hai", "Foxconn", "2317.TW"), (r"quanta", "Quanta", "2382.TW"), (r"wistron|wiwynn", "Wistron / Wiwynn", "3231.TW"),
    (r"cisco", "Cisco", "CSCO"), (r"arista", "Arista", "ANET"), (r"broadcom", "Broadcom", "AVGO"), (r"marvell", "Marvell", "MRVL"),
    (r"equinix", "Equinix", "EQIX"), (r"digital realty", "Digital Realty", "DLR"), (r"american electric|\baep\b", "AEP", "AEP"),
    (r"brookfield", "Brookfield", "BN"), (r"samsung", "Samsung", "005930.KS"), (r"\btsmc\b|taiwan semi", "TSMC", "TSM"),
    (r"\bcelestica\b", "Celestica", "CLS"), (r"jabil", "Jabil", "JBL"), (r"\bfabrinet\b", "Fabrinet", "FN"),
    (r"\bciena\b", "Ciena", "CIEN"), (r"\blumen\b", "Lumen", "LUMN"), (r"\bat&t\b|\bat ?t\b", "AT&T", "T"),
    (r"\bverizon\b", "Verizon", "VZ"), (r"\bsk hynix\b", "SK hynix", "000660.KS"), (r"\bmicron\b", "Micron", "MU"),
]
ANON = re.compile(r"^(direct |indirect )?customer\s*[a-z0-9]?\b|unnamed|undisclosed|^other|others?$|/other|rest of|all other|"
                  r"largest|\bgroup\b|hyperscal|\bCSPs?\b|combined|^(top|five|four|three|two|\d+)\b|"
                  r"\boems?\b|\bodms?\b|distribut|retail|channel|resell|government|enterprise|consumer", re.I)   # not one company (channels too)

WARN = []
def warn(s, msg): WARN.append(f"{s}: {msg}")
def num(x): return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf")


def period_end(p):
    m = RQ.match(p)
    if m: y, q = int(m[1]), int(m[2]); return date(y, q * 3, 30 if q in (2, 3) else 31)
    m = RY.match(p)
    if m: return date(int(m[1]), 12, 31)
    return None


def canon(name, sym):
    n = str(name or "")
    for rx, cn, cs in CANON:
        if re.search(rx, n, re.I) or (sym and cs and sym.upper() == cs): return cn, cs
    return n.strip(), (sym or "")


def clean_rows(s, rows, label, as_of, need_v=True):
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict): continue
        p = str(r.get("p", "")).strip()
        fy = re.match(r"^FY\s?'?(\d{2}|\d{4})$", p, re.I)          # "FY2026" / "FY26" → year 2026, label kept
        if fy: r.setdefault("fp", p); p = r["p"] = (fy[1] if len(fy[1]) == 4 else "20" + fy[1])
        if not (RQ.match(p) or RY.match(p)): warn(s, f"{label}: bad period {p!r} dropped"); continue
        v = r.get("v")
        if isinstance(v, dict):
            bad = [k for k, x in v.items() if not num(x)]
            for k in bad: v.pop(k)
            if bad: warn(s, f"{label} {p}: non-numeric {bad} dropped")
        elif need_v: warn(s, f"{label} {p}: no v"); continue
        b = r.get("b")
        if b is not None and b not in BASIS: warn(s, f"{label} {p}: basis {b!r} → e"); r["b"] = "e"
        pe = period_end(p)
        r["f"] = r.get("b") == "g" or (r.get("b") != "r" and bool(pe and as_of and pe > as_of))   # reported is never forward
        out.append(r)
    out.sort(key=lambda r: (period_end(r["p"]) or date(1900, 1, 1)))
    return out


def clean(o, fname):
    s = str(o.get("s", "")).strip()
    if not s: WARN.append(f"{fname}: object without s skipped"); return None
    try: as_of = date.fromisoformat(str(o.get("as_of"))[:10])
    except Exception: warn(s, "bad as_of"); as_of = date.today()
    # sources
    srcs, ids = [], set()
    for x in o.get("sources") or []:
        if not isinstance(x, dict) or not num(x.get("id")): continue
        u = str(x.get("u") or "")
        if u and BAD_HOST.search(u): warn(s, f"source {x.get('id')} banned host {u} dropped"); continue
        if u and not u.startswith("http"): warn(s, f"source {x.get('id')} bad url dropped"); continue
        if not u and x.get("kind") != "owner_chart": warn(s, f"source {x.get('id')} without url dropped"); continue
        srcs.append(x); ids.add(x["id"])
    o["sources"] = srcs
    if not srcs: warn(s, "no usable sources — skipped"); return None
    out = o.get("out") if isinstance(o.get("out"), dict) else {}
    out["q"] = clean_rows(s, out.get("q"), "out.q", as_of)
    out["y"] = clean_rows(s, out.get("y"), "out.y", as_of)
    if not out["q"] and not out["y"]: warn(s, "no output series — skipped"); return None
    o["out"] = out
    if isinstance(o.get("rev"), dict): o["rev"]["q"] = clean_rows(s, o["rev"].get("q"), "rev.q", as_of)
    for c in o.get("cap") or []:
        if isinstance(c, dict): c["pts"] = [p for p in c.get("pts") or [] if isinstance(p, dict) and (RQ.match(str(p.get("p"))) or RY.match(str(p.get("p")))) and num(p.get("v"))]
    o["cap"] = [c for c in o.get("cap") or [] if isinstance(c, dict) and c.get("pts")]
    for t in o.get("trans") or []:
        if not isinstance(t, dict): continue
        pts = []
        for p in t.get("pts") or []:
            if not isinstance(p, dict) or not num(p.get("sh")) or not (RQ.match(str(p.get("p"))) or RY.match(str(p.get("p")))): continue
            if 1 < p["sh"] <= 100: p["sh"] = p["sh"] / 100
            if 0 <= p["sh"] <= 1: pts.append(p)
        t["pts"] = pts
    o["trans"] = [t for t in o.get("trans") or [] if isinstance(t, dict) and t.get("pts")]
    rp = []
    for r in o.get("ramp") or []:
        if not isinstance(r, dict) or not r.get("prod"): continue
        if r.get("st") not in ST: warn(s, f"ramp {r.get('prod')}: status {r.get('st')!r} → pending"); r["st"] = "pending"
        rp.append(r)
    o["ramp"] = rp
    cu = o.get("cust") if isinstance(o.get("cust"), dict) else None
    if cu:
        rows = []
        for r in cu.get("rows") or []:
            if not isinstance(r, dict) or not r.get("name") or not num(r.get("sh")): continue
            if 1 < r["sh"] <= 100: r["sh"] = r["sh"] / 100
            if 0 <= r["sh"] <= 1: rows.append(r)
        cu["rows"] = rows
        cu["by"] = clean_rows(s, cu.get("by"), "cust.by", as_of)
        o["cust"] = cu if (rows or cu["by"]) else None
    # dangling source ids (warn only)
    refs = set()
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "src": refs.update(v if isinstance(v, list) else [v])
                else: walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk({k: v for k, v in o.items() if k != "sources"})
    miss = sorted(r for r in refs if num(r) and r not in ids)
    if miss: warn(s, f"src ids not in sources: {miss}")
    o["s"], o["as_of"] = s, as_of.isoformat()
    return o


def latest_share(o):
    """customer → {sh, b, p, as}: the named split for the Buyers matrix (rows first, else the last actual cust.by)."""
    cu = o.get("cust") or {}
    cells = {}
    by = [r for r in cu.get("by") or [] if not r.get("f")] or (cu.get("by") or [])
    if by:
        r = by[-1]; v = r.get("v") or {}
        t = sum(x for x in v.values() if num(x))
        share = re.search(r"share", str(cu.get("by_unit") or ""), re.I)
        for k, x in v.items():
            if ANON.search(k) or not t: continue
            cn, cs = canon(k, "")
            cells[cn] = {"sh": round(x if share else x / t, 4), "b": r.get("b") or "e", "p": r["p"], "sym": cs,
                         "as": f"{cu.get('by_unit') or 'output'} {r['p']}"}
    for r in cu.get("rows") or []:
        if ANON.search(str(r["name"])): continue
        cn, cs = canon(r["name"], r.get("sym"))
        cells[cn] = {"sh": round(r["sh"], 4), "b": r.get("b") or "e", "p": cu.get("period") or "", "sym": cs or r.get("sym") or "",
                     "as": f"{cu.get('metric') or 'share'}"}
    return cells


def main():
    check = "--check" in sys.argv
    files = sorted(glob.glob(os.path.join(SRC, "P*.json"))) + sorted(glob.glob(os.path.join(SRC, "R*.json")))
    best = {}
    for f in files:
        try: arr = json.load(open(f))
        except Exception as e: WARN.append(f"{os.path.basename(f)}: does not parse ({e})"); continue
        for o in arr if isinstance(arr, list) else []:
            if not isinstance(o, dict): continue
            c = clean(o, os.path.basename(f))
            if c and (c["s"] not in best or c["as_of"] >= best[c["s"]]["as_of"]): c["_file"] = os.path.basename(f); best[c["s"]] = c
    # visual-story scenes (state/plab/visual/V*.json, schema state/briefs/plab-visual-schema.md) ride inside each company file
    KINDS = {"pkg", "stack", "evo", "rack", "hall", "drive", "chain"}
    for f in sorted(glob.glob(os.path.join(ROOT, "state", "plab", "visual", "V*.json"))):
        try: arr = json.load(open(f))
        except Exception as e: WARN.append(f"{os.path.basename(f)}: does not parse ({e})"); continue
        for v in arr if isinstance(arr, list) else []:
            s = v.get("s") if isinstance(v, dict) else None
            if s not in best: continue
            for k in ("hero", "how"):
                if isinstance(v.get(k), dict) and v[k].get("kind") not in KINDS: warn(s, f"vis.{k}: kind {v[k].get('kind')!r} dropped"); v[k] = None
            if isinstance(v.get("hero"), dict) and v.get("spec") and not v["hero"].get("spec"): v["hero"]["spec"] = v["spec"]   # either place
            best[s]["vis"] = {k: v.get(k) for k in ("story", "hero", "how", "grid", "leap") if v.get(k)}
    try: names = {k: v.get("name") for k, v in json.load(open(PLAB_IDX))["rows"].items()}
    except Exception: names = {}
    for s in best:
        if s not in names: warn(s, "not in the Product Lab index (no product profile) — page still written")
    print(f"plab-prod: {len(files)} files · {len(best)} companies · {len(WARN)} warnings")
    for w in WARN: print("  WARN", w)
    if check: return 0
    os.makedirs(OUT, exist_ok=True)
    rows, buyers, cols = {}, {}, []
    for s, o in sorted(best.items()):
        f = o.pop("_file")
        out = o["out"]; q = [r for r in out["q"] if not r["f"]]
        def tot(r): return sum(x for x in (r.get("v") or {}).values() if num(x)) or (r.get("t") if num(r.get("t")) else None)
        last = q[-1] if q else None
        rows[s] = {"name": names.get(s) or s, "metric": out.get("metric"), "unit": out.get("unit"), "conf": o.get("conf"),
                   "as_of": o["as_of"], "file": f, "last": {"p": last["p"], "t": tot(last)} if last else None,
                   "has": [k for k in ("out", "rev", "cap", "ramp", "trans", "cust", "gens", "arch") if o.get(k)]}
        cells = latest_share(o)
        if cells:
            cu = o.get("cust") or {}
            cols.append({"s": s, "name": names.get(s) or s, "metric": cu.get("metric") or cu.get("by_unit") or "", "period": cu.get("period") or ""})
            for cn, v in cells.items():
                b = buyers.setdefault(cn, {"name": cn, "sym": v.pop("sym", ""), "c": {}})
                v.pop("sym", None); b["c"][s] = v
        with open(os.path.join(OUT, f"{s}.json"), "w") as fh: json.dump(o, fh, separators=(",", ":"), ensure_ascii=False)
    # every scened company gets web/data/plab/vis/<S>.json (also those without production research) + vis/index.json
    VOUT = os.path.join(ROOT, "web", "data", "plab", "vis"); os.makedirs(VOUT, exist_ok=True); vsyms = []
    for f in sorted(glob.glob(os.path.join(ROOT, "state", "plab", "visual", "V*.json"))):
        try: arr = json.load(open(f))
        except Exception: continue
        for v in arr if isinstance(arr, list) else []:
            if not isinstance(v, dict) or not v.get("s"): continue
            if isinstance(v.get("hero"), dict) and v.get("spec") and not v["hero"].get("spec"): v["hero"]["spec"] = v["spec"]
            for k in ("hero", "how"):
                if isinstance(v.get(k), dict) and v[k].get("kind") not in KINDS: v[k] = None
            vo = {k: v.get(k) for k in ("story", "hero", "how", "grid", "leap") if v.get(k)}
            if not (vo.get("hero") or vo.get("how")): continue
            with open(os.path.join(VOUT, f"{v['s']}.json"), "w") as fh: json.dump(vo, fh, separators=(",", ":"), ensure_ascii=False)
            vsyms.append(v["s"])
    with open(os.path.join(VOUT, "index.json"), "w") as fh: json.dump({"built": date.today().isoformat(), "syms": sorted(set(vsyms))}, fh)
    print(f"plab-prod: wrote {len(set(vsyms))} scene files → web/data/plab/vis/")
    brows = sorted(buyers.values(), key=lambda b: (-len(b["c"]), -sum(v["sh"] for v in b["c"].values())))
    idx = {"as_of": max([r["as_of"] for r in rows.values()] or [""]), "built": date.today().isoformat(), "n": len(rows), "rows": rows,
           "buyers": {"cols": cols, "rows": brows,
                      "n": "Customer names are merged across suppliers (Amazon = AWS, SpaceX = xAI); unnamed '>10% customers' are left out."}}
    with open(os.path.join(OUT, "index.json"), "w") as fh: json.dump(idx, fh, separators=(",", ":"), ensure_ascii=False)
    print(f"plab-prod: wrote {len(rows)} company files + index ({len(brows)} buyers × {len(cols)} suppliers) → web/data/plab/prod/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
