"""Company business profiles for the Competitor Analysis page (2026-09-26).

What a company does, its products, customers, moat, competitors, R&D direction, drivers and
risks — the qualitative read the cockpit's numbers cannot give, most needed for listings
outside the US. Profiles are written per company from public knowledge and checked against
official sources (company site / IR page / exchange filing) where the writer was unsure; each
carries its sources and a confidence flag. They hold NO financial figures: the page shows those
live from TradingView (headcount from the scanner, R&D intensity and margins from fundamentals).

  plan   --list FILE [--size 60]  batches of symbols still without a profile, with TradingView
                                  context (name, market, sector, industry, business model, cap)
                                  → state/profiles/batches/bNN.json
  staff                           TradingView headcount for the whole universe (scanner,
                                  number_of_employees) → state/profiles/employees.json
  merge                           state/profiles/out/*.jsonl → validated, competitor tickers
                                  resolved to cockpit symbols → web/data/company_profiles.json
  status                          coverage by market
  plan-more [--size 200]          batches for the Business card's second paragraph (`more`: how the
                                  company earns its money, 2–3 sentences) → state/profiles/more_batches/
  todo-more                       batches with paragraphs still missing
  apply-verify                    corrections from state/profiles/verify/out_*.jsonl (flagged profiles
                                  checked against sources) → out/zz_verified.jsonl + more/zz_verified.jsonl

`more` (2026-10-12): the page header already carries `one`, so the card opens one level deeper.
Agents write {"s","more"} lines to state/profiles/more/*.jsonl; `merge` validates them (length,
no figures, not a restatement of `one`) and adds them to the profile row. A company without one
simply opens its card on the chips.
"""
import argparse, glob, json, os, re, ssl, sys, time, urllib.request
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web", "data")
ST = os.path.join(ROOT, "state", "profiles")
OUT_JSON = os.path.join(WEB, "company_profiles.json")
TODAY = time.strftime("%Y-%m-%d")

TV_SUFFIX = [(".KS", "KRX:{}"), (".KQ", "KRX:{}"), (".TWO", "TPEX:{}"), (".TW", "TWSE:{}"), (".T", "TSE:{}"),
             (".HK", "HKEX:{hk}"), (".NS", "NSE:{}"), (".BO", "BSE:{}"), (".AS", "EURONEXT:{}"), (".ST", "OMXSTO:{u}"),
             (".L", "LSE:{}"), (".TO", "TSX:{}"), (".V", "TSXV:{}"), (".SI", "SGX:{}"), (".DE", "XETR:{}"),
             (".PA", "EURONEXT:{}"), (".SW", "SIX:{}"), (".MI", "MIL:{}"), (".MC", "BME:{}"), (".CO", "OMXCOP:{u}"),
             (".HE", "OMXHEX:{u}"), (".OL", "OSL:{}"), (".WA", "GPW:{}"), (".AX", "ASX:{}"), (".SS", "SSE:{}"), (".SZ", "SZSE:{}")]


def tv_ticker(sym):
    for suf, fmt in TV_SUFFIX:
        if sym.endswith(suf):
            b = sym[: -len(suf)]
            return fmt.format(b, hk=str(int(b)) if b.isdigit() else b, u=b.replace("-", "_"))
    return sym.replace("-", ".")          # US: the exchange prefix is not needed by the scanner's global market


def load(path):
    with open(path) as f:
        return json.load(f)


def universe():
    rows = {r["symbol"]: r for r in load(os.path.join(WEB, "rotation.json"))["rows"]}
    vm = load(os.path.join(WEB, "valuation_models.json")).get("rows", {})
    return rows, vm


def parse_line(line):
    """One profile line, forgiving the usual slip (a trailing comma before ] or }); None if not a profile."""
    line = line.strip()
    if not line.startswith("{"):
        return None
    for t in (line, re.sub(r",\s*([\]}])", r"\1", line)):
        try:
            return json.loads(t)
        except Exception:                           # noqa: BLE001
            pass
    return None


def done_symbols():
    out = set()
    for f in glob.glob(os.path.join(ST, "out", "*.jsonl")):
        for line in open(f):
            p = parse_line(line)
            if p and p.get("s"):
                out.add(p["s"])
    return out


def cmd_plan(a):
    rows, vm = universe()
    want = [s for s in open(a.list).read().split() if s in rows]
    have = done_symbols()
    todo = [s for s in want if s not in have]
    # one agent per market + industry run: Asia first (the reason this exists), then the rest
    order = ["Korea", "Taiwan", "Japan", "China", "Hong Kong", "United States", "India"]
    todo.sort(key=lambda s: (order.index(rows[s]["region"]) if rows[s]["region"] in order else len(order),
                             rows[s]["region"], (vm.get(s) or {}).get("industry") or "", -(rows[s].get("mcap") or 0)))
    os.makedirs(os.path.join(ST, "batches"), exist_ok=True)
    n = 0
    for i in range(0, len(todo), a.size):
        n += 1
        batch = []
        for s in todo[i: i + a.size]:
            r, v = rows[s], vm.get(s) or {}
            batch.append({"s": s, "tv": tv_ticker(s), "name": r.get("name"), "market": r.get("region"),
                          "sector": r.get("sector"), "industry": v.get("industry"), "model": v.get("route"),
                          "mcap_usd_b": round((r.get("mcap") or 0) / 1e9, 1)})
        with open(os.path.join(ST, "batches", f"b{a.start + n - 1:02d}.json"), "w") as f:
            json.dump(batch, f, ensure_ascii=False, indent=0)
    print(f"plan: {len(want)} listed, {len(have & set(want))} already profiled, {len(todo)} to do → {n} batches of ≤{a.size}")


