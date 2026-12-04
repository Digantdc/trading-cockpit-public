"""Tests for M-025 (regime model): HMM recursions, label/feature timing, readout, scoring output.

No network: every test builds synthetic series. Run: python3 -m pytest -q tests/test_model_regime.py
"""
import itertools
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "models" / "M-025" / "code"
for p in (str(CODE), str(ROOT / "pipeline")):
    if p not in sys.path:
        sys.path.insert(0, p)

import hmm as HMM  # noqa: E402
import metrics as MX  # noqa: E402
import regime_data as D  # noqa: E402
import regime_models as RM  # noqa: E402


def _sim_hmm(T=2000, seed=0):
    rng = np.random.default_rng(seed)
    A = np.array([[0.97, 0.03], [0.08, 0.92]])
    s = np.zeros(T, int)
    for t in range(1, T):
        s[t] = rng.choice(2, p=A[s[t - 1]])
    mu = np.array([[0.0, 0.0], [2.0, -1.5]])
    X = mu[s] + rng.normal(size=(T, 2)) * np.where(s[:, None] == 1, 1.5, 0.7)
    return X, s, A


def _bdays(n, start="2000-01-03"):
    return pd.bdate_range(start, periods=n)


class TestHMM(unittest.TestCase):
    def test_forward_matches_brute_force(self):
        X, _, _ = _sim_hmm(400)
        m = HMM.GaussianHMM(2, n_restarts=1, n_iter=20).fit(X)
        from scipy.stats import multivariate_normal as mvn
        xs = X[:6]
        tot = 0.0
        for path in itertools.product(range(2), repeat=6):
            p = m.startprob_[path[0]] * mvn.pdf(xs[0], m.means_[path[0]], m.covars_[path[0]])
            for t in range(1, 6):
                p *= m.transmat_[path[t - 1], path[t]] * mvn.pdf(xs[t], m.means_[path[t]], m.covars_[path[t]])
            tot += p
        self.assertAlmostEqual(np.log(tot), m.score(xs), places=8)

    def test_numba_and_numpy_paths_agree(self):
        X, _, _ = _sim_hmm(500)
        m = HMM.GaussianHMM(2, n_restarts=1, n_iter=10).fit(X)
        B = np.exp(HMM.log_gauss(X, m.means_, m.covars_))
        a1, c1 = HMM.forward(m.startprob_, m.transmat_, B, use_numba=True)
        a2, c2 = HMM.forward(m.startprob_, m.transmat_, B, use_numba=False)
        self.assertLess(np.abs(a1 - a2).max(), 1e-12)
        b1 = HMM.backward(m.transmat_, B, c1, use_numba=True)
        b2 = HMM.backward(m.transmat_, B, c2, use_numba=False)
        self.assertLess(np.abs(b1 - b2).max(), 1e-9)

    def test_em_recovers_transitions_and_is_monotone(self):
        X, s, A = _sim_hmm(3000, seed=1)
        m = HMM.GaussianHMM(2, n_restarts=2).fit(X)
        m.reorder(np.argsort(m.means_[:, 0]))
        self.assertLess(np.abs(m.transmat_ - A).max(), 0.03)
        # EM never decreases the likelihood
        h = HMM.GaussianHMM(2, n_restarts=1)
        pi, Am, mu, cv = h._init(X, 0)
        prev = -np.inf
        for _ in range(15):
            ll, g, xs = h._estep(X, pi, Am, mu, cv)
            # monotone up to the reg_covar / probability-floor perturbation of the M-step
            self.assertGreaterEqual(ll, prev - 1e-6 * abs(ll) - 1e-6)
            prev = ll
            pi, Am, mu, cv = h._mstep(X, g, xs)

    def test_filter_is_causal(self):
        X, _, _ = _sim_hmm(600, seed=2)
        m = HMM.GaussianHMM(2, n_restarts=1, n_iter=30).fit(X)
        f_full = m.filter(X)
        X2 = X.copy()
        X2[400:] = X2[400:] + 50.0                          # wreck the future
        f_cut = m.filter(X2)
        self.assertLess(np.abs(f_full[:400] - f_cut[:400]).max(), 1e-12)

    def test_nan_rows_propagate(self):
        X, _, _ = _sim_hmm(300, seed=3)
        m = HMM.GaussianHMM(2, n_restarts=1, n_iter=20).fit(X)
        X2 = X.copy()
        X2[100] = np.nan
        f = m.filter(X2)
        self.assertTrue(np.isfinite(f).all())
        np.testing.assert_allclose(f[100], f[99] @ m.transmat_, atol=1e-12)

    def test_replicates_statsmodels_markov_switching(self):
        """Independent replication: univariate 2-state switching mean+variance vs statsmodels."""
        import statsmodels.api as sm
        rng = np.random.default_rng(7)
        T = 1500
        A = np.array([[0.98, 0.02], [0.05, 0.95]])
        s = np.zeros(T, int)
        for t in range(1, T):
            s[t] = rng.choice(2, p=A[s[t - 1]])
        x = np.where(s == 0, rng.normal(0.0, 0.5, T), rng.normal(1.5, 1.5, T))
        mine = HMM.GaussianHMM(2, n_restarts=3, reg_covar=1e-9).fit(x[:, None])
        mine.reorder(np.argsort(mine.means_[:, 0]))
        r = sm.tsa.MarkovRegression(x, k_regimes=2, trend="c", switching_variance=True).fit(disp=False)
        P = r.regime_transition[:, :, 0]                    # P[i, j] = P(S_t = i | S_t-1 = j)
        prm = dict(zip(r.model.param_names, np.asarray(r.params)))
        mu_sm = np.array([prm["const[0]"], prm["const[1]"]])
        o = np.argsort(mu_sm)
        P = P[np.ix_(o, o)]
        np.testing.assert_allclose(np.sort(mu_sm), mine.means_[:, 0], atol=0.05)
        np.testing.assert_allclose(np.diag(P), np.diag(mine.transmat_), atol=0.01)


