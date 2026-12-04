"""M-027 results tables (markdown) from artifacts/results.json. Every table names its population and window."""
import json

import m027_common as C


def f(x, nd=3, pct=False):
    if x is None:
        return "—"
    try:
        x = float(x)
    except (TypeError, ValueError):
        return str(x)
    if x != x:
        return "—"
    return f"{100 * x:+.1f}%" if pct else f"{x:+.{nd}f}"


def ic_row(name, s, q=None, bh=None):
    if not s:
        return f"| {name} | — | — | — | — | — | — | — | — | — |"
    ic = s["ic"]
    return (f"| {name} | {f(ic['mean'], 4)} | {f(ic['icir'], 2)} | {f(ic['t'], 2)} | {f(ic['p'], 4)[1:]} | "
            f"{f(q, 3)[1:] if q is not None else '—'} | {'yes' if bh else 'no'} | "
            f"{f(s['spread']['mean'], pct=True)} (t {f(s['spread']['t'], 2)}) | "
            f"{100 * s['prec']:.1f}% vs {100 * s['prec_base']:.1f}% | "
            f"{f(s['top_exs'], pct=True)} |")


def write_tables(R, path=None):
    path = path or (C.ART / "results_tables.md")
    fam = {(r["h"], r["variant"], r["group"]): r for r in R["families"]["ic"]}
    pf = {(r["h"], r["a"], r["b"]): r for r in R["families"]["paired"]}
    L = [f"# M-027 results tables (run {R['run_at']}, spec md5 {R['spec_md5'][:8]}, unchanged={R['spec_unchanged']})",
         "", f"Decision (SPEC §8): **{R['decision']['rating']}** · champion {R['decision']['champion']} · "
         f"signal={R['decision']['signal']} · beats={R['decision']['beats']} · placebo passes="
         f"{R['decision']['placebo_passes'] or 'none'}", ""]
    for h in ("12m", "6m"):
        H = R["horizons"][h]
        for w, title in (("test", "TEST 2021-01..2024-12 (decides)"), ("train", "TRAIN-window read 2012-2019 "
                                                                                   "(descriptive)"),
                         ("fwd", "FORWARD read 2025-01..2025-08 (descriptive)")):
            L += [f"## {h} · pooled within-sector · {title}",
                  f"Population: universe rows with V_EQ, MOM, EP and the {h} label; {H['n_rows']:,} rows, "
                  f"{H['n_dates']} dates (all windows). B_M001 on its overlap rows ({H['n_rows_m001']:,}).", "",
                  "| variant | mean IC | ICIR | NW t | p | BH q | BH pass | top-bottom decile (t) | prec@50 vs base | "
                  "top decile vs SPY |", "|---|---|---|---|---|---|---|---|---|---|"]
            for v in C.VARIANTS:
                s = (H["variants"].get(v) or {}).get(w)
                r = fam.get((h, v, "POOLED"), {}) if w == "test" else {}
                L.append(ic_row(v, s, r.get("q"), r.get("bh")))
            L.append("")
        L += [f"## {h} · paired pooled IC difference (candidate minus baseline), TEST", "",
              "| pair | mean diff | NW t | p | BH q | BH pass | years > 0 (of 4) | 2025 fwd diff |",
              "|---|---|---|---|---|---|---|---|"]
        for a in C.CANDIDATES:
            for b in C.BASELINES:
                P = H["paired"].get(f"{a}-{b}") or {}
                r = pf.get((h, a, b), {})
                t = P.get("test") or {}
                L.append(f"| {a} − {b} | {f(t.get('mean'), 4)} | {f(t.get('t'), 2)} | {f(t.get('p'), 4)[1:]} | "
                         f"{f(r.get('q'), 3)[1:] if r.get('q') is not None else '—'} | "
                         f"{'yes' if r.get('bh') else 'no'} | {P.get('years_positive', '—')} | "
                         f"{f((P.get('fwd') or {}).get('mean'), 4)} |")
        for k in ("V_FIT-V_EQ", "V_GBM-V_EQ"):
            t = (H["paired"].get(k) or {}).get("test") or {}
            L.append(f"| {k.replace('-', ' − ')} (challenger rule) | {f(t.get('mean'), 4)} | {f(t.get('t'), 2)} | "
                     f"{f(t.get('p'), 4)[1:]} | — | — | — | {f(((H['paired'].get(k) or {}).get('fwd') or {}).get('mean'), 4)} |")
        L += ["", f"## {h} · per-sector test IC (BH over the 216-test family; * = pass, ! = significant wrong sign)",
              "", "| sector | " + " | ".join(C.VARIANTS) + " |", "|---|" + "---|" * len(C.VARIANTS)]
        for s in C.SECTORS:
            cells = []
            for v in C.VARIANTS:
                r = fam.get((h, v, s), {})
                m = r.get("mean")
                mark = ("*" if (r.get("bh") and (m or 0) > 0) else ("!" if r.get("bh") else ""))
                cells.append(f"{f(m, 3)} (t {f(r.get('t'), 1)}){mark}" if m is not None else "—")
            L.append(f"| {s} | " + " | ".join(cells) + " |")
        L += ["", f"## {h} · V_EQ and B_MOM by route (ranks within route cells; test / train)", "",
              "| route | V_EQ test IC (t) | B_MOM test IC (t) | V_EQ train IC (t) | B_MOM train IC (t) |",
              "|---|---|---|---|---|"]
        for rt in ("bank", "yield", "dcf"):
            a = H["by_route_V_EQ"].get(f"{rt}|V_EQ", {})
            b = H["by_route_V_EQ"].get(f"{rt}|B_MOM", {})

            def ct(x):
                return f"{f((x or {}).get('mean'), 4)} ({f((x or {}).get('t'), 2)})"
            L.append(f"| {rt} | {ct(a.get('test'))} | {ct(b.get('test'))} | {ct(a.get('train'))} | {ct(b.get('train'))} |")
        L += ["", f"## {h} · survivorship sensitivity (TEST, pooled IC / decile spread)", "",
              "| variant | IC with delisted | IC survivors only | spread with | spread survivors only |",
              "|---|---|---|---|---|"]
        for v, s in H["survivorship"].items():
            L.append(f"| {v} | {f(s['ic_with_delisted'], 4)} | {f(s['ic_survivors_only'], 4)} | "
                     f"{f(s['spread_with_delisted'], pct=True)} | {f(s['spread_survivors_only'], pct=True)} |")
        L.append(f"\nDelisted rows in the test window: {next(iter(H['survivorship'].values()))['delisted_rows_test']:,}. "
                 f"Top-decile monthly turnover (TEST): " + ", ".join(f"{k} {100 * v:.0f}%" for k, v in
                                                                   H["turnover_top_decile_monthly"].items() if v))
        L += ["", f"## {h} · G2 univariate sub-feature IC within route cells (sign-oriented; + = as hypothesised)", "",
              "| feature | route | train IC (t) | test IC (t) |", "|---|---|---|---|"]
        uni = {}
        for r in H["univariate"]:
            uni.setdefault((r["feature"], r["route"]), {})[r["window"]] = r
        for (k, rt), d in uni.items():
            tr, te = d.get("train") or {}, d.get("test") or {}
            L.append(f"| {k} | {rt} | {f(tr.get('mean_ic'), 4)} ({f(tr.get('t'), 2)}) | "
                     f"{f(te.get('mean_ic'), 4)} ({f(te.get('t'), 2)}) |")
        L.append("")
        L.append(f"V_FIT weights per fold ({h}): " + json.dumps(H["fit_weights"]))
        L.append("")
    path.write_text("\n".join(L) + "\n")
    return path


