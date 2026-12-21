"""KickTipp · Häuser Buli Cup – reads the tips that the GitHub Action stores in tips/ and adds live scores."""
from __future__ import annotations
import base64
import html
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import requests
import streamlit as st

from kicktipp.review import match_review, matchday_summary, pct
from kicktipp.teams import LOGOS, name, canonical

ROOT = Path(__file__).resolve().parent
BERLIN = ZoneInfo('Europe/Berlin')
DAYS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']

ICON = ROOT / 'assets' / 'icon_180.png'
st.set_page_config(page_title='KickTipp', page_icon=str(ICON) if ICON.exists() else '⚽', layout='centered', initial_sidebar_state='collapsed')

CSS = """
<style>
#MainMenu {visibility: visible;} footer {visibility: hidden;}
.block-container {padding-top: 3.6rem; padding-bottom: 3rem; max-width: 640px;}
.kt-head {display:flex; justify-content:space-between; align-items:baseline; margin: .2rem 0 .1rem;}
.kt-title {font-size: 1.55rem; font-weight: 800; letter-spacing: -.02em;}
.kt-sub {opacity: .6; font-size: .85rem;}
.kt-card {border: 1px solid rgba(128,128,128,.28); border-radius: 14px; padding: .7rem .8rem .65rem; margin: .55rem 0;}
.kt-top {display:flex; justify-content:space-between; font-size:.78rem; opacity:.65; margin-bottom:.35rem;}
.kt-row {display:flex; align-items:center; gap:.6rem;}
.kt-teams {flex:1; min-width:0;}
.kt-team {display:flex; align-items:center; gap:.5rem; font-weight:600; font-size:1rem; line-height:1.6rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.kt-team img {width:22px; height:22px; object-fit:contain;}
.kt-crest {width:22px; height:22px; display:inline-flex; align-items:center; justify-content:center; font-size:.7rem; opacity:.6;}
.kt-tip {min-width:68px; text-align:center; border-radius:10px; padding:.25rem .5rem; background: rgba(128,128,128,.14);}
.kt-tip b {display:block; font-size:1.45rem; font-weight:800; letter-spacing:.02em; line-height:1.7rem;}
.kt-tip span {font-size:.66rem; opacity:.6; text-transform:uppercase; letter-spacing:.06em;}
.kt-res {min-width:58px; text-align:center;}
.kt-res b {display:block; font-size:1.45rem; font-weight:800; line-height:1.7rem;}
.kt-res span {font-size:.66rem; opacity:.6; text-transform:uppercase; letter-spacing:.06em;}
.kt-bar {display:flex; height:6px; border-radius:3px; overflow:hidden; margin:.55rem 0 .3rem; gap:2px;}
.kt-bar div {height:100%;}
.kt-b1 {background: currentColor; opacity:.85;} .kt-b2 {background: currentColor; opacity:.35;} .kt-b3 {background: currentColor; opacity:.6;}
.kt-note {font-size:.8rem; opacity:.7; display:flex; justify-content:space-between; gap:.6rem;}
.kt-pts {display:inline-block; min-width:2.1rem; text-align:center; border-radius:8px; padding:.05rem .35rem; font-weight:800; font-size:.85rem; border:1px solid rgba(128,128,128,.4);}
.kt-p4 {background: currentColor;} .kt-p4 i {filter: invert(1); font-style:normal;}
.kt-p0 {opacity:.45;}
.kt-live {font-weight:700; letter-spacing:.04em;}
.kt-tiles {display:grid; grid-template-columns: repeat(4, 1fr); gap:.45rem; margin:.6rem 0;}
.kt-tile {border:1px solid rgba(128,128,128,.28); border-radius:12px; padding:.5rem .3rem; text-align:center;}
.kt-tile b {display:block; font-size:1.35rem; font-weight:800;}
.kt-tile span {font-size:.68rem; opacity:.6;}
.kt-verdict {font-weight:700; margin:.3rem 0 .1rem;}
.kt-lesson {font-size:.88rem; opacity:.8;}
.kt-muted {opacity:.6; font-size:.8rem;}
div[data-testid="stTabs"] button p {font-size: .95rem; font-weight: 600;}
.kt-why {margin-top:.45rem; font-size:.84rem;}
.kt-why summary {cursor:pointer; opacity:.7; list-style:none; font-weight:600;}
.kt-why summary::-webkit-details-marker {display:none;}
.kt-why summary::after {content:' ▾'; opacity:.6;}
.kt-why[open] summary::after {content:' ▴';}
.kt-why ul {margin:.35rem 0 0 1rem; padding:0; opacity:.85; font-size:.84rem; line-height:1.4;}
.kt-why li {margin:.15rem 0; font-size:.84rem;}
.kt-brand {display:flex; align-items:center; gap:.5rem; font-size:.78rem; letter-spacing:.08em; text-transform:uppercase; opacity:.7; margin:-.3rem 0 .2rem;}
.kt-brand img {width:22px; height:22px; border-radius:6px;}
.kt-last {border:1px solid rgba(128,128,128,.28); border-radius:12px; padding:.55rem .75rem; margin:.4rem 0 .6rem; font-size:.86rem;}
.kt-last b {font-size:.95rem;}
</style>
"""