class TestLabels(unittest.TestCase):
    def _series(self, n=600, seed=0):
        idx = _bdays(n)
        rng = np.random.default_rng(seed)
        spy = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), idx)
        vix = pd.Series(np.exp(np.log(18) + np.cumsum(rng.normal(0, 0.03, n)) * 0.3), idx)
        return spy, vix

    def test_label_definition_by_hand(self):
        spy, vix = self._series()
        lab = D.build_labels(spy, vix)
        q = vix.rolling(252, min_periods=252).quantile(0.8)
        for t in (260, 300, 450):
            r = spy.iloc[t + 21] / spy.iloc[t] - 1
            v = vix.iloc[t + 21] > q.iloc[t + 21]
            self.assertEqual(lab["y"].iloc[t], float((r < -0.05) or v))
            self.assertAlmostEqual(lab["r21"].iloc[t], r)
        self.assertTrue(lab["y"].iloc[-21:].isna().all())     # immature labels stay NaN
        self.assertTrue(lab["y"].iloc[:230].isna().all())     # VIX window < 252 at t+21
        self.assertFalse(np.isnan(lab["y"].iloc[230]))        # first t with 252 closes at t+21

    def test_spy_leg_and_vix_leg(self):
        idx = _bdays(400)
        spy = pd.Series(100.0, idx)
        spy.iloc[330:] = 90.0                                 # -10 % step at 330
        vix = pd.Series(15.0 + 0.001 * np.arange(400), idx)  # rising -> VIX above its q80 from 252 on
        lab = D.build_labels(spy, vix)
        self.assertEqual(lab["y_spy"].iloc[320], 1.0)        # 320 + 21 = 341 >= 330
        self.assertEqual(lab["y_spy"].iloc[300], 0.0)
        self.assertEqual(lab["y_vix"].iloc[300], 1.0)

    def test_features_do_not_peek(self):
        spy, vix = self._series(700, seed=4)
        idx = spy.index
        raw = {"spy": spy, "vix": vix,
               "add": pd.Series(np.random.default_rng(1).normal(0, 800, 700), idx),
               "hy_oas": pd.Series(4 + np.random.default_rng(2).normal(0, 0.05, 700).cumsum(), idx),
               "t10y3m": pd.Series(1 + np.random.default_rng(3).normal(0, 0.02, 700).cumsum(), idx),
               "audjpy": pd.Series(80 * np.exp(np.random.default_rng(5).normal(0, 0.005, 700).cumsum()), idx),
               "dxy": pd.Series(95 * np.exp(np.random.default_rng(6).normal(0, 0.003, 700).cumsum()), idx)}
        f1 = D.build_features(raw)
        cut = 500
        raw2 = {k: v.copy() for k, v in raw.items()}
        for k in raw2:
            raw2[k].iloc[cut:] = raw2[k].iloc[cut:] * 3.0      # change the future only
        f2 = D.build_features(raw2)
        a, b = f1.iloc[:cut].to_numpy(), f2.iloc[:cut].to_numpy()
        both = ~(np.isnan(a) | np.isnan(b))
        self.assertLess(np.abs(a[both] - b[both]).max(), 1e-12)
        # FRED lag: the HY OAS value dated d is first used one business day later
        oas = raw["hy_oas"]
        self.assertAlmostEqual(f1["hy_oas"].iloc[300], oas.iloc[299])
        # FX enters the session after its bar date
        aj = np.log(raw["audjpy"] / raw["audjpy"].shift(21))
        self.assertAlmostEqual(f1["audjpy_ret21"].iloc[300], aj.iloc[299])