MORE_DIR = os.path.join(ST, "more")
MORE_BATCHES = os.path.join(ST, "more_batches")
MORE_FIG = re.compile(r"[$€£¥₩₹]\s?\d|\d+(\.\d+)?\s?(%|percent|bn|billion|million|mn|trillion)\b", re.I)
MORE_WORDS = (12, 75)


def _words(t):
    return re.findall(r"[a-z0-9]+", (t or "").lower())


def check_more(text, one):
    """'' when the paragraph can go on the card, else why not."""
    w = _words(text)
    if not MORE_WORDS[0] <= len(w) <= MORE_WORDS[1]:
        return "length"
    if MORE_FIG.search(text):
        return "figure"
    a, b = set(w), set(_words(one))
    if b and len(a & b) / len(a | b) >= 0.6:
        return "repeats"
    return ""


def more_rows(prof):
    """symbol → second paragraph from state/profiles/more/*.jsonl (a later file wins), plus reject counts."""
    out, rej = {}, Counter()
    for f in sorted(glob.glob(os.path.join(MORE_DIR, "*.jsonl"))):
        for line in open(f):
            p = parse_line(line)
            if not p or not p.get("s"):
                continue
            s, t = p["s"], clean_str(p.get("more"), 520)
            if s not in prof:
                rej["unknown"] += 1; continue
            if not t:                               # left blank, or cleared by a later correction
                out.pop(s, None); rej["blank"] += 1; continue
            why = check_more(t, prof[s].get("one"))
            if why:
                rej[why] += 1; continue
            out[s] = t
    return out, rej


def more_written():
    out = set()
    for f in glob.glob(os.path.join(MORE_DIR, "*.jsonl")):
        for line in open(f):
            p = parse_line(line)
            if p and p.get("s"):
                out.add(p["s"])
    return out


def cmd_plan_more(a):
    """Profiled, not thin, no paragraph yet: the wave-1 names (watchlists, their competitors) first, then by size."""
    rows, vm = universe()
    prof = load(OUT_JSON)["rows"]
    have = more_written()
    w1 = os.path.join(ST, "wave1_symbols.txt")
    first = set(open(w1).read().split()) if os.path.exists(w1) else set()
    todo = [s for s, p in prof.items() if p.get("conf") != "l" and s not in have and s in rows]
    todo.sort(key=lambda s: (s not in first, -(rows[s].get("mcap") or 0)))
    os.makedirs(MORE_BATCHES, exist_ok=True); os.makedirs(MORE_DIR, exist_ok=True)
    used = [int(m.group(1)) for f in os.listdir(MORE_BATCHES) for m in [re.match(r"m(\d+)\.jsonl$", f)] if m]
    start, n = a.start or max(used, default=0) + 1, 0
    for i in range(0, len(todo), a.size):
        with open(os.path.join(MORE_BATCHES, f"m{start + n:02d}.jsonl"), "w") as f:
            for s in todo[i: i + a.size]:
                r, p = rows[s], prof[s]
                f.write(json.dumps({"s": s, "name": r.get("name"), "market": r.get("region"), "one": p["one"],
                                    "prod": [x[0] + ("*" if x[1] else "") for x in p.get("prod") or []],
                                    "cust": p.get("cust") or [], "moat": (p.get("moat") or {}).get("why") or "",
                                    "up": p.get("up") or []},     # lean on purpose: the context is most of an agent's cost
                                   ensure_ascii=False, separators=(",", ":")) + "\n")
        n += 1
    print(f"plan-more: {len(todo)} to write → {n} batches of ≤{a.size} (m{start:02d}–m{start + n - 1:02d}); {len(have)} already written")


def cmd_todo_more(a):
    have = more_written()
    for f in sorted(glob.glob(os.path.join(MORE_BATCHES, "m*.jsonl"))):
        b = [x["s"] for x in map(parse_line, open(f)) if x]
        left = [s for s in b if s not in have]
        if left:
            print(f"{os.path.basename(f)[:-6]} {len(left)}/{len(b)} left")


# ── more competitors (2026-10-28) ─────────────────────────────────────────────────────────────────
# The Competitor Analysis page's default peer set is now the named-rival graph (build_company_packs.
# rival_lists), so a profile naming one or two listed rivals leaves the page short. 2,517 profiled
# companies above $2B had fewer than 3 resolved, listed rivals (META, XOM, HD among them: they named
# private firms or names the resolver could not match). Agents add up to 6 NEW listed rivals per company
# to state/profiles/comp/*.jsonl ({"s", "comp": [[name, ticker], ...]}); `merge` appends them after the
# profile's own list, resolved like every other competitor, up to COMP_CAP_X in all.
COMP_DIR = os.path.join(ST, "comp")
COMP_BATCHES = os.path.join(ST, "comp_batches")
COMP_CAP_X = 9          # profile's own (≤6) + added, after duplicates and self-references drop
COMP_MIN_MCAP = 2e9
COMP_WANT = 3           # a company with fewer resolved, listed rivals than this is a target