# ------------------------------------------------------------------ data
def _mtime_key():
    files = list((ROOT / 'tips').rglob('*.json')) + [ROOT / 'data' / 'status.json', ROOT / 'data' / 'backtest.json']
    return tuple(sorted((str(f), f.stat().st_mtime) for f in files if f.exists()))


@st.cache_data(show_spinner=False)
def load(_key):
    status = _read(ROOT / 'data' / 'status.json') or {}
    season = status.get('season')
    if season is None:
        seasons = sorted(p.name for p in (ROOT / 'tips').glob('*') if p.is_dir())
        season = int(seasons[-1]) if seasons else None
    index = _read(ROOT / 'tips' / str(season) / 'index.json') if season else None
    mds = {}
    for p in sorted((ROOT / 'tips' / str(season)).glob('md_*.json')) if season else []:
        d = _read(p)
        if d:
            mds[d['matchday']] = d
    return status, index or {'matchdays': []}, mds, _read(ROOT / 'data' / 'backtest.json')


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


@st.cache_data(ttl=60, show_spinner=False)
def live_scores(season):
    """Current scores from OpenLigaDB; empty if unreachable (the stored tips never depend on it)."""
    try:
        r = requests.get(f'https://api.openligadb.de/getmatchdata/bl1/{season}', timeout=(4, 12))
        r.raise_for_status()
    except requests.RequestException:
        return {}
    out = {}
    for m in r.json():
        res = {x.get('resultTypeID'): (x.get('pointsTeam1'), x.get('pointsTeam2')) for x in m.get('matchResults') or []}
        goals = m.get('goals') or []
        score = res.get(2)
        if score is None and goals:
            score = max(((g.get('scoreTeam1') or 0, g.get('scoreTeam2') or 0) for g in goals), key=sum)
        out[(canonical(m['team1']['teamName']), canonical(m['team2']['teamName']))] = {
            'finished': bool(m.get('matchIsFinished')), 'score': list(score) if score else None}
    return out


# ------------------------------------------------------------------ helpers
def kick(m):
    return pd.Timestamp(m['kickoff']).tz_convert(BERLIN) if m.get('kickoff') else None


def when(ts):
    return f'{DAYS[ts.weekday()]} {ts:%d.%m.} · {ts:%H:%M}' if ts is not None else ''


def num(x, d=1):
    return f'{x:.{d}f}'.replace('.', ',')


def crest(team):
    url = LOGOS.get(team)
    if url:
        return f'<img src="{html.escape(url)}" alt="" loading="lazy" referrerpolicy="no-referrer">'
    return f'<span class="kt-crest">{html.escape(name(team)[:3].upper())}</span>'


def team_line(team):
    return f'<div class="kt-team">{crest(team)}<span>{html.escape(name(team))}</span></div>'