class TestReadoutAndMetrics(unittest.TestCase):
    def test_readout_rates(self):
        W = np.array([[1, 0], [1, 0], [0, 1], [0, 1]], float)
        y = np.array([0, 0, 1, 0], float)
        r, mass = RM.readout(W, y)
        self.assertEqual(r, [0.0, 0.5])
        self.assertEqual(mass, [2.0, 2.0])

    def test_auc_brier_bh(self):
        y = np.array([0, 0, 1, 1], float)
        self.assertEqual(MX.auc(np.array([0.1, 0.2, 0.8, 0.9]), y), 1.0)
        self.assertAlmostEqual(MX.brier(np.full(4, 0.5), y), 0.25)
        q = MX.bh([0.01, 0.04, 0.03, 0.5])
        np.testing.assert_allclose(q, [0.04, 0.0533333, 0.0533333, 0.5], atol=1e-6)

    def test_block_bootstrap_detects_and_ignores(self):
        rng = np.random.default_rng(0)
        d0 = rng.normal(0, 1, 2000)
        self.assertGreater(MX.block_boot_mean(d0, n_boot=400)[2], 0.05)
        d1 = d0 + 0.5
        self.assertLess(MX.block_boot_mean(d1, n_boot=400)[2], 0.01)

    def test_episodes(self):
        y = np.zeros(200)
        y[10:15] = 1
        y[20:22] = 1          # within 21 sessions -> same episode
        y[100:101] = 1
        self.assertEqual(MX.episodes(y), 2)


class TestScoreOutput(unittest.TestCase):
    def test_score_writes_contract(self):
        sys.path.insert(0, str(ROOT / "pipeline"))
        import model_regime as MR
        n = 1400
        idx = _bdays(n)
        rng = np.random.default_rng(11)
        spy = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n))), idx)
        vix = pd.Series(np.clip(18 * np.exp(np.cumsum(rng.normal(0, 0.04, n)) * 0.2), 9, 80), idx)
        raw = {"spy": spy, "vix": vix,
               "add": pd.Series(rng.normal(0, 800, n), idx),
               "hy_oas": pd.Series(4 + rng.normal(0, 0.05, n).cumsum() * 0.2, idx),
               "t10y3m": pd.Series(1 + rng.normal(0, 0.02, n).cumsum(), idx),
               "audjpy": pd.Series(80 * np.exp(rng.normal(0, 0.005, n).cumsum()), idx),
               "dxy": pd.Series(95 * np.exp(rng.normal(0, 0.003, n).cumsum()), idx),
               "hg_adj": pd.Series(3 + rng.normal(0, 0.03, n).cumsum() * 0.1, idx),
               "hg": pd.Series(3 + rng.normal(0, 0.03, n).cumsum() * 0.1, idx),
               "gc_adj": pd.Series(1200 + rng.normal(0, 5, n).cumsum(), idx),
               "gc": pd.Series(1200 + rng.normal(0, 5, n).cumsum(), idx)}
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            params = MR.fit_params_for_test(raw, n_restarts=1)
            out = MR.score(raw=raw, params=params, out_json=td / "regime.json", ledger=td / "ledger.csv",
                           today=idx[-1].date())
            doc = json.loads((td / "regime.json").read_text())
            for k in ("as_of", "p_riskoff_21d", "state", "state_label", "features_used", "model_version",
                      "calibration_note"):
                self.assertIn(k, doc)
            self.assertTrue(0.0 <= doc["p_riskoff_21d"] <= 1.0)
            self.assertEqual(doc["as_of"], str(idx[-1].date()))
            led = pd.read_csv(td / "ledger.csv")
            self.assertEqual(len(led), 1)
            # idempotent per as_of: a second run the same day does not add a row
            MR.score(raw=raw, params=params, out_json=td / "regime.json", ledger=td / "ledger.csv",
                     today=idx[-1].date())
            self.assertEqual(len(pd.read_csv(td / "ledger.csv")), 1)
            self.assertEqual(out["status"], "ok")


