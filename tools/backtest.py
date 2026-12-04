"""Walk-forward backtest in 4/2/1 points: every week is tipped only with what was known before it.

Compares the new odds model with the old app (team model + 30 % odds) and the team model alone.
Writes data/backtest.json, shown on the Info page. Re-runs only when an odds file changed.
"""
from __future__ import annotations
import hashlib
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kicktipp.model import TeamModel, market_matrix, best_tip, points  # noqa: E402
from kicktipp.sources import DATA, history_games, _odds_rows  # noqa: E402

OUT = DATA / 'backtest.json'


def old_app(p, o):
    q = 1 / np.array([o['h'], o['d'], o['a']]); q /= q.sum()
    i, j = np.indices(p.shape); masks = [i > j, i == j, i < j]
    base = np.array([p[m].sum() for m in masks]); t = .7 * base + .3 * q
    out = p.copy()
    for m, b, tt in zip(masks, base, t):
        out[m] *= tt / b
    return out / out.sum()


def main(force=False):
    files = sorted((DATA / 'odds').glob('D1_*.csv'))
    sig = hashlib.sha256(b''.join(f.read_bytes() for f in files) + Path(__file__).read_bytes()).hexdigest()
    try:
        if not force and json.loads(OUT.read_text())['signature'] == sig:
            print('backtest unchanged'); return
    except (OSError, ValueError, KeyError):
        pass
    games = history_games()
    seasons = {}
    for f in files:
        y = int(f.stem.split('_')[1])
        d = pd.read_csv(f, encoding='utf-8-sig')
        seasons[y] = [dict(r, date=pd.Timestamp(r['date']), hg=r['result'][0], ag=r['result'][1])
                      for r in _odds_rows(d, 'hist') if r['result']]
        cur = pd.DataFrame([{'date': r['date'], 'home': r['home'], 'away': r['away'], 'hg': r['hg'], 'ag': r['ag']} for r in seasons[y]])
        games = pd.concat([games, cur], ignore_index=True).drop_duplicates(['date', 'home', 'away'])
    games = games.sort_values('date').reset_index(drop=True)
    names = {'new': 'Neues Quoten-Modell', 'old': 'Alte App (Modell + 30 % Quoten)', 'model': 'Modell ohne Quoten'}
    result = {k: {} for k in names}
    weekly = []
    for y, rows in sorted(seasons.items()):
        df = pd.DataFrame(rows)
        df['week'] = df.date - pd.to_timedelta((df.date.dt.dayofweek - 1) % 7, unit='D')
        pts = {k: [] for k in names}
        for wk, g in df.groupby('week'):
            tm = TeamModel().fit(games, wk)
            wp = {k: 0 for k in names}
            for r in g.to_dict('records'):
                pm = tm.matrix(r['home'], r['away'])
                try:
                    pq = market_matrix(r)[0]
                except ValueError:
                    pq = pm
                for k, p in (('new', pq), ('old', old_app(pm, r)), ('model', pm)):
                    a, b = map(int, best_tip(p)['tip'].split(':'))
                    s = points((a, b), (r['hg'], r['ag'])); pts[k].append(s); wp[k] += s
            weekly.append({'season': y, 'week': str(wk.date()), 'games': len(g), **wp})
        for k in names:
            result[k][str(y)] = {'games': len(pts[k]), 'points': int(sum(pts[k])), 'ppg': round(float(np.mean(pts[k])), 3)}
        print(y, {k: result[k][str(y)]['ppg'] for k in names}, flush=True)
    total = {k: {'games': sum(v['games'] for v in result[k].values()), 'points': sum(v['points'] for v in result[k].values())} for k in names}
    for k in names:
        total[k]['ppg'] = round(total[k]['points'] / total[k]['games'], 3)
    # paired uncertainty of new vs old, by week
    w = pd.DataFrame(weekly)
    diff = (w.new - w.old) / w.games.sum() * len(w)
    se = float(diff.std(ddof=1) / np.sqrt(len(w)))
    OUT.write_text(json.dumps({'signature': sig, 'names': names, 'seasons': result, 'total': total,
                               'new_minus_old_ppg': round(total['new']['ppg'] - total['old']['ppg'], 3),
                               'se_ppg': round(se, 3), 'weekly': weekly}, ensure_ascii=False, indent=1) + '\n')
    print(json.dumps(total, ensure_ascii=False))


if __name__ == '__main__':
    main('--force' in sys.argv)