def pts_badge(p):
    cls = 'kt-p4' if p == 4 else 'kt-p0' if p == 0 else ''
    return f'<span class="kt-pts {cls}"><i>+{p}</i></span>' if p == 4 else f'<span class="kt-pts {cls}">+{p}</span>'


def state(m, now, live):
    """Merge stored data with live scores: returns (phase, score, points, review)."""
    k = kick(m)
    f = m.get('forecast')
    if m.get('result') is not None:
        return 'done', m['result'], m.get('points'), m.get('review')
    lv = live.get((m['home'], m['away']))
    if k is not None and now >= k and lv and lv.get('score') is not None:
        sc = lv['score']
        if f and 'xg_home' in f:
            p, txt = match_review(f, sc[0], sc[1], m['home'], m['away'])
        else:
            p, txt = None, None
        return ('done' if lv['finished'] else 'live'), sc, p, (txt if lv['finished'] else None)
    if k is not None and now >= k:
        return 'live', None, None, None
    return 'open', None, None, None


@st.cache_data(ttl=120, show_spinner=False)
def fresh_odds():
    """Newest odds straight from football-data (nothing is written to disk)."""
    import io
    from kicktipp.sources import FD_FIXTURES, UA, _odds_rows
    r = requests.get(FD_FIXTURES, timeout=(5, 30), headers=UA)
    r.raise_for_status()
    frame = pd.read_csv(io.BytesIO(r.content), encoding='utf-8-sig', on_bad_lines='skip')
    return _odds_rows(frame, pd.Timestamp.now(tz='UTC').isoformat())


def recompute(ms, now):
    """Recompute open games from the newest odds. Returns {(home, away): forecast}."""
    from kicktipp.model import market_matrix
    from kicktipp.update import forecast
    rows = {(r['home'], r['away']): r for r in fresh_odds()}
    out = {}
    for m in ms:
        k = kick(m)
        r = rows.get((m['home'], m['away']))
        if r is None or k is None or k <= now:
            continue
        try:
            p, _ = market_matrix(r)
        except (ValueError, KeyError):
            continue
        out[(m['home'], m['away'])] = forecast(m['home'], m['away'], type('M', (), {'matrix': lambda self, h, a: p})(), r)
    return out


def why(f, home, away):
    """Short 'warum dieser Tipp' list from the stored forecast."""
    if f.get('p_home') is None:
        src = f.get('source') or 'unbekannt'
        return f'<li>Tipp aus {html.escape(src)}, ohne gespeicherte Wahrscheinlichkeiten.</li>'
    h, a = name(home), name(away)
    tip = f['tip']; x, y = map(int, tip.split(':'))
    items = [f'Erwartete Tore: {h} {num(f["xg_home"])} – {num(f["xg_away"])} {a}.']
    ph, pd_, pa = f['p_home'], f['p_draw'], f['p_away']
    if x == y:
        items.append(f'Remis, weil keiner klar vorn ist ({pct(ph)} / {pct(pd_)} / {pct(pa)}) '
                     f'und {tip} das wahrscheinlichste Remis ist.')
    else:
        w, pw = (h, ph) if x > y else (a, pa)
        items.append(f'{w} gewinnt mit {pct(pw)}. Bei 4/2/1 bringt schon der richtige Sieger Punkte, '
                     f'{tip} holt im Schnitt die meisten.')
    if f.get('dist'):
        p0, p1, p2, p4 = f['dist']
        items.append(f'Chance auf Punkte: {pct(1 - p0)} · 2+ Punkte: {pct(p2 + p4)} · exakt: {pct(p4)}.')
    alts = [al for al in (f.get('alternatives') or []) if al['tip'] != tip][:2]
    if alts:
        close = ', '.join(f'{al["tip"]} ({num(al["ep"], 2)})' for al in alts)
        items.append(f'Knapp dahinter: {close} gegen {num(f["ep"], 2)} für {tip}.')
    if f.get('source') and f['source'] != 'Quoten':
        items.append(f'Noch keine Quoten: Tipp aus dem eigenen Modell ({html.escape(f["source"])}).')
    return ''.join(f'<li>{i}</li>' for i in items)