def comp_rows():
    """symbol → added competitors [[name, ticker], ...] (a later file wins; an empty list clears)."""
    out = {}
    for f in sorted(glob.glob(os.path.join(COMP_DIR, "*.jsonl"))):
        for line in open(f):
            p = parse_line(line)
            if not p or not p.get("s"):
                continue
            out[p["s"]] = [x for x in (p.get("comp") or []) if isinstance(x, list) and x and x[0]][:6]
    return out


def _desc_map():
    """symbol → TradingView's full description (data/identity_lines.json, written by fetch_fundamentals):
    the scanner's `name` is a code on many Asian lines (SK Biopharmaceuticals is "SKBP", Baidu's HK line
    "BIDU-SW"), so a name check against `name` alone refuses right tickers."""
    p = os.path.join(ROOT, "data", "identity_lines.json")
    if not os.path.exists(p):
        return {}
    d = load(p)
    cols = d.get("cols") or []
    if "desc" not in cols:
        return {}
    i = cols.index("desc")
    return {s: v[i] for s, v in (d.get("rows") or {}).items() if isinstance(v, list) and len(v) > i and v[i]}


def _same_company(nm, tk, rows, desc):
    """Does the listing `tk` plausibly carry the company called `nm`? A shared word with its name or full
    description, one run-together spelling inside the other (JinkoSolar / Jinko Solar), or initials
    (BBVA / Banco Bilbao Vizcaya Argentaria, SMIC)."""
    a = name_tokens(nm)
    if not a:
        return False
    cmp_a = "".join(t for t in a if t not in LEGAL) or "".join(a)
    for other in (rows[tk].get("name") or "", desc.get(tk) or ""):
        b = name_tokens(other)
        if not b:
            continue
        if set(a) & set(b):
            return True
        cmp_b = "".join(t for t in b if t not in LEGAL) or "".join(b)   # "Bide Pharmatech Co Ltd" → bidepharmatech
        if len(cmp_a) >= 4 and len(cmp_b) >= 4 and (cmp_a in cmp_b or cmp_b in cmp_a):
            return True
        # initials, legal forms left out ("S.A.", "Inc."): BBVA, SMIC; or one side's initials are a word of
        # the other (All Nippon Airways / ANA Holdings)
        ia = "".join(t[0] for t in a if t not in LEGAL)
        ib = "".join(t[0] for t in b if t not in LEGAL)
        if cmp_a == ib or cmp_b == ia or (len(ia) >= 3 and ia in b) or (len(ib) >= 3 and ib in a):
            return True
    return False


def _resolved(p, rows, dups):
    return {c[1] for c in (p.get("comp") or []) if c[1] and c[1] in rows and c[1] not in dups}


def cmd_plan_comp(a):
    """Profiled, at least $2B, a kept line, fewer than COMP_WANT resolved listed rivals, no added list yet: largest first."""
    rows, vm = universe()
    prof = load(OUT_JSON)["rows"]
    dups = set((load(os.path.join(WEB, "dup_lines.json")).get("symbols") or {}).keys())
    have = set(comp_rows())
    todo = [s for s, p in prof.items() if s in rows and s not in dups and s not in have
            and (rows[s].get("mcap") or 0) >= COMP_MIN_MCAP and len(_resolved(p, rows, dups) - {s}) < COMP_WANT]
    todo.sort(key=lambda s: -(rows[s].get("mcap") or 0))
    os.makedirs(COMP_BATCHES, exist_ok=True); os.makedirs(COMP_DIR, exist_ok=True)
    used = [int(m.group(1)) for f in os.listdir(COMP_BATCHES) for m in [re.match(r"c(\d+)\.jsonl$", f)] if m]
    start, n = a.start or max(used, default=0) + 1, 0
    for i in range(0, len(todo), a.size):
        with open(os.path.join(COMP_BATCHES, f"c{start + n:02d}.jsonl"), "w") as f:
            for s in todo[i: i + a.size]:
                r, p, v = rows[s], prof[s], vm.get(s) or {}
                f.write(json.dumps({"s": s, "name": r.get("name"), "market": r.get("region"), "sector": r.get("sector"),
                                    "industry": v.get("industry"), "one": p.get("one"), "chain": p.get("chain") or [],
                                    "prod": [x[0] for x in p.get("prod") or []],
                                    "have": [c[0] for c in p.get("comp") or []]},   # already named: add only new ones
                                   ensure_ascii=False, separators=(",", ":")) + "\n")
        n += 1
    print(f"plan-comp: {len(todo)} to research → {n} batches of ≤{a.size} (c{start:02d}–c{start + n - 1:02d}); {len(have)} already done")


