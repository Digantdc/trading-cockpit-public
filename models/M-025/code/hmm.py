"""Gaussian hidden Markov model (full covariance), Baum-Welch EM with scaled forward-backward.

Written for M-025 because hmmlearn is not installed (and the nightly should not depend on it). The
recursions run under numba when it is importable and fall back to identical pure-numpy loops otherwise
(tests/test_model_regime.py checks both against brute-force enumeration and against statsmodels'
Markov-switching regression on a univariate series).

Conventions: X is (T, d), already standardized. NaN rows carry no emission information (likelihood 1 for
every state): the filter simply propagates through them. Filtered probabilities P(S_t | x_1..x_t) are the
only quantity the regime readout ever uses (never the smoothed ones), so live and backtest agree.
"""
from __future__ import annotations

import math

import numpy as np

try:                                                        # optional acceleration
    from numba import njit
    HAVE_NUMBA = True
except Exception:                                           # pragma: no cover
    HAVE_NUMBA = False

    def njit(*a, **k):
        def deco(f):
            return f
        return deco if not (a and callable(a[0])) else a[0]


# ------------------------------------------------------------------ recursions
def _forward_py(pi, A, B):
    T, K = B.shape
    alpha = np.empty((T, K))
    c = np.empty(T)
    a = pi * B[0]
    s = a.sum()
    c[0] = s
    alpha[0] = a / s
    for t in range(1, T):
        a = (alpha[t - 1] @ A) * B[t]
        s = a.sum()
        c[t] = s
        alpha[t] = a / s
    return alpha, c


def _backward_py(A, B, c):
    T, K = B.shape
    beta = np.empty((T, K))
    beta[T - 1] = 1.0
    for t in range(T - 2, -1, -1):
        beta[t] = (A @ (B[t + 1] * beta[t + 1])) / c[t + 1]
    return beta


def _xi_sum_py(alpha, beta, A, B, c):
    T, K = B.shape
    xs = np.zeros((K, K))
    for t in range(T - 1):
        xs += np.outer(alpha[t], B[t + 1] * beta[t + 1]) * A / c[t + 1]
    return xs


@njit(cache=False)
def _forward_nb(pi, A, B):
    T, K = B.shape
    alpha = np.empty((T, K))
    c = np.empty(T)
    s = 0.0
    for j in range(K):
        alpha[0, j] = pi[j] * B[0, j]
        s += alpha[0, j]
    c[0] = s
    for j in range(K):
        alpha[0, j] /= s
    for t in range(1, T):
        s = 0.0
        for j in range(K):
            acc = 0.0
            for i in range(K):
                acc += alpha[t - 1, i] * A[i, j]
            alpha[t, j] = acc * B[t, j]
            s += alpha[t, j]
        c[t] = s
        for j in range(K):
            alpha[t, j] /= s
    return alpha, c


@njit(cache=False)
def _backward_nb(A, B, c):
    T, K = B.shape
    beta = np.empty((T, K))
    for j in range(K):
        beta[T - 1, j] = 1.0
    tmp = np.empty(K)
    for t in range(T - 2, -1, -1):
        for j in range(K):
            tmp[j] = B[t + 1, j] * beta[t + 1, j]
        for i in range(K):
            acc = 0.0
            for j in range(K):
                acc += A[i, j] * tmp[j]
            beta[t, i] = acc / c[t + 1]
    return beta


@njit(cache=False)
def _xi_sum_nb(alpha, beta, A, B, c):
    T, K = B.shape
    xs = np.zeros((K, K))
    for t in range(T - 1):
        for i in range(K):
            for j in range(K):
                xs[i, j] += alpha[t, i] * A[i, j] * B[t + 1, j] * beta[t + 1, j] / c[t + 1]
    return xs


