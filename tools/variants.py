"""Compare tip variants on all seasons with odds: 4/2/1 points per game and log score of the exact result."""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from kicktipp.model import TeamModel, market_matrix, best_tip, points, dc_matrix, _DIFF
from kicktipp.sources import DATA, history_games, parse_dates
from kicktipp.teams import canonical


def num(z, k):
    try:
        v = float(z.get(k))
        return v if v == v and v > 1 else None
    except (TypeError, ValueError):
        return None


def rows(path):
    d = pd.read_csv(path, encoding='utf-8-sig')
    out = []
    for z in d.to_dict('records'):
        if pd.isna(z.get('FTHG')):
            continue
        try:
            line = float(z.get('AHh'))
        except (TypeError, ValueError):
            line = None
        base = dict(date=parse_dates([z['Date']]).iloc[0], home=canonical(z['HomeTeam']), away=canonical(z['AwayTeam']),
                    hg=int(z['FTHG']), ag=int(z['FTAG']), ah_line=line)
        base['avg'] = dict(h=num(z, 'AvgH'), d=num(z, 'AvgD'), a=num(z, 'AvgA'), over=num(z, 'Avg>2.5'), under=num(z, 'Avg<2.5'),
                           ah_line=line, ah_home=num(z, 'AvgAHH'), ah_away=num(z, 'AvgAHA'))
        base['ps'] = dict(h=num(z, 'PSH'), d=num(z, 'PSD'), a=num(z, 'PSA'), over=num(z, 'P>2.5'), under=num(z, 'P<2.5'),
                          ah_line=line, ah_home=num(z, 'PAHH'), ah_away=num(z, 'PAHA'))
        if base['avg']['h']:
            out.append(base)
    return out


def draw_adj(p, k):
    q = p.copy(); q[_DIFF == 0] *= k; return q / q.sum()


games = history_games(); allrows = []
for f in sorted((DATA / 'odds').glob('D1_*.csv')):
    r = rows(f); allrows += r
    cur = pd.DataFrame([{k: x[k] for k in ('date', 'home', 'away', 'hg', 'ag')} for x in r])
    games = pd.concat([games, cur], ignore_index=True).drop_duplicates(['date', 'home', 'away'])
games = games.sort_values('date').reset_index(drop=True)
df = pd.DataFrame(allrows)
df['week'] = df.date - pd.to_timedelta((df.date.dt.dayofweek - 1) % 7, unit='D')

V = {}
def add(k, pts, ll):
    V.setdefault(k, ([], []))[0].append(pts); V[k][1].append(ll)

for wk, g in df.groupby('week'):
    tm = TeamModel().fit(games, wk)
    for r in g.to_dict('records'):
        res = (r['hg'], r['ag'])
        pm = tm.matrix(r['home'], r['away'])
        pa = market_matrix(r['avg'])[0]
        try:
            pp = market_matrix(r['ps'])[0]
        except (ValueError, KeyError, TypeError):
            pp = pa
        no_ah = dict(r['avg'], ah_line=None)
        cand = {'jetzt (Avg, 1X2+OU+AH)': pa, 'Pinnacle statt Avg': pp, 'Mittel Avg+Pinnacle': (pa + pp) / 2,
                'ohne Handicap': market_matrix(no_ah)[0],
                'Markt 90 % + Modell 10 %': .9 * pa + .1 * pm, 'Markt 80 % + Modell 20 %': .8 * pa + .2 * pm,
                'Remis +8 %': draw_adj(pa, 1.08), 'Remis -8 %': draw_adj(pa, .92), 'Modell allein': pm}
        for k, p in cand.items():
            a, b = map(int, best_tip(p)['tip'].split(':'))
            add(k, points((a, b), res), float(np.log(max(p[min(res[0], 10), min(res[1], 10)], 1e-9))))
    print(wk.date(), flush=True, end=' ')

base = np.array(V['jetzt (Avg, 1X2+OU+AH)'][0]); bll = np.array(V['jetzt (Avg, 1X2+OU+AH)'][1])
out = {}
for k, (pts, ll) in V.items():
    pts, ll = np.array(pts), np.array(ll)
    d = pts - base
    out[k] = dict(n=len(pts), ppg=round(pts.mean(), 4), diff=round(d.mean(), 4), se=round(d.std(ddof=1) / np.sqrt(len(d)), 4),
                  per_season=round(d.mean() * 306, 1), logscore=round(ll.mean(), 4), ll_diff=round((ll - bll).mean(), 4),
                  ll_se=round((ll - bll).std(ddof=1) / np.sqrt(len(d)), 4))
print()
for k, v in out.items():
    print(f'{k:28s}', v)
json.dump(out, open(ROOT / 'data' / 'variants.json', 'w'), ensure_ascii=False, indent=1)