def _raw(n=1400, seed=11):
    idx = _bdays(n)
    rng = np.random.default_rng(seed)
    return {"spy": pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n))), idx),
            "vix": pd.Series(np.clip(18 * np.exp(np.cumsum(rng.normal(0, 0.04, n)) * 0.2), 9, 80), idx),
            "add": pd.Series(rng.normal(0, 800, n), idx),
            "hy_oas": pd.Series(4 + rng.normal(0, 0.05, n).cumsum() * 0.2, idx),
            "t10y3m": pd.Series(1 + rng.normal(0, 0.02, n).cumsum(), idx),
            "audjpy": pd.Series(80 * np.exp(rng.normal(0, 0.005, n).cumsum()), idx),
            "dxy": pd.Series(95 * np.exp(rng.normal(0, 0.003, n).cumsum()), idx),
            "hg_adj": pd.Series(3 + rng.normal(0, 0.03, n).cumsum() * 0.1, idx),
            "hg": pd.Series(3 + rng.normal(0, 0.03, n).cumsum() * 0.1, idx),
            "gc_adj": pd.Series(1200 + rng.normal(0, 5, n).cumsum(), idx),
            "gc": pd.Series(1200 + rng.normal(0, 5, n).cumsum(), idx)}


class TestStaleGuardSuspendAndDrift(unittest.TestCase):
    """G6 controls added 2026-10-19 (experiments.log E015)."""

    @classmethod
    def setUpClass(cls):
        import model_regime as MR
        cls.MR = MR
        cls.raw = _raw()
        cls.params = MR.fit_params_for_test(cls.raw, n_restarts=1)
        cls.last = cls.raw["spy"].index[-1]

    def _score(self, td, raw=None, today=None, flag=False):
        if flag:
            (td / "SUSPENDED").write_text("owner review after a forward breach")
        return self.MR.score(raw=raw or self.raw, params=self.params, out_json=td / "regime.json",
                             ledger=td / "ledger.csv", today=today or self.last.date(), monitor_ref=None,
                             suspend_flag=td / "SUSPENDED")

    def test_lagging_vix_is_stale_and_not_logged(self):
        raw = dict(self.raw)
        raw["vix"] = raw["vix"].iloc[:-1]                 # VIX one session behind SPY (would be ffilled)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            doc = self._score(td, raw=raw)
            self.assertEqual(doc["status"], "stale")
            self.assertTrue(any("CBOE:VIX" in r for r in doc["stale_reasons"]))
            self.assertFalse((td / "ledger.csv").exists())
            self.assertEqual(self.MR.check(td / "regime.json"), [])

    def test_dead_store_is_stale_but_holiday_is_not(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            one = (self.last + pd.offsets.BDay(2)).date()     # one missed weekday (holiday / pre-close run)
            doc = self._score(td, today=one)
            self.assertEqual((doc["status"], doc["age_bdays"]), ("ok", 1))
            late = (self.last + pd.offsets.BDay(5)).date()    # four missed weekdays
            doc = self._score(td, today=late)
            self.assertEqual(doc["status"], "stale")
            self.assertEqual(doc["age_bdays"], 4)
            self.assertEqual(len(pd.read_csv(td / "ledger.csv")), 1)   # only the fresh run logged

    def test_kill_switch_withholds_p_but_keeps_shadow_row(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            doc = self._score(td, flag=True)
            self.assertEqual(doc["status"], "suspended")
            self.assertIsNone(doc["p_riskoff_21d"])
            self.assertIn("owner review", doc["suspended_reason"])
            self.assertEqual(len(pd.read_csv(td / "ledger.csv")), 1)
            self.assertEqual(self.MR.check(td / "regime.json"), [])

    def test_drift_bands(self):
        import monitor_ref as MON
        rng = np.random.default_rng(3)
        x = rng.normal(size=5000)
        inner = MON.edges_from(x)
        rs = MON.shares(x, inner)
        self.assertEqual(len(inner), 9)
        self.assertAlmostEqual(MON.psi(rs, rs), 0.0, places=12)
        roll = MON.rolling_psi(x, inner, rs, window=252)
        self.assertEqual(len(roll), 5000 - 252 + 1)
        self.assertAlmostEqual(roll[-1], MON.psi(rs, MON.shares(x[-252:], inner)), places=10)
        ref = {"window": 252, "reference": "test", "rule": "test", "params_md5": None,
               "inputs": {"a": {"inner_edges": list(inner), "ref_share": list(rs),
                                "rolling_psi": {"p95": 0.2}, "rolling_psi_max": 1.0, "support": [-6.0, 6.0]}}}
        same = pd.DataFrame({"a": x[-300:]})
        self.assertEqual(MON.assess(ref, same)["status"], "normal")
        shifted = pd.DataFrame({"a": x[-300:] + 0.8})
        self.assertIn(MON.assess(ref, shifted)["inputs"]["a"]["status"], ("watch", "breach"))
        far = pd.DataFrame({"a": np.r_[x[-299:], 9.0]})    # last value outside the training range
        self.assertEqual(MON.assess(ref, far)["status"], "breach")


if __name__ == "__main__":
    unittest.main()