def forward(pi, A, B, use_numba=None):
    use = HAVE_NUMBA if use_numba is None else (use_numba and HAVE_NUMBA)
    f = _forward_nb if use else _forward_py
    return f(np.ascontiguousarray(pi, float), np.ascontiguousarray(A, float), np.ascontiguousarray(B, float))


def backward(A, B, c, use_numba=None):
    use = HAVE_NUMBA if use_numba is None else (use_numba and HAVE_NUMBA)
    f = _backward_nb if use else _backward_py
    return f(np.ascontiguousarray(A, float), np.ascontiguousarray(B, float), np.ascontiguousarray(c, float))


def xi_sum(alpha, beta, A, B, c, use_numba=None):
    use = HAVE_NUMBA if use_numba is None else (use_numba and HAVE_NUMBA)
    f = _xi_sum_nb if use else _xi_sum_py
    return f(*(np.ascontiguousarray(z, float) for z in (alpha, beta, A, B, c)))


# ------------------------------------------------------------------ emissions
def log_gauss(X, means, covars):
    """(T, K) log N(x_t; mu_k, Sigma_k); rows with any NaN -> 0 (no information)."""
    T, d = X.shape
    K = means.shape[0]
    out = np.zeros((T, K))
    bad = np.isnan(X).any(axis=1)
    Xg = X[~bad]
    for k in range(K):
        L = np.linalg.cholesky(covars[k])
        z = np.linalg.solve(L, (Xg - means[k]).T)
        logdet = 2.0 * np.log(np.diag(L)).sum()
        out[~bad, k] = -0.5 * (d * math.log(2 * math.pi) + logdet + (z * z).sum(axis=0))
    return out


def _scaled(logB):
    m = logB.max(axis=1)
    return np.exp(logB - m[:, None]), m