def card(m, now, live):
    f = m.get('forecast') or {}
    phase, score, p, review = state(m, now, live)
    tip = f.get('tip', '–')
    right = ''
    if phase == 'done' and score:
        right = f'<div class="kt-res"><b>{score[0]}:{score[1]}</b><span>Ergebnis</span></div>'
    elif phase == 'live' and score:
        right = f'<div class="kt-res"><b>{score[0]}:{score[1]}</b><span class="kt-live">LIVE</span></div>'
    top_right = ''
    if p is not None:
        top_right = pts_badge(p) if phase == 'done' else f'aktuell +{p}'
    elif phase == 'live':
        top_right = '<span class="kt-live">LIVE</span>'
    elif f.get('ep') is not None:
        top_right = f'{num(f["ep"], 2)} P. erwartet'
    bar = ''
    if f.get('p_home') is not None:
        a, b, c = (round(100 * f[x]) for x in ('p_home', 'p_draw', 'p_away'))
        bar = (f'<div class="kt-bar"><div class="kt-b1" style="width:{a}%"></div><div class="kt-b2" style="width:{b}%"></div>'
               f'<div class="kt-b3" style="width:{c}%"></div></div>'
               f'<div class="kt-note"><span>{html.escape(review or f.get("text", ""))}</span><span style="white-space:nowrap">{a} · {b} · {c} %</span></div>')
    elif review:
        bar = f'<div class="kt-note" style="margin-top:.4rem"><span>{html.escape(review)}</span></div>'
    src = f.get('source')
    src = ' · <b>vorläufig</b>, noch keine Quoten' if src and src != 'Quoten' and phase == 'open' else (f' · {src}' if src and src != 'Quoten' else '')
    return (f'<div class="kt-card"><div class="kt-top"><span>{when(kick(m))}{src}</span><span>{top_right}</span></div>'
            f'<div class="kt-row"><div class="kt-teams">{team_line(m["home"])}{team_line(m["away"])}</div>'
            f'<div class="kt-tip"><b>{html.escape(tip)}</b><span>Tipp</span></div>{right}</div>{bar}'
            f'<details class="kt-why"><summary>Warum dieser Tipp?</summary><ul>{why(f, m["home"], m["away"])}</ul></details></div>')


def pick_matchdays(mds, now):
    """Tipps tab: running matchday, else the next one with open games. Review: latest with results."""
    tip_md, review_md = None, None
    for md in sorted(mds):
        ms = [m for m in mds[md]['matches'] if m.get('forecast')]
        if not ms:
            continue
        open_or_live = [m for m in ms if m.get('result') is None]
        if open_or_live and tip_md is None:
            tip_md = md
        if any(m.get('result') is not None for m in ms) or any(kick(m) and kick(m) <= now for m in ms):
            review_md = md
    return tip_md, review_md