def cmd_todo_comp(a):
    have = set(comp_rows())
    for f in sorted(glob.glob(os.path.join(COMP_BATCHES, "c*.jsonl"))):
        b = [x["s"] for x in map(parse_line, open(f)) if x]
        left = [s for s in b if s not in have]
        if left:
            print(f"{os.path.basename(f)[:-6]} {len(left)}/{len(b)} left")


def cmd_apply_verify(a):
    """state/profiles/verify/out_*.jsonl (agents checked flagged profiles against sources) → corrected
    profile lines in out/zz_verified.jsonl and paragraphs in more/zz_verified.jsonl; both sort last, so
    they win the merge. A symbol in verify/whole.txt had its profile written for the wrong company: fields
    the fix does not give are cleared, never kept from that other company; elsewhere they are kept."""
    cur = {}                                        # the written lines, never the merged file: re-running stays idempotent
    for f in sorted(glob.glob(os.path.join(ST, "out", "*.jsonl"))):
        if os.path.basename(f) != "zz_verified.jsonl":
            for line in open(f):
                p = parse_line(line)
                if p and p.get("s"):
                    cur[p["s"]] = p
    keys = ["one", "us", "chain", "prod", "cust", "moat", "comp", "rd", "up", "dn", "hq", "fy", "src", "conf"]
    blank = {"one": "", "us": "", "chain": [], "prod": [], "cust": [], "moat": {"w": "none", "src": [], "why": ""},
             "comp": [], "rd": [], "up": [], "dn": [], "hq": "", "fy": None, "src": [], "conf": "m"}
    wl = os.path.join(ST, "verify", "whole.txt")      # profiles written for the WRONG company (the verifiers' list)
    whole_list = set(open(wl).read().split()) if os.path.exists(wl) else set()
    res, more, n = {}, {}, Counter()                 # later verify rounds build on earlier ones (round 6 corrects round 3)
    files = sorted(glob.glob(os.path.join(ST, "verify", "out_*.jsonl")),
                   key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(f))])
    for f in files:
        for line in open(f):
            v = parse_line(line)
            if not v or v.get("s") not in cur:
                continue
            n[v.get("verdict")] += 1
            fx = v.get("fix") or {}
            if v.get("verdict") not in ("fixed", "confirmed") or not fx:   # a confirmed profile may still gain a paragraph
                continue
            s = v["s"]
            old = res.get(s) or cur[s]
            whole = v.get("whole") is True or (v.get("whole") is None and s in whole_list and s not in res)
            base = blank if whole else old
            o = {"s": s, **{k: fx.get(k, base.get(k, blank[k])) for k in keys}}
            o["src"] = list(dict.fromkeys((v.get("src") or []) + ([] if whole else old.get("src") or [])))
            res[s] = o; n["whole" if whole else "partial"] += 1
            if "more" in fx:
                more[s] = {"s": s, "more": fx["more"] or ""}
            elif whole:
                more[s] = {"s": s, "more": ""}      # the old paragraph described another company
    lines, more = list(res.values()), list(more.values())
    for path, rows in ((os.path.join(ST, "out", "zz_verified.jsonl"), lines), (os.path.join(MORE_DIR, "zz_verified.jsonl"), more)):
        with open(path, "w") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"apply-verify: {dict(n)} → {len(lines)} profile lines, {len(more)} paragraph lines; run merge next")


