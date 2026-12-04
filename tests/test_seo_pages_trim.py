"""publish()'s over-budget trim must drop real company pages (2026-11-24 fix: it used to walk the page-less tail of the
priority list and remove nothing)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import seo_pages as S  # noqa: E402


def _page(root, rel):
    p = root / rel / "index.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("<html></html>")


def _setup(tmp_path, monkeypatch, soft_cap):
    seo, out = tmp_path / "seo_site", tmp_path / "web_public"
    out.mkdir()
    for sym in ("AAA", "BBB", "CCC", "DDD"):                      # priority order: AAA highest … DDD lowest with pages
        _page(seo, f"stock/{S.sym_slug(sym)}")
    _page(seo, "stock/ddd/backlog")                              # DDD also has a backlog page (2 files)
    _page(seo, "markets")
    man = {"as_of": "2026-11-23", "order": ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG"],   # EEE..GGG: no pages
           "n_company": 4, "n_universe": 7, "redirects": [],
           "pages": {p: ["h", "2026-11-23"] for p in ("/stock/aaa/", "/stock/bbb/", "/stock/ccc/", "/stock/ddd/",
                                                       "/stock/ddd/backlog/", "/markets/")}}
    mf = tmp_path / "manifest.json"
    mf.write_text(json.dumps(man))
    live = tmp_path / ".seo-pages-live"
    live.write_text("")
    for k, v in {"SEO_DIR": seo, "MANIFEST": mf, "LIVE": live, "EDGE_SRC": tmp_path / "no_edge", "SOFT_CAP": soft_cap}.items():
        monkeypatch.setattr(S, k, v)
    monkeypatch.setattr(S, "switch_on", lambda: True)
    monkeypatch.setattr(S, "due", lambda: (False, "test"))
    return seo, out


def test_trim_drops_lowest_priority_real_pages(tmp_path, monkeypatch):
    # 6 SEO files + 0 other + 60 reserve = 66; cap 63 → over by 3: DDD (2 files) then CCC (1 file)
    seo, out = _setup(tmp_path, monkeypatch, soft_cap=63)
    S.publish(out)
    assert not (out / "stock/ddd").exists() and not (out / "stock/ccc").exists()
    assert (out / "stock/aaa/index.html").exists() and (out / "stock/bbb/index.html").exists()
    sm = (out / "sitemaps/companies-1.xml").read_text()
    assert "/stock/ddd/" not in sm and "/stock/ccc/" not in sm and "/stock/aaa/" in sm


def test_no_trim_under_budget(tmp_path, monkeypatch):
    seo, out = _setup(tmp_path, monkeypatch, soft_cap=10_000)
    S.publish(out)
    for sym in ("aaa", "bbb", "ccc", "ddd"):
        assert (out / f"stock/{sym}/index.html").exists()
    assert (out / "stock/ddd/backlog/index.html").exists()
