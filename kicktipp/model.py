"""Score probabilities and 4/2/1 tip choice.

Two sources of a score-probability matrix:
  * market_matrix: Dixon-Coles goal rates fitted to bookmaker odds (1X2, over/under 2.5, Asian handicap).
    This is the primary source; it won the 5-season backtest (see tools/backtest.py).
  * TeamModel: time-weighted Dixon-Coles team strengths from past results. Used only when no odds exist yet.
"""
from __future__ import annotations
import math
import numpy as np
import pandas as pd
from scipy.optimize import least_squares, minimize, minimize_scalar
from scipy.stats import poisson

MAX_GOALS = 10
K = np.arange(MAX_GOALS + 1)
_I, _J = np.indices((MAX_GOALS + 1, MAX_GOALS + 1))
_TOTAL = _I + _J
_DIFF = _I - _J


def points(tip, result):
    (a, b), (x, y) = tip, result
    if (a, b) == (x, y):
        return 4
    if a - b == x - y:
        return 2
    if np.sign(a - b) == np.sign(x - y):
        return 1
    return 0


def dc_matrix(lh, la, rho=0.0):
    lh = float(np.clip(lh, 0.05, 6.0)); la = float(np.clip(la, 0.05, 6.0))
    p = np.outer(poisson.pmf(K, lh), poisson.pmf(K, la))
    tau = [1 - lh * la * rho, 1 + lh * rho, 1 + la * rho, 1 - rho]
    if min(tau) <= 0:
        raise ValueError('invalid rho')
    p[0, 0] *= tau[0]; p[0, 1] *= tau[1]; p[1, 0] *= tau[2]; p[1, 1] *= tau[3]
    return p / p.sum()


def outcome_probs(p):
    return float(p[_DIFF > 0].sum()), float(p[_DIFF == 0].sum()), float(p[_DIFF < 0].sum())


def expected_goals(p):
    return float((p.sum(axis=1) * K).sum()), float((p.sum(axis=0) * K).sum())


def best_tip(p, max_tip=6):
    """Tip with the highest expected 4/2/1 points, plus the runners-up and the points distribution."""
    tend = {1: p[_DIFF > 0].sum(), 0: p[_DIFF == 0].sum(), -1: p[_DIFF < 0].sum()}
    diffs = {d: p[_DIFF == d].sum() for d in range(-MAX_GOALS, MAX_GOALS + 1)}
    cands = []
    for a in range(max_tip + 1):
        for b in range(max_tip + 1):
            s = int(np.sign(a - b))
            pe, pd_, pt = p[a, b], diffs[a - b], tend[s]
            ep = 4 * pe + 2 * (pd_ - pe) + 1 * (pt - pd_)
            cands.append((ep, a, b, pe, pd_ - pe, pt - pd_))
    cands.sort(key=lambda c: -c[0])
    ep, a, b, p4, p2, p1 = cands[0]
    return {'tip': f'{a}:{b}', 'ep': float(ep),
            'dist': [float(1 - p4 - p2 - p1), float(p1), float(p2), float(p4)],  # P(0), P(1), P(2), P(4)
            'alternatives': [{'tip': f'{c[1]}:{c[2]}', 'ep': round(float(c[0]), 3)} for c in cands[1:4]]}


# ---------------------------------------------------------------- market
def fair(*odds):
    v = 1 / np.asarray(odds, dtype=float)
    if not np.isfinite(v).all() or (v <= 0).any() or not 0.98 <= v.sum() <= 1.35:
        raise ValueError('odds')
    return v / v.sum()


def _ah_cover(p, line):
    """Probability that home covers handicap `line` (quarter lines split), pushes removed."""
    def single(l):
        x = _DIFF + l
        w, push = p[x > 1e-9].sum(), p[np.abs(x) < 1e-9].sum()
        return w / (1 - push) if push < 1 else 0.5
    if abs(round(line * 4)) % 2 == 1:
        return 0.5 * (single(line - .25) + single(line + .25))
    return single(line)