def append_calibration(cal, path=None):
    """SPEC amendment A1 section: kappa table, calibrated families, calibrated decision (post-outcome)."""
    path = path or (C.ART / "results_tables.md")
    L = ["", "# POST-HOC (SPEC amendment A1): placebo-calibrated read — can only withdraw a frozen pass", "",
         f"Re-run vs run 1 (decisive fields): {cal['rerun_vs_run1']}", "",
         f"K = {cal['K']} persistent placebos per population. kappa = sd of placebo NW t over the TEST window "
         "(1.0 = the frozen inference is calibrated); share |t| > 1.96 should be 5%.", "",
         "| horizon / population | group | kappa | share abs t > 1.96 | 95% crit abs t |", "|---|---|---|---|---|"]
    for key, groups in cal["kappa"].items():
        for g, k in groups.items():
            if k:
                L.append(f"| {key} | {g} | {k['kappa']:.2f} | {100 * k['share_abs_gt_1_96']:.0f}% | "
                         f"{k['crit_abs_95']:.2f} |")
    for key, k in cal["kappa_pair"].items():
        if k:
            L.append(f"| {key} | PAIRED (placebo - placebo) | {k['kappa']:.2f} | {100 * k['share_abs_gt_1_96']:.0f}% | "
                     f"{k['crit_abs_95']:.2f} |")
    L += ["", "## Calibrated IC family — POOLED rows (TEST)", "",
          "| h | variant | mean IC | NW t | kappa | t / kappa | p cal | q cal | BH cal | empirical p |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in cal["families"]["ic"]:
        if r["group"] == "POOLED":
            L.append(f"| {r['h']} | {r['variant']} | {f(r['mean'], 4)} | {f(r['t'], 2)} | "
                     f"{(r['kappa'] or 0):.2f} | {f(r['t_cal'], 2)} | {f(r['p_cal'], 4)[1:]} | "
                     f"{f(r['q_cal'], 3)[1:] if r['q_cal'] is not None else '—'} | {'yes' if r['bh_cal'] else 'no'} | "
                     f"{f(r['p_emp'], 3)[1:] if r['p_emp'] is not None else '—'} |")
    L += ["", "## Calibrated per-sector cells that pass BH (any variant, TEST)", "",
          "| h | variant | sector | mean IC | NW t | kappa | t / kappa | q cal |", "|---|---|---|---|---|---|---|---|"]
    for r in cal["families"]["ic"]:
        if r["group"] != "POOLED" and r["bh_cal"]:
            L.append(f"| {r['h']} | {r['variant']} | {r['group']} | {f(r['mean'], 3)} | {f(r['t'], 2)} | "
                     f"{(r['kappa'] or 0):.2f} | {f(r['t_cal'], 2)} | {f(r['q_cal'], 3)[1:]} |")
    L += ["", "## Calibrated paired family (TEST, pooled)", "",
          "| h | pair | mean diff | NW t | kappa | t / kappa | q cal | BH cal | years > 0 |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in cal["families"]["paired"]:
        L.append(f"| {r['h']} | {r['a']} − {r['b']} | {f(r['mean'], 4)} | {f(r['t'], 2)} | {(r['kappa'] or 0):.2f} | "
                 f"{f(r['t_cal'], 2)} | {f(r['q_cal'], 3)[1:] if r['q_cal'] is not None else '—'} | "
                 f"{'yes' if r['bh_cal'] else 'no'} | {r.get('yrs_pos', '—')} |")
    L += ["", f"Calibrated decision: {cal['decision_cal']}", ""]
    with open(path, "a") as fh:
        fh.write("\n".join(L) + "\n")
    return path