def cmd_staff(a):
    import certifi
    ctx = ssl.create_default_context(cafile=certifi.where())
    rows, _ = universe()
    syms = list(rows)
    tv = {tv_ticker(s): s for s in syms}
    out = {}
    keys = list(tv)
    for i in range(0, len(keys), 800):
        body = json.dumps({"symbols": {"tickers": keys[i: i + 800]}, "columns": ["number_of_employees"]}).encode()
        req = urllib.request.Request("https://scanner.tradingview.com/global/scan", data=body,
                                     headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
                    data = json.load(r).get("data", [])
                break
            except Exception as e:                  # noqa: BLE001
                if attempt == 2:
                    raise
                print("  retry", e); time.sleep(10)
        for d in data:
            v = (d.get("d") or [None])[0]
            if isinstance(v, (int, float)) and v > 0 and d["s"] in tv:
                out[tv[d["s"]]] = int(v)
        time.sleep(1.5)
    with open(os.path.join(ST, "employees.json"), "w") as f:
        json.dump({"as_of": TODAY, "source": "TradingView scanner number_of_employees", "n": len(out), "emp": out}, f)
    print(f"staff: {len(out)} of {len(syms)} with headcount")


# ── merge ──────────────────────────────────────────────────────────────────────────────
LIST_CAPS = {"chain": 4, "prod": 6, "cust": 5, "comp": 6, "rd": 3, "up": 3, "dn": 3, "src": 4}
MOAT = {"wide", "narrow", "none"}
NUMBERISH = re.compile(r"\$\s?\d|\d+(\.\d+)?\s?(%|bn|billion|million|mn)\b", re.I)


# Competitor-name resolution (2026-10-07). Profiles name competitors the way people
# write them ("Volvo Group", "Ryanair", "A.P. Moller-Maersk"); the universe names them
# the way TradingView does ("Volvo AB Class A", "Ryanair Holdings PLC Sponsored ADR",
# "A.P. Moller - Maersk A/S Class A"). Both sides reduce to their significant tokens:
# legal forms, share-class and depositary words go, as do parentheticals ("(private)"
# is wrong as often as right) and trailing share-class letters.
LEGAL = {"inc", "incorporated", "corp", "corporation", "co", "company", "ltd", "limited", "plc", "ag", "sa",
         "se", "nv", "sanv", "asa", "ab", "abp", "oyj", "oy", "spa", "as", "kk", "kgaa", "sab", "de", "cv",
         "bhd", "berhad", "tbk", "pt", "lp", "na", "sponsored", "unsponsored", "adr", "ads", "gdr", "dr",
         "depositary", "receipt", "receipts", "shs", "ord", "reg", "regd", "npv", "hldgs", "hldg", "holding",
         "holdings", "group", "the", "and", "of", "class", "series", "coltd", "coinc", "cokg"}   # "Co.Ltd" glues
GENERIC = {"group", "holding", "holdings", "hldgs", "hldg"}      # "Mars" is not Mars Group Holdings
ADR_WORDS = {"adr", "ads", "gdr", "sponsored", "unsponsored", "depositary"}
# a universe name = the competitor name + one of these tails is the same company
# ("Micron" → Micron Technology, "Cisco" → Cisco Systems, "Melco Resorts" → Melco Resorts & Entertainment)
STEM_TAIL = {"enterprise", "enterprises", "international", "industries", "industrial", "technology", "technologies",
             "entertainment", "chemicals", "mobility", "systems", "solutions", "motor", "electronics",
             "pharmaceutical", "pharmaceuticals", "worldwide", "research"}
REGION_HINT = {"taiwan": "Taiwan", "india": "India", "china": "China", "japan": "Japan", "korea": "Korea",
               "hong kong": "Hong Kong", "hk": "Hong Kong", "singapore": "Singapore", "us": "United States",
               "usa": "United States", "uk": "UK", "canada": "Canada", "australia": "Australia", "germany": "Germany",
               "france": "France", "italy": "Italy", "spain": "Spain", "sweden": "Sweden", "norway": "Norway",
               "finland": "Finland", "denmark": "Denmark", "poland": "Poland", "netherlands": "Netherlands",
               "switzerland": "Switzerland"}
RES_STATS = Counter()
# a parenthesis that says the company is not listed: "(private)", "(Huawei, private)", "(private/defunct)";
# not "(private banking)", "(various private)" or "(private/listed)"
PRIVATE_STATUS = re.compile(r"(?:mostly |all )?(?:private|privately held|privately owned|unlisted)(?: company| cooperative)?", re.I)
_IND = None


def says_private(nm):
    for g in re.findall(r"\((.*?)\)", str(nm)):
        items = [x.strip() for x in re.split(r"[,/]", g) if x.strip()]
        if not any(x.lower() == "listed" for x in items) and any(PRIVATE_STATUS.fullmatch(x) for x in items):
            return True
    return False


def same_industry_or_unknown(a, b):
    """The valuation models' industry (TradingView's) of two listings agrees, or one is unknown."""
    global _IND
    if _IND is None:
        _IND = {s: r.get("industry") for s, r in load(os.path.join(WEB, "valuation_models.json")).get("rows", {}).items()
                if r.get("industry")}
    ia, ib = _IND.get(a), _IND.get(b)
    return not (ia and ib) or ia == ib


# a security descriptor ends the company name: "… Sponsored ADR Class B", "… Shs Chess Depository
# Interests Repr 1 Sh", "… Stapled Secs Cons of 1 Sh …", "… NA Depositary Shs Repr 1/40th …"
DESCRIPTOR = {"sponsored", "unsponsored", "adr", "ads", "gdr", "depositary", "depository", "shs", "sh", "chess",
              "stapled", "units", "repr", "cons", "cdi", "cdis"}
NOT_A_COMPANY = re.compile(r"\b(pfd|pref|preferred|perp|non cum|cum|warrants?|rights?)\b", re.I)


def name_tokens(n):
    n = str(n).lower()
    n = re.sub(r"(?<=\S)&(?=\S)", "and", n)                    # AT&S / AT&T / S&P stay one token
    n = n.replace("&", " and ").replace("/", "").replace(".", "")
    t = re.sub(r"[^a-z0-9 ]", " ", n).split()
    cut = next((i for i, x in enumerate(t) if x in DESCRIPTOR), None)
    if cut:
        t = t[:cut]
    while t and (len(t[-1]) == 1 or t[-1] in ("class", "series")):   # "Class A", "A/S", "Class H" tails
        t.pop()
    return t


def norm_name(n):
    return " ".join(t for t in name_tokens(re.sub(r"\(.*?\)", " ", str(n))) if t not in LEGAL)


def name_index(rows):
    """by_name: normalised universe name → its lines; by_stem: the same minus a STEM_TAIL last token."""
    by_name, by_stem = {}, {}
    for s, r in rows.items():
        if NOT_A_COMPANY.search(r.get("name") or ""):   # preferred / depositary lines are not competitors
            continue
        k = norm_name(r.get("name") or "")
        if not k:
            continue
        by_name.setdefault(k, []).append(s)
        t = k.split()
        if len(t) >= 2 and t[-1] in STEM_TAIL:
            by_stem.setdefault(" ".join(t[:-1]), []).append(s)
    return by_name, by_stem


_DUPS = None


def dup_lines():
    """The listings the site hides as second lines of one company (dup_lines.json), loaded once."""
    global _DUPS
    if _DUPS is None:
        try:
            _DUPS = set((load(os.path.join(WEB, "dup_lines.json")).get("symbols") or {}).keys())
        except (OSError, ValueError):
            _DUPS = set()
    return _DUPS


def pick_line(cands, rows, subj, hint):
    """Among the lines sharing a name: a hinted market only; else the subject's own market, then the line
    the site keeps (not in dup_lines.json), then a home listing over a depositary receipt, then the
    largest, then the most traded (B over A shares)."""
    if hint:
        cands = [c for c in cands if rows[c].get("region") == hint]
    if not cands:
        return None
    home = (rows.get(subj) or {}).get("region")
    dups = dup_lines()

    def key(c):
        r = rows[c]
        # the raw name, not name_tokens(): that cuts at the first DESCRIPTOR word ("Sponsored"), so no line
        # ever read as a receipt and ties went to the more-traded ADR (RIO over RIO.L, 2026-10-28)
        adr = any(t in ADR_WORDS for t in re.sub(r"[^a-z0-9 ]", " ", str(r.get("name") or "").lower()).split())
        # kept line before size (2026-10-30): since fetch_fundamentals' fresh cap (10-28) each share class
        # carries its own slightly different cap, so BRK-A out-rounded BRK-B and 13 profiles linked the
        # hidden A line; ALC over ALC.SW and PDN.TO over PDN.AX the same way
        return (r.get("region") == home, c not in dups, not adr,
                round((r.get("mcap") or 0) / 1e8), r.get("avg_val20") or 0)
    return max(cands, key=key)


def resolve_name(nm, rows, by_name, by_stem, subj=None):
    """Competitor name → universe symbol, or None. Guards: a market named in parentheses (or KGaA) must
    match the line's market; a match that only works because two generic words were stripped from the
    universe side is not one; a "(private)" name only resolves to a line worth ≥ $1B; a one-word stem
    ("Micron") only to a line worth ≥ $3B."""
    k = norm_name(nm)
    if not k:
        return None
    hint = None
    for g in re.findall(r"\((.*?)\)", str(nm)):
        g = re.sub(r"[^a-z ]", " ", g.lower())
        hint = next((v for kw, v in REGION_HINT.items() if re.search(rf"\b{kw}\b", g)), hint)
    toks = name_tokens(re.sub(r"\(.*?\)", " ", str(nm)))
    if "kgaa" in toks:
        hint = "Germany"
    private = bool(re.search(r"\([^)]*\b(?:private|privately|unlisted)\b[^)]*\)", str(nm), re.I))
    floor = 1e9 if private else 0
    # a company the research calls private matches a same-named listing only inside the subject's own industry:
    # "SMS group (private)" (Danieli's rival, steel plants) is not SMS Co. (Japanese staffing), 2026-10-28
    other_trade = (lambda c: says_private(nm) and subj and not same_industry_or_unknown(subj, c))
    sym = pick_line(by_name.get(k, []), rows, subj, hint)
    if sym:
        have = set(toks)
        extra = sum(1 for t in name_tokens(rows[sym].get("name") or "") if t in GENERIC and t not in have)
        if extra >= 2 or (rows[sym].get("mcap") or 0) < floor or other_trade(sym):
            RES_STATS["rejected"] += 1
            return None
        RES_STATS["exact"] += 1
        return sym
    if k in by_name:                                   # exists, but only in a market the hint rules out
        RES_STATS["rejected"] += 1
        return None
    sym = pick_line(by_stem.get(k, []), rows, subj, hint)
    if sym and (rows[sym].get("mcap") or 0) >= max(floor, 3e9 if len(k.split()) == 1 else 0) and not other_trade(sym):
        RES_STATS["stem"] += 1
        return sym
    return None

# Now-listed and brand names (state/listed_names.json, shared with build_product_lab.py): TradingView calls
# SpaceX "Space Exploration Technologies Corp", so the resolver above never finds it, and research written
# before an IPO labels the company "(private)".
_LISTED = None
NOT_LISTED_WORD = re.compile(r"(?:private|privately held|unlisted)", re.I)


def listed_sym(nm, rows):
    """A competitor name that names one company on state/listed_names.json → its symbol, else None."""
    global _LISTED
    if _LISTED is None:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from build_product_lab import load_listed, MULTI_CO
        _LISTED = (load_listed(), MULTI_CO)
    listed, multi = _LISTED
    if not nm or multi.search(re.sub(r"\(.*?\)", " ", nm)):     # "QuEra / Atom Computing / Pasqal" is not Pasqal
        return None
    return next((r["sym"] for pat, r in listed if pat.search(nm) and r["sym"] in rows), None)


def drop_private(nm):
    """'SpaceX (private)' → 'SpaceX'; 'Starlink (SpaceX, private)' → 'Starlink (SpaceX)'."""
    def fix(m):
        keep = [x.strip() for x in m.group(1).split(",") if x.strip() and not NOT_LISTED_WORD.fullmatch(x.strip())]
        return f" ({', '.join(keep)})" if keep else ""
    return re.sub(r"\s*\(([^)]*)\)", fix, nm).strip()


def clean_str(v, cap=160):
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    return v[:cap]


def renamed_map(rows):
    """old symbol → its successor for tickers bar_repair.py found renamed on TradingView
    (data/run_state/symbol_status.json), where the successor is a live row. A retired ticker
    (ICICIPRULI.NS → ICICILIFE.NS, 2026-10-30) keeps its competitor links instead of going blank
    because the company's name changed with it."""
    p = os.path.join(ROOT, "data", "run_state", "symbol_status.json")
    try:
        st = load(p)
    except (OSError, ValueError):
        return {}
    out = {s: v["successor"] for s, v in st.items()
           if isinstance(v, dict) and v.get("status") == "renamed"
           and v.get("successor") in rows and s not in rows}
    # 2026-11-11: universe.csv never drops a row, so most stopped lines are still `in rows` and a rival chip
    # resolved to them (QRVO, WBD 12 links each). line_status maps every line that stopped trading to the
    # line that carries the company now — moved (same company, new code: EQR → VMRK, 9508.T → 642A.T) or
    # merged (the buyer: WBD → SKYD) — and the chip keeps the old code as its third element.
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import line_status
        for s, v in line_status.build().items():
            if v["st"] in ("moved", "merged") and v.get("to") in rows:
                out.setdefault(s, v["to"])
    except Exception as e:                          # noqa: BLE001 — renamed_map's own entries still apply
        print(f"  line_status unavailable ({e!r}): stopped lines keep their own codes")
    return out


def cmd_merge(a):
    rows, _ = universe()
    by_name, by_stem = name_index(rows)
    alias = {}
    for s in rows:                                  # bare codes: "000660" → 000660.KS, "2330" → 2330.TW
        b = s.rsplit(".", 1)[0]
        if "." in s:
            alias.setdefault(b, s)
    ren = renamed_map(rows)
    prof, flagged, bad = {}, [], 0
    for f in sorted(glob.glob(os.path.join(ST, "out", "*.jsonl"))):
        for ln, line in enumerate(open(f), 1):
            line = line.strip()
            if not line.startswith("{"):            # blank lines, stray tool markup such as </content>
                continue
            try:
                p = json.loads(line)
            except Exception:                       # noqa: BLE001
                try:                                # the usual slip: a trailing comma before ] or }
                    p = json.loads(re.sub(r",\s*([\]}])", r"\1", line))
                except Exception:                   # noqa: BLE001
                    bad += 1; print(f"  bad json {os.path.basename(f)}:{ln}"); continue
            s = p.get("s")
            if s not in rows:
                bad += 1; print(f"  unknown symbol {s!r} in {os.path.basename(f)}"); continue
            o = {"one": clean_str(p.get("one"), 200), "us": clean_str(p.get("us"), 90)}
            o["chain"] = [clean_str(x, 40) for x in (p.get("chain") or [])][: LIST_CAPS["chain"]]
            o["prod"] = [[clean_str(x[0], 60), 1 if (len(x) > 1 and x[1]) else 0] for x in (p.get("prod") or [])
                         if isinstance(x, list) and x][: LIST_CAPS["prod"]]
            o["cust"] = [clean_str(x, 50) for x in (p.get("cust") or [])][: LIST_CAPS["cust"]]
            m = p.get("moat") or {}
            o["moat"] = {"w": m.get("w") if m.get("w") in MOAT else "none",
                         "src": [clean_str(x, 40) for x in (m.get("src") or [])][:3], "why": clean_str(m.get("why"), 200)}
            comp = []
            for x in (p.get("comp") or [])[: LIST_CAPS["comp"]]:
                if not isinstance(x, list) or not x:
                    continue
                nm, tk = clean_str(x[0], 60), clean_str(x[1] if len(x) > 1 else "", 20)
                sym = (tk if (tk in rows or tk in ren) else alias.get(tk) if tk in alias
                       else resolve_name(nm, rows, by_name, by_stem, s)) or listed_sym(nm, rows)
                was = sym if sym in ren else None           # stopped trading: the line that carries it now
                if was:
                    sym = ren[was]
                if sym == s or (was and any(c[1] == sym for c in comp)):
                    continue
                if sym and sym == listed_sym(nm, rows):
                    nm = drop_private(nm)
                comp.append([nm, sym or ""] + ([was] if was else []))
            o["comp"] = comp
            for k in ("rd", "up", "dn"):
                o[k] = [clean_str(x, 110) for x in (p.get(k) or [])][: LIST_CAPS[k]]
            o["hq"] = clean_str(p.get("hq"), 60)
            fy = p.get("fy")
            o["fy"] = fy if isinstance(fy, int) and 1600 < fy <= int(TODAY[:4]) else None
            o["src"] = [u for u in (p.get("src") or []) if isinstance(u, str) and u.startswith("http")
                        and not re.search(r"yahoo\.|yfinance", u, re.I)][: LIST_CAPS["src"]]   # house rule: no Yahoo on the site
            o["conf"] = p.get("conf") if p.get("conf") in ("h", "m", "l") else "m"
            text = " ".join([o["one"], o["moat"]["why"], *o["rd"], *o["up"], *o["dn"]])
            if NUMBERISH.search(text):
                flagged.append(s)
            if not o["one"]:
                bad += 1; continue
            prof[s] = o
    more, more_rej = more_rows(prof)                # the card's second paragraph, where one is written
    for s, t in more.items():
        prof[s]["more"] = t
    # added competitors (state/profiles/comp, 2026-10-28), after the profile's own list. A ticker is taken
    # only when its listing's name shares a word with the name given — agents mistype Asian codes — else
    # the name is resolved like any other competitor.
    comp_add, comp_res, comp_tk_bad = 0, 0, 0
    desc = _desc_map()
    for s, extra in comp_rows().items():
        if s not in prof:
            continue
        o = prof[s]
        seen_sym = {c[1] for c in o["comp"] if c[1]}
        seen_nm = {norm_name(c[0]) for c in o["comp"]}
        for x in extra:
            if len(o["comp"]) >= COMP_CAP_X:
                break
            nm, tk = clean_str(x[0], 60), clean_str(x[1] if len(x) > 1 else "", 20)
            tk = tk if tk in rows else alias.get(tk, "") or (tk if tk in ren else "")
            if tk and tk in rows and not _same_company(nm, tk, rows, desc):
                tk, comp_tk_bad = "", comp_tk_bad + 1
            sym = tk or resolve_name(nm, rows, by_name, by_stem, s) or listed_sym(nm, rows)
            was = sym if sym in ren else None               # stopped trading: the line that carries it now
            if was:
                sym = ren[was]
            if sym and sym == listed_sym(nm, rows):
                nm = drop_private(nm)
            if not nm or sym == s or (sym and sym in seen_sym) or norm_name(nm) in seen_nm:
                continue
            o["comp"].append([nm, sym or ""] + ([was] if was else []))
            seen_nm.add(norm_name(nm))
            if sym:
                seen_sym.add(sym)
            comp_add += 1
            comp_res += bool(sym)
    emp = {}
    ep = os.path.join(ST, "employees.json")
    if os.path.exists(ep):
        emp = load(ep).get("emp", {})
    payload = {"as_of": TODAY, "n": len(prof),
               "note": "Written from public information and official company sources; no financial figures (those are live on the page).",
               "rows": prof, "emp": emp}
    tmp = OUT_JSON + ".tmp"
    with open(tmp, "w") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, OUT_JSON)
    res = sum(1 for p in prof.values() for c in p["comp"] if c[1])
    tot = sum(len(p["comp"]) for p in prof.values())
    print(f"  name resolution: exact {RES_STATS['exact']}, stem {RES_STATS['stem']}, guard-rejected {RES_STATS['rejected']}")
    print(f"merge: {len(prof)} profiles, {bad} rejected, competitors resolved {res}/{tot}, "
          f"{len(flagged)} mention figures ({', '.join(flagged[:12])}), size {os.path.getsize(OUT_JSON) / 1024:.0f} KB")
    print(f"  second paragraph: {len(more)} written, rejected {dict(more_rej) or 0}")
    print(f"  added competitors: {comp_add} added, {comp_res} resolved, {comp_tk_bad} tickers refused (name mismatch)")