def market_matrix(o):
    """o: dict with h,d,a (decimal odds) and optional over,under (2.5) and ah_line, ah_home, ah_away."""
    ph, pd_, pa = fair(o['h'], o['d'], o['a'])
    targets = []
    try:
        targets.append(('ou', fair(o['over'], o['under'])[0]))
    except (KeyError, TypeError, ValueError):
        pass
    try:
        line = float(o['ah_line'])
        if math.isfinite(line):
            targets.append(('ah', fair(o['ah_home'], o['ah_away'])[0], line))
    except (KeyError, TypeError, ValueError):
        pass

    def mat(x):
        try:
            return dc_matrix(math.exp(x[0]), math.exp(x[1]), x[2])
        except ValueError:
            return None

    def res(x):
        p = mat(x)
        if p is None:
            return [1.0] * (3 + len(targets))
        h, d, a = outcome_probs(p)
        r = [h - ph, d - pd_, a - pa]
        for t in targets:
            r.append((p[_TOTAL > 2.5].sum() - t[1]) if t[0] == 'ou' else (_ah_cover(p, t[2]) - t[1]))
        return r
    sol = least_squares(res, [math.log(1.5), math.log(1.15), 0.0], bounds=([-3, -3, -.2], [1.8, 1.8, .2]))
    p = mat(sol.x)
    if p is None:
        raise ValueError('market fit failed')
    return p, {'p_market': [float(ph), float(pd_), float(pa)], 'fit_error': float(np.abs(sol.fun).max()),
               'inputs': [t[0] for t in targets]}


# ---------------------------------------------------------------- team model
class TeamModel:
    """Time-weighted Poisson strengths with Dixon-Coles low-score correction (spec chosen by the old backtest)."""

    def __init__(self, half_life=365, ridge=8.0, lookback=1095):
        self.half_life, self.ridge, self.lookback = half_life, ridge, lookback

    def fit(self, games: pd.DataFrame, at: pd.Timestamp):
        g = games[(games.date < at) & (games.date >= at - pd.Timedelta(days=self.lookback))]
        if len(g) < 150:
            raise ValueError('too few games')
        teams = sorted(set(g.home) | set(g.away)); n = len(teams); ix = {t: i for i, t in enumerate(teams)}
        hi = g.home.map(ix).to_numpy(); ai = g.away.map(ix).to_numpy()
        yh = g.hg.to_numpy(float); ya = g.ag.to_numpy(float)
        w = np.exp(-np.log(2) * np.maximum((at - g.date).dt.days.to_numpy(), 0) / self.half_life)
        r = self.ridge

        def obj(z):
            att = z[:n] - z[:n].mean(); de = z[n:2 * n] - z[n:2 * n].mean(); base, home = z[-2:]
            eh = np.clip(base + home + att[hi] - de[ai], -4, 2.2); ea = np.clip(base + att[ai] - de[hi], -4, 2.2)
            lh, la = np.exp(eh), np.exp(ea)
            rh, ra = w * (lh - yh), w * (la - ya)
            f = np.sum(w * (lh - yh * eh + la - ya * ea)) + .5 * r * (att @ att + de @ de) + .1 * r * home ** 2
            ga = np.bincount(hi, rh, n) + np.bincount(ai, ra, n); gd = -np.bincount(ai, rh, n) - np.bincount(hi, ra, n)
            grad = np.r_[ga - ga.mean() + r * att, gd - gd.mean() + r * de, np.sum(rh + ra), np.sum(rh) + .2 * r * home]
            return f, grad
        z0 = np.zeros(2 * n + 2); z0[-2] = math.log(max(np.r_[yh, ya].mean(), .5)); z0[-1] = .2
        z = minimize(obj, z0, jac=True, method='L-BFGS-B', options={'maxiter': 400}).x
        self.ix, self.att, self.de = ix, z[:n] - z[:n].mean(), z[n:2 * n] - z[n:2 * n].mean()
        self.base, self.home = z[-2], z[-1]
        lh, la = self.rates(g.home, g.away)
        x, y = g.hg.to_numpy(int), g.ag.to_numpy(int)

        def loss(rho):
            t = np.ones(len(g))
            m = (x == 0) & (y == 0); t[m] = 1 - rho * lh[m] * la[m]
            m = (x == 0) & (y == 1); t[m] = 1 + rho * lh[m]
            m = (x == 1) & (y == 0); t[m] = 1 + rho * la[m]
            m = (x == 1) & (y == 1); t[m] = 1 - rho
            return 1e12 if (t <= 0).any() else -float(np.sum(w * np.log(t)))
        self.rho = float(minimize_scalar(loss, bounds=(-.12, .12), method='bounded').x)
        return self

    def rates(self, homes, aways):
        def s(arr, t):
            j = self.ix.get(t)
            return 0.0 if j is None else float(arr[j])
        lh = np.array([math.exp(np.clip(self.base + self.home + s(self.att, h) - s(self.de, a), -3, 1.7)) for h, a in zip(homes, aways)])
        la = np.array([math.exp(np.clip(self.base + s(self.att, a) - s(self.de, h), -3, 1.7)) for h, a in zip(homes, aways)])
        return lh, la

    def matrix(self, home, away):
        lh, la = self.rates([home], [away])
        return dc_matrix(lh[0], la[0], self.rho)
