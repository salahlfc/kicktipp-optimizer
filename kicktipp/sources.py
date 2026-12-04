"""Data sources: historical results, current season (OpenLigaDB, OpenFootball fallback) and odds (football-data.co.uk)."""
from __future__ import annotations
import io
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
import requests

from .teams import canonical

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
BERLIN = ZoneInfo('Europe/Berlin')
UA = {'User-Agent': 'kicktipp-optimizer (github.com/salahlfc/kicktipp-optimizer)'}
OPENLIGA = 'https://api.openligadb.de/getmatchdata/bl1/{season}'
OPENFOOTBALL = 'https://raw.githubusercontent.com/openfootball/deutschland/master/{y}-{y2}/1-bundesliga.txt'
FD_SEASON = 'https://www.football-data.co.uk/mmz4281/{yy}{yy2}/D1.csv'
FD_FIXTURES = 'https://www.football-data.co.uk/fixtures.csv'


def season_of(ts):
    ts = pd.Timestamp(ts)
    return ts.year if ts.month >= 7 else ts.year - 1


def parse_dates(values):
    """ISO dates (YYYY-MM-DD) stay ISO; everything else is read day-first (football-data style)."""
    v = pd.Series(values).astype(str).str.strip()
    iso = v.str.match(r'^\d{4}-\d{2}-\d{2}$')
    out = pd.Series(pd.NaT, index=v.index, dtype='datetime64[ns]')
    out[iso] = pd.to_datetime(v[iso], format='%Y-%m-%d')
    if (~iso).any():
        out[~iso] = pd.to_datetime(v[~iso], dayfirst=True, format='mixed')
    return out.dt.normalize()


# ---------------------------------------------------------------- history
def history_games():
    frames = []
    for path in sorted((DATA / 'history').glob('D1_*.csv')):
        d = pd.read_csv(path, encoding='utf-8-sig')
        frames.append(pd.DataFrame({'date': parse_dates(d.Date),
                                    'home': d.HomeTeam.map(canonical), 'away': d.AwayTeam.map(canonical),
                                    'hg': d.FTHG.astype(int), 'ag': d.FTAG.astype(int)}))
    return pd.concat(frames, ignore_index=True)


# ---------------------------------------------------------------- current season
def fetch_openligadb(season):
    r = requests.get(OPENLIGA.format(season=season), timeout=(5, 30), headers=UA)
    r.raise_for_status()
    out = []
    for m in r.json():
        res = {x.get('resultTypeID'): (x.get('pointsTeam1'), x.get('pointsTeam2')) for x in m.get('matchResults') or []}
        goals = m.get('goals') or []
        live = res.get(2) or (max(((g.get('scoreTeam1'), g.get('scoreTeam2')) for g in goals), key=lambda s: sum(s)) if goals else None)
        finished = bool(m.get('matchIsFinished'))
        out.append({'id': int(m['matchID']), 'md': int(m['group']['groupOrderID']),
                    'kickoff': pd.Timestamp(m['matchDateTimeUTC']).tz_convert('UTC').isoformat(),
                    'home': canonical(m['team1']['teamName']), 'away': canonical(m['team2']['teamName']),
                    'finished': finished,
                    'hg': res[2][0] if finished and 2 in res else None,
                    'ag': res[2][1] if finished and 2 in res else None,
                    'ht': list(res[1]) if 1 in res else None,
                    'live': list(live) if live and not finished else None})
    if len(out) != 306:
        raise ValueError(f'OpenLigaDB: {len(out)} Spiele statt 306')
    return out


_MONTHS = {m: i for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], 1)}