# ------------------------------------------------------------------ pages
def page_tips(mds, md, status, now, live):
    if md is None:
        st.info('Noch keine Tipps. Das nächste automatische Update rechnet sie aus.')
        return
    ms = sorted(mds[md]['matches'], key=lambda m: (m.get('kickoff') or '', m['home']))
    ms = [m for m in ms if m.get('forecast')]
    ep = sum(m['forecast'].get('ep') or 0 for m in ms)
    first = kick(ms[0])
    odds = sum(1 for m in ms if m['forecast'].get('source') == 'Quoten')
    st.html(f'<div class="kt-head"><span class="kt-title">{md}. Spieltag</span>'
            f'<span class="kt-sub">{num(ep)} Punkte erwartet</span></div>'
            f'<div class="kt-sub">ab {when(first)} · Quoten für {odds}/{len(ms)} Spiele</div>')
    # running games first, then by kickoff
    order = {'live': 0, 'open': 1, 'done': 2}
    ms.sort(key=lambda m: (order[state(m, now, live)[0]], m.get('kickoff') or ''))
    if st.button('Jetzt neu rechnen', use_container_width=True):
        with st.spinner('Hole die neuesten Quoten …'):
            try:
                tips = recompute(ms, now)
                old = {(m['home'], m['away']): m['forecast'].get('tip') for m in ms}
                changed = [f'{name(h)}–{name(a)} jetzt {f["tip"]}' for (h, a), f in tips.items() if f['tip'] != old.get((h, a))]
                st.session_state['fresh'] = {'md': md, 'tips': tips, 'at': pd.Timestamp.now(tz=BERLIN), 'changed': changed}
                st.rerun(scope='fragment')
            except Exception:  # noqa: BLE001
                st.warning('Quoten gerade nicht erreichbar. Die gespeicherten Tipps gelten weiter.')
    fresh = st.session_state.get('fresh') or {}
    if fresh.get('md') == md:
        shown = []
        for m in ms:
            f = fresh['tips'].get((m['home'], m['away']))
            shown.append(dict(m, forecast=f) if f and state(m, now, live)[0] == 'open' else m)
        ms = shown
    if fresh.get('md') == md:
        t = fresh['at']
        msg = 'Geändert: ' + ', '.join(fresh['changed']) + '.' if fresh['changed'] else 'Keine Änderung, die Tipps bleiben.'
        st.caption(f'Neu gerechnet um {t:%H:%M}. {msg}')
    st.html(''.join(card(m, now, live) for m in ms))
    upd = max((m['forecast'].get('updated_at') or '' for m in ms), default='')
    run = status.get('run_at')
    if run:
        t = pd.Timestamp(run).tz_convert(BERLIN)
        st.caption(f'Zuletzt geprüft {DAYS[t.weekday()]} {t:%d.%m. %H:%M}. Tipps werden bis kurz vor Anpfiff '
                   'aktualisiert und dann eingefroren.')


def page_review(mds, md, now, live):
    done = [k for k in sorted(mds) if any(m.get('forecast') for m in mds[k]['matches'])
            and any(m.get('result') is not None or (kick(m) and kick(m) <= now) for m in mds[k]['matches'])]
    if not done:
        st.info('Noch kein Spieltag mit Ergebnissen.')
        return
    md = st.selectbox('Spieltag', done[::-1], index=0, format_func=lambda x: f'{x}. Spieltag', label_visibility='collapsed')
    doc = mds[md]
    ms = sorted([m for m in doc['matches'] if m.get('forecast')], key=lambda m: m.get('kickoff') or '')
    # live-merge for running matchdays
    merged = []
    for m in ms:
        phase, sc, p, rv = state(m, now, live)
        merged.append(dict(m, points=p if phase == 'done' else None, review=rv or m.get('review'), result=sc if phase == 'done' else None))
    s = doc.get('summary') if doc.get('legacy') else matchday_summary(merged)
    if s:
        exp = '–' if s.get('expected') is None else num(s['expected'])
        st.html(f'<div class="kt-tiles"><div class="kt-tile"><b>{s["points"]}</b><span>Punkte</span></div>'
                f'<div class="kt-tile"><b>{exp}</b><span>erwartet</span></div>'
                f'<div class="kt-tile"><b>{s["tendencies"]}/{s["evaluated"]}</b><span>Sieger richtig</span></div>'
                f'<div class="kt-tile"><b>{s["exact"]}</b><span>exakt</span></div></div>'
                f'<div class="kt-verdict">{html.escape(s["verdict"])}</div>'
                + (f'<div class="kt-lesson">{html.escape(s["lesson"])}</div>' if s.get('lesson') else ''))
    if doc.get('note'):
        st.caption(doc['note'])
    st.html(''.join(card(m, now, live) for m in ms))


def md_summary(doc, now, live):
    ms = [m for m in doc['matches'] if m.get('forecast')]
    merged = []
    for m in ms:
        phase, sc, p, rv = state(m, now, live)
        merged.append(dict(m, points=p if phase == 'done' else None, review=rv or m.get('review'),
                           result=sc if phase == 'done' else None))
    return doc.get('summary') if doc.get('legacy') else matchday_summary(merged)