def cmd_todo(a):
    have = done_symbols()
    for f in sorted(glob.glob(os.path.join(ST, "batches", "b*.json"))):
        b = [x["s"] for x in load(f)]
        left = [s for s in b if s not in have]
        if left:
            print(f"{os.path.basename(f)[:-5]} {len(left)}/{len(b)} left")


def cmd_status(a):
    rows, _ = universe()
    have = done_symbols()
    c = Counter(rows[s]["region"] for s in have if s in rows)
    print(f"profiled {len(have)}:", ", ".join(f"{k} {v}" for k, v in c.most_common()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("plan"); p.add_argument("--list", required=True); p.add_argument("--size", type=int, default=60)
    p.add_argument("--start", type=int, default=1)
    sp.add_parser("staff"); sp.add_parser("merge"); sp.add_parser("status"); sp.add_parser("todo")
    p = sp.add_parser("plan-more"); p.add_argument("--size", type=int, default=200)
    p.add_argument("--start", type=int, default=0)
    sp.add_parser("todo-more"); sp.add_parser("apply-verify")
    p = sp.add_parser("plan-comp"); p.add_argument("--size", type=int, default=200)
    p.add_argument("--start", type=int, default=0)
    sp.add_parser("todo-comp")
    a = ap.parse_args()
    {"plan": cmd_plan, "staff": cmd_staff, "merge": cmd_merge, "status": cmd_status, "todo": cmd_todo,
     "plan-more": cmd_plan_more, "todo-more": cmd_todo_more, "apply-verify": cmd_apply_verify,
     "plan-comp": cmd_plan_comp, "todo-comp": cmd_todo_comp}[a.cmd](a)