def parse_openfootball(text, season):
    out, md, day, time = [], None, None, None
    line_re = re.compile(r'^\s+(?:(\d{1,2}:\d{2})\s+)?(\S.*?)\s+v\s+(\S.*?)(?:\s{2,}(\d+)-(\d+)(?:\s*\(.*\))?)?\s*$')
    for line in text.splitlines():
        m = re.match(r'^▪\s*Matchday\s+(\d+)', line)
        if m:
            md = int(m.group(1)); continue
        m = re.match(r'^\s+(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+([A-Z][a-z]{2})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$', line)
        if m:
            month = _MONTHS[m.group(2)]
            year = int(m.group(4)) if m.group(4) else (season if month >= 7 else season + 1)
            day, time = datetime(year, month, int(m.group(3))), None
            continue
        m = line_re.match(line)
        if m and md and day:
            if m.group(1):
                time = m.group(1)
            hh, mm = map(int, (time or '15:30').split(':'))
            ko = pd.Timestamp(day.replace(hour=hh, minute=mm), tz=BERLIN).tz_convert('UTC')
            done = m.group(4) is not None
            out.append({'id': len(out) + 1, 'md': md, 'kickoff': ko.isoformat(),
                        'home': canonical(m.group(2)), 'away': canonical(m.group(3)), 'finished': done,
                        'hg': int(m.group(4)) if done else None, 'ag': int(m.group(5)) if done else None,
                        'ht': None, 'live': None, 'time_known': bool(time)})
    return out


def fetch_openfootball(season):
    r = requests.get(OPENFOOTBALL.format(y=season, y2=str(season + 1)[2:]), timeout=(5, 30), headers=UA)
    r.raise_for_status()
    out = parse_openfootball(r.text, season)
    if len(out) != 306:
        raise ValueError(f'OpenFootball: {len(out)} Spiele statt 306')
    return out


# ---------------------------------------------------------------- odds
def _odds_rows(d: pd.DataFrame, fetched_at: str):
    d = d[d.get('Div', 'D1') == 'D1'] if 'Div' in d else d
    rows = []
    for z in d.to_dict('records'):
        def g(*cols):
            for c in cols:
                v = z.get(c)
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    continue
                if v == v and v > 1:
                    return v
            return None
        h, dr, a = g('AvgH', 'B365H', 'PSH'), g('AvgD', 'B365D', 'PSD'), g('AvgA', 'B365A', 'PSA')
        if not (h and dr and a):
            continue
        try:
            date = parse_dates([z['Date']]).iloc[0].strftime('%Y-%m-%d')
        except (ValueError, TypeError):
            continue
        ah_line = z.get('AHh')
        try:
            ah_line = float(ah_line)
        except (TypeError, ValueError):
            ah_line = None
        rows.append({'date': date, 'time': str(z.get('Time') or ''), 'home': canonical(z['HomeTeam']), 'away': canonical(z['AwayTeam']),
                     'h': h, 'd': dr, 'a': a, 'over': g('Avg>2.5', 'B365>2.5', 'P>2.5'), 'under': g('Avg<2.5', 'B365<2.5', 'P<2.5'),
                     'ah_line': ah_line if ah_line == ah_line else None, 'ah_home': g('AvgAHH', 'B365AHH', 'PAHH'),
                     'ah_away': g('AvgAHA', 'B365AHA', 'PAHA'), 'fetched_at': fetched_at,
                     'result': [int(z['FTHG']), int(z['FTAG'])] if pd.notna(z.get('FTHG')) and pd.notna(z.get('FTAG')) else None})
    return rows


def fetch_odds(season, now):
    """Upcoming odds (fixtures.csv) and this season's pre-match odds (D1.csv). Returns list of odds rows."""
    rows, errors = [], []
    stamp = pd.Timestamp(now).isoformat()
    season_url = FD_SEASON.format(yy=str(season)[2:], yy2=str(season + 1)[2:])
    for url in (FD_FIXTURES, season_url):
        try:
            r = requests.get(url, timeout=(5, 30), headers=UA)
            r.raise_for_status()
            frame = pd.read_csv(io.BytesIO(r.content), encoding='utf-8-sig', on_bad_lines='skip')
            rows += _odds_rows(frame, stamp)
            if url == season_url and len(frame) > 9:  # keep the season file for the running backtest
                (DATA / 'odds' / f'D1_{season}.csv').write_bytes(r.content)
        except Exception as exc:  # noqa: BLE001 - a missing odds file must never stop the tips
            errors.append(f'{url}: {str(exc)[:120]}')
    return rows, errors


def historical_odds():
    rows = []
    for path in sorted((DATA / 'odds').glob('D1_*.csv')):
        rows += _odds_rows(pd.read_csv(path, encoding='utf-8-sig'), 'historisch')
    return rows