# ------------------------------------------------------------------ model
class GaussianHMM:
    def __init__(self, n_states=2, reg_covar=1e-3, n_iter=500, tol=1e-6, n_restarts=10,
                 seed=20261016, init_diag=0.95, use_numba=None):
        self.K = int(n_states)
        self.reg = float(reg_covar)
        self.n_iter = int(n_iter)
        self.tol = float(tol)
        self.n_restarts = int(n_restarts)
        self.seed = int(seed)
        self.init_diag = float(init_diag)
        self.use_numba = use_numba
        self.startprob_ = self.transmat_ = self.means_ = self.covars_ = None
        self.loglik_ = None
        self.n_iter_ = None
        self.restart_ll_ = []

    # --- core
    def _estep(self, X, pi, A, means, covars):
        logB = log_gauss(X, means, covars)
        B, m = _scaled(logB)
        alpha, c = forward(pi, A, B, self.use_numba)
        beta = backward(A, B, c, self.use_numba)
        gamma = alpha * beta
        gamma /= gamma.sum(axis=1, keepdims=True)
        xs = xi_sum(alpha, beta, A, B, c, self.use_numba)
        ll = float(np.log(c).sum() + m.sum())
        return ll, gamma, xs

    def _mstep(self, X, gamma, xs):
        good = ~np.isnan(X).any(axis=1)
        Xg, Gg = X[good], gamma[good]
        K, d = self.K, X.shape[1]
        pi = gamma[0] + 1e-6
        pi /= pi.sum()
        A = xs + 1e-10
        A /= A.sum(axis=1, keepdims=True)
        w = Gg.sum(axis=0) + 1e-10
        means = (Gg.T @ Xg) / w[:, None]
        covars = np.empty((K, d, d))
        for k in range(K):
            D = Xg - means[k]
            covars[k] = (Gg[:, k, None] * D).T @ D / w[k] + self.reg * np.eye(d)
        return pi, A, means, covars

    def _init(self, X, r):
        from sklearn.cluster import KMeans
        good = ~np.isnan(X).any(axis=1)
        Xg = X[good]
        K, d = self.K, X.shape[1]
        km = KMeans(n_clusters=K, n_init=1, random_state=self.seed + r).fit(Xg)
        means = km.cluster_centers_.copy()
        covars = np.empty((K, d, d))
        for k in range(K):
            pts = Xg[km.labels_ == k]
            covars[k] = (np.cov(pts.T) if len(pts) > d else np.eye(d)) + self.reg * np.eye(d)
        A = np.full((K, K), (1 - self.init_diag) / max(K - 1, 1))
        np.fill_diagonal(A, self.init_diag if K > 1 else 1.0)
        pi = np.full(K, 1.0 / K)
        return pi, A, means, covars

    def fit(self, X):
        X = np.asarray(X, float)
        n = max(int((~np.isnan(X).any(axis=1)).sum()), 1)
        best = None
        self.restart_ll_ = []
        for r in range(self.n_restarts):
            pi, A, means, covars = self._init(X, r)
            prev = -np.inf
            ll = -np.inf
            it = 0
            for it in range(1, self.n_iter + 1):
                ll, gamma, xs = self._estep(X, pi, A, means, covars)
                pi, A, means, covars = self._mstep(X, gamma, xs)
                if abs(ll / n - prev / n) < self.tol:
                    break
                prev = ll
            ll = self._estep(X, pi, A, means, covars)[0]
            self.restart_ll_.append(ll)
            if best is None or ll > best[0]:
                best = (ll, pi, A, means, covars, it)
        self.loglik_, self.startprob_, self.transmat_, self.means_, self.covars_, self.n_iter_ = best
        return self

    # --- inference
    def filter(self, X):
        """P(S_t | x_1..x_t), (T, K)."""
        logB = log_gauss(np.asarray(X, float), self.means_, self.covars_)
        B, _ = _scaled(logB)
        alpha, _ = forward(self.startprob_, self.transmat_, B, self.use_numba)
        return alpha

    def smooth(self, X):
        X = np.asarray(X, float)
        return self._estep(X, self.startprob_, self.transmat_, self.means_, self.covars_)[1]

    def score(self, X):
        X = np.asarray(X, float)
        return self._estep(X, self.startprob_, self.transmat_, self.means_, self.covars_)[0]

    def n_params(self, d):
        K = self.K
        return K * d + K * d * (d + 1) // 2 + K * (K - 1) + (K - 1)

    # --- ordering and persistence
    def reorder(self, order):
        o = np.asarray(order)
        self.startprob_ = self.startprob_[o]
        self.transmat_ = self.transmat_[np.ix_(o, o)]
        self.means_ = self.means_[o]
        self.covars_ = self.covars_[o]
        return self

    def to_dict(self):
        return {"K": self.K, "startprob": self.startprob_.tolist(), "transmat": self.transmat_.tolist(),
                "means": self.means_.tolist(), "covars": self.covars_.tolist(),
                "loglik": self.loglik_, "n_iter": self.n_iter_, "restart_ll": self.restart_ll_,
                "reg_covar": self.reg, "tol": self.tol, "n_restarts": self.n_restarts, "seed": self.seed}

    @classmethod
    def from_dict(cls, d, use_numba=None):
        m = cls(n_states=d["K"], reg_covar=d.get("reg_covar", 1e-3), use_numba=use_numba)
        m.startprob_ = np.asarray(d["startprob"], float)
        m.transmat_ = np.asarray(d["transmat"], float)
        m.means_ = np.asarray(d["means"], float)
        m.covars_ = np.asarray(d["covars"], float)
        m.loglik_ = d.get("loglik")
        m.n_iter_ = d.get("n_iter")
        return m


def stationary(A):
    w, v = np.linalg.eig(np.asarray(A, float).T)
    i = int(np.argmin(np.abs(w - 1)))
    s = np.real(v[:, i])
    return s / s.sum()


def expected_durations(A):
    d = np.diag(np.asarray(A, float))
    return [float(1.0 / (1.0 - x)) if x < 1 else float("inf") for x in d]
