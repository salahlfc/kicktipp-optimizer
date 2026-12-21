"""One update run: fetch data, (re)compute open tips, freeze tips at kickoff, score finished games.

Run by .github/workflows/update.yml several times a day; results are committed to tips/<season>/.
    python -m kicktipp.update            # normal run
    python -m kicktipp.update --offline  # use cached data only
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd

from .model import TeamModel, market_matrix, best_tip, outcome_probs, expected_goals
from .review import pre_text, match_review, matchday_summary, season_lesson
from .teams import name as team_name
from .sources import (DATA, ROOT, BERLIN, season_of, history_games, fetch_openligadb, fetch_openfootball, fetch_odds)

TIPS = ROOT / 'tips'
HORIZON = pd.Timedelta(days=10)


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=1, sort_keys=False) + '\n'
    if not path.exists() or path.read_text(encoding='utf-8') != text:
        path.write_text(text, encoding='utf-8')


def schedule(season, offline, status):
    cache = DATA / f'season_{season}.json'
    if not offline:
        for name, fetch in (('OpenLigaDB', fetch_openligadb), ('OpenFootball', fetch_openfootball)):
            try:
                rows = fetch(season)
                old = {(m['home'], m['away']): m for m in _read(cache, [])}
                for m in rows:  # a fallback source must never erase a known result
                    o = old.get((m['home'], m['away']))
                    if o and o.get('finished') and not m['finished']:
                        m.update(finished=True, hg=o['hg'], ag=o['ag'])
                _write(cache, rows)
                status['schedule'] = name
                return rows
            except Exception as exc:  # noqa: BLE001
                status['errors'].append(f'{name}: {str(exc)[:160]}')
    status['schedule'] = 'Cache'
    return _read(cache, [])


def forecast(home, away, model, odds):
    f = {'source': 'Modell', 'odds': None}
    p_model = model.matrix(home, away)
    p = p_model
    if odds:
        try:
            p, info = market_matrix(odds)
            f.update(source='Quoten', odds={k: odds.get(k) for k in ('h', 'd', 'a', 'over', 'under', 'ah_line')},
                     odds_fetched=odds.get('fetched_at'))
        except (ValueError, KeyError):
            p = p_model
    bt = best_tip(p)
    ph, pd_, pa = outcome_probs(p); xh, xa = expected_goals(p)
    a, b = map(int, bt['tip'].split(':'))
    f.update(tip=bt['tip'], ep=round(bt['ep'], 3), dist=[round(x, 4) for x in bt['dist']],
             alternatives=bt['alternatives'], p_home=round(ph, 4), p_draw=round(pd_, 4), p_away=round(pa, 4),
             p_exact=round(float(p[a, b]), 4), xg_home=round(xh, 2), xg_away=round(xa, 2),
             model_tip=best_tip(p_model)['tip'])
    f['text'] = pre_text(f, home, away)
    return f


def _same(a, b):
    keys = ('tip', 'source', 'p_home', 'p_draw', 'p_away', 'xg_home', 'xg_away')
    return a and b and all(a.get(k) == b.get(k) for k in keys)


def notify(changes):
    """Push a message via ntfy.sh (free, no account). The topic name is the only 'password'."""
    import requests
    topic = (ROOT / 'notify_topic.txt').read_text().strip() if (ROOT / 'notify_topic.txt').exists() else ''
    if not topic or not changes:
        return
    body = '\n'.join(changes)
    try:
        requests.post(f'https://ntfy.sh/{topic}', data=body.encode('utf-8'), timeout=15,
                      headers={'Title': 'KickTipp: Tipp geändert'.encode('utf-8'), 'Tags': 'soccer', 'Click': 'https://salahlfc-kicktipp.streamlit.app/'})
    except Exception as exc:  # noqa: BLE001 - never fail a run because of a push
        print('notify failed:', exc)


def run(now=None, offline=False):
    now = pd.Timestamp(now or pd.Timestamp.now(tz='UTC')).tz_convert('UTC')
    season = season_of(now.tz_convert(BERLIN))
    status = {'run_at': now.isoformat(), 'errors': [], 'season': season}
    matches = schedule(season, offline, status)
    if not matches:
        raise SystemExit('Kein Spielplan verfügbar.')

    # odds: remember the latest quote fetched before each kickoff, keyed by pairing (unique per season)
    odds_cache = DATA / f'odds_{season}.json'
    odds = _read(odds_cache, {})
    if not offline:
        rows, errs = fetch_odds(season, now)
        status['errors'] += errs
        ko = {f"{m['home']}|{m['away']}": pd.Timestamp(m['kickoff']) for m in matches}
        for r in rows:
            key = f"{r['home']}|{r['away']}"
            if key in ko and ko[key] > now:  # only quotes that exist before kickoff
                odds[key] = r
        _write(odds_cache, odds)
    status['odds_for_open_games'] = sum(1 for m in matches if f"{m['home']}|{m['away']}" in odds and pd.Timestamp(m['kickoff']) > now)

    # team model on everything finished before now
    hist = history_games()
    cur = pd.DataFrame([{'date': pd.Timestamp(m['kickoff']).tz_convert(BERLIN).tz_localize(None).normalize(),
                         'home': m['home'], 'away': m['away'], 'hg': m['hg'], 'ag': m['ag']}
                        for m in matches if m['finished'] and m['hg'] is not None])
    games = pd.concat([hist, cur], ignore_index=True).drop_duplicates(['date', 'home', 'away'], keep='last')
    model = TeamModel().fit(games, now.tz_convert(BERLIN).tz_localize(None).normalize() + pd.Timedelta(days=1))

    folder = TIPS / str(season)
    by_md = {}
    for m in matches:
        by_md.setdefault(m['md'], []).append(m)
    index = []
    changes = []
    for md in sorted(by_md):
        path = folder / f'md_{md:02d}.json'
        doc = _read(path, {'season': season, 'matchday': md, 'matches': []})
        known = {(x['home'], x['away']): x for x in doc['matches']}
        out = []
        for m in sorted(by_md[md], key=lambda x: (x['kickoff'], x['home'])):
            rec = known.get((m['home'], m['away']), {'home': m['home'], 'away': m['away']})
            kick = pd.Timestamp(m['kickoff'])
            rec.update(id=m['id'], kickoff=m['kickoff'])
            if now < kick <= now + HORIZON and not doc.get('legacy'):
                f = forecast(m['home'], m['away'], model, odds.get(f"{m['home']}|{m['away']}"))
                old = rec.get('forecast')
                if old and old.get('tip') and old['tip'] != f['tip']:
                    why_ = ' (jetzt mit Quoten)' if old.get('source') != 'Quoten' and f['source'] == 'Quoten' else ''
                    changes.append(f"{team_name(m['home'])} – {team_name(m['away'])}: {old['tip']} → {f['tip']}{why_}")
                if _same(rec.get('forecast'), f):
                    f['updated_at'] = rec['forecast'].get('updated_at', now.isoformat())
                else:
                    f['updated_at'] = now.isoformat()
                rec['forecast'] = f
            rec['frozen'] = kick <= now and bool(rec.get('forecast'))
            if m['finished'] and m['hg'] is not None:
                rec['result'] = [m['hg'], m['ag']]
                if rec.get('forecast') and 'xg_home' in rec['forecast']:
                    rec['points'], rec['review'] = match_review(rec['forecast'], m['hg'], m['ag'], m['home'], m['away'])
                elif rec.get('forecast'):
                    from .review import _points
                    rec['points'] = _points(tuple(map(int, rec['forecast']['tip'].split(':'))), (m['hg'], m['ag']))
            out.append(rec)
        doc['matches'] = out
        if not doc.get('legacy'):
            doc['summary'] = matchday_summary(out)
        if any(r.get('forecast') for r in out) or path.exists():
            _write(path, doc)
        index.append({'md': md, 'first_kickoff': min(x['kickoff'] for x in by_md[md]),
                      'last_kickoff': max(x['kickoff'] for x in by_md[md]),
                      'tips': sum(1 for r in out if r.get('forecast')),
                      'finished': sum(1 for x in by_md[md] if x['finished']),
                      'summary': doc.get('summary')})
    complete = [i['summary'] for i in index if i['summary'] and i['summary'].get('expected') is not None
                and i['summary']['verdict'] != 'Läuft noch']
    _write(folder / 'index.json', {'season': season, 'matchdays': index, 'season_lesson': season_lesson(complete)})
    _write(DATA / 'status.json', status)
    if not offline:
        notify(changes)
    status['tip_changes'] = changes
    return status


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--now')
    ap.add_argument('--test-push', action='store_true')
    a = ap.parse_args()
    if a.test_push:
        notify(['Test: So sieht eine Benachrichtigung aus.'])
        sys.exit(0)
    st = run(a.now, a.offline)
    print(json.dumps(st, ensure_ascii=False, indent=1))
    sys.exit(0)