def last_teaser(mds, md, now, live):
    s = md_summary(mds[md], now, live)
    if not s:
        return
    exp = '' if s.get('expected') is None else f' (erwartet {num(s["expected"])})'
    lesson = f'<div style="opacity:.75;margin-top:.25rem">{html.escape(s["lesson"])}</div>' if s.get('lesson') else ''
    st.html(f'<div class="kt-last"><b>{md}. Spieltag: {s["points"]} Punkte{exp} · {html.escape(s["verdict"])}</b>{lesson}'
            f'<div style="opacity:.5;margin-top:.25rem;font-size:.78rem">Alle Spiele im Rückblick</div></div>')


def page_season(index, mds):
    rows = []
    for i in index.get('matchdays', []):
        s = i.get('summary')
        if s and s.get('evaluated'):
            rows.append({'Spieltag': i['md'], 'Punkte': s['points'], 'Erwartet': s.get('expected'),
                         'Spiele': s['evaluated'], 'Status': s.get('verdict')})
    if not rows:
        st.info('Noch keine ausgewerteten Spieltage.')
        return
    df = pd.DataFrame(rows)
    tot, exp = int(df.Punkte.sum()), df.Erwartet.dropna().sum()
    st.html(f'<div class="kt-tiles" style="grid-template-columns:repeat(3,1fr)">'
            f'<div class="kt-tile"><b>{tot}</b><span>Punkte</span></div>'
            f'<div class="kt-tile"><b>{len(df)}</b><span>Spieltage</span></div>'
            f'<div class="kt-tile"><b>{num(tot / df.Spiele.sum(), 2)}</b><span>pro Spiel</span></div></div>'
            f'<div class="kt-lesson">{html.escape(index.get("season_lesson") or "")}</div>')
    long = df.melt(id_vars='Spieltag', value_vars=['Punkte', 'Erwartet']).dropna()
    chart = alt.Chart(long).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X('Spieltag:O', title=None, axis=alt.Axis(labelAngle=0)),
        xOffset='variable:N',
        y=alt.Y('value:Q', title=None),
        color=alt.Color('variable:N', scale=alt.Scale(domain=['Punkte', 'Erwartet'], range=['#8a8a8a', '#d0d0d0']),
                        legend=alt.Legend(title=None, orient='top')),
        tooltip=['Spieltag', 'variable', 'value']).properties(height=220)
    st.altair_chart(chart, use_container_width=True)
    show = df.assign(Erwartet=df.Erwartet.map(lambda v: '–' if pd.isna(v) else num(v)))
    st.dataframe(show.sort_values('Spieltag', ascending=False), hide_index=True, use_container_width=True)
    st.caption('Spieltage ohne gespeicherte Tipps (vor dem neuen Speicher verloren) fehlen hier.')


def page_info(status, bt):
    st.markdown('#### So entsteht der Tipp')
    st.markdown(
        '1. **Wettquoten** (Durchschnitt vieler Buchmacher) für Sieg/Remis/Niederlage, über/unter 2,5 Tore und Handicap.\n'
        '2. Daraus wird für jedes Ergebnis eine Wahrscheinlichkeit berechnet.\n'
        '3. Getippt wird das Ergebnis mit den **meisten erwarteten Punkten** nach 4/2/1 – '
        'deshalb oft 2:1 statt 3:0, auch bei klaren Favoriten.\n\n'
        'Quoten enthalten schon Verletzungen, Aufstellungen, Form und Belastung – schneller und genauer, '
        'als ein eigenes Modell das kann. Gibt es noch keine Quoten, tippt ein Modell aus den Ergebnissen der letzten drei Jahre.')
    if bt:
        st.markdown(f"#### Getestet: {len(bt['seasons']['new'])} Saisons, " + f"{bt['total']['new']['games']:,}".replace(',', '.') + " Spiele")
        t = bt['total']
        short = {'new': 'Neu', 'old': 'Alte App', 'model': 'Ohne Quoten'}
        df = pd.DataFrame([{'Verfahren': short[k], 'Punkte pro Spiel': t[k]['ppg']} for k in ('new', 'old', 'model')])
        ch = alt.Chart(df).mark_bar(cornerRadiusEnd=3).encode(
            y=alt.Y('Verfahren:N', sort=None, title=None), x=alt.X('Punkte pro Spiel:Q', title=None, scale=alt.Scale(domain=[0, 1.05])),
            color=alt.condition(alt.datum.Verfahren == 'Neu', alt.value('#8a8a8a'), alt.value('#d0d0d0')),
            tooltip=['Verfahren', 'Punkte pro Spiel']).properties(height=130)
        text = ch.mark_text(align='left', dx=4).encode(text=alt.Text('Punkte pro Spiel:Q', format='.2f'), color=alt.value('#8a8a8a'))
        st.altair_chart(ch + text, use_container_width=True)
        gain = bt['new_minus_old_ppg'] * 306
        st.caption(f'Jede Woche nur mit dem Wissen vor dem Spiel getippt. Das neue Verfahren holt etwa '
                   f'{round(gain)} Punkte pro Saison mehr als die alte App (± {round(bt["se_ppg"] * 306)}).')
    st.markdown('#### Wann aktualisiert wird')
    st.markdown('Automatisch jeden Morgen und an Spieltagen mehrmals vor den Anstoßzeiten. '
                'Bei Anpfiff wird der Tipp eingefroren und danach fair bewertet. Dein Mac muss dafür nicht laufen.')
    st.markdown('#### Lesen')
    st.markdown('**Balken:** Chance Heimsieg · Remis · Auswärtssieg.  \n'
                '**Erwartete Punkte:** Durchschnitt, den der Tipp auf lange Sicht bringt.  \n'
                '**Rückblick:** Liegen die Punkte im Rahmen der Erwartung, bleibt das Modell, wie es ist.')
    st.markdown('#### Aufs iPhone')
    st.markdown('In Safari öffnen → Teilen → „Zum Home-Bildschirm“. Hell/Dunkel: Menü ⋮ oben rechts → Settings.')
    if status.get('run_at'):
        t = pd.Timestamp(status['run_at']).tz_convert(BERLIN)
        errs = status.get('errors') or []
        st.caption(f'Letztes Update {t:%d.%m. %H:%M} · Spielplan: {status.get("schedule")} · '
                   f'Quoten für {status.get("odds_for_open_games", 0)} offene Spiele'
                   + (f' · {len(errs)} Quelle(n) nicht erreichbar' if errs else ''))
    st.caption('Daten: [OpenLigaDB](https://www.openligadb.de) · [football-data.co.uk](https://www.football-data.co.uk) · '
               '[OpenFootball](https://github.com/openfootball/deutschland)')


# ------------------------------------------------------------------ main
st.html(CSS)
status, index, mds, bt = load(_mtime_key())
season = status.get('season') or (max(mds) if mds else None)

_ico = ROOT / 'assets' / 'icon_64.png'
_img = f'<img src="data:image/png;base64,{base64.b64encode(_ico.read_bytes()).decode()}">' if _ico.exists() else ''
st.html(f'<div class="kt-brand">{_img}<span>KickTipp · Häuser Buli Cup</span></div>')
tab_tips, tab_review, tab_season, tab_info = st.tabs(['Tipps', 'Rückblick', 'Saison', 'Info'])


def _now_live():
    now = pd.Timestamp.now(tz=BERLIN)
    tip_md, review_md = pick_matchdays(mds, now)
    started = any(kick(m) and kick(m) <= now and m.get('result') is None
                  for d in mds.values() for m in d['matches'] if m.get('forecast'))
    live = live_scores(season) if started else {}
    return now, tip_md, review_md, live


@st.fragment(run_every=60)
def tips_part():
    now, tip_md, review_md, live = _now_live()
    if review_md is not None and review_md != tip_md:
        last_teaser(mds, review_md, now, live)
    page_tips(mds, tip_md, status, now, live)


@st.fragment(run_every=60)
def review_part():
    now, _, review_md, live = _now_live()
    page_review(mds, review_md, now, live)


with tab_tips:
    tips_part()
with tab_review:
    review_part()
with tab_season:
    page_season(index, mds)
with tab_info:
    page_info(status, bt)
