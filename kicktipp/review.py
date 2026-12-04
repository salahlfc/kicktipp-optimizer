"""Short German texts: why a tip, why it came out like that, what the model learns."""
from __future__ import annotations
import math
from .teams import name


def pct(x):
    return f'{round(100 * x)} %'


def _fav(f, home, away):
    ph, pd_, pa = f['p_home'], f['p_draw'], f['p_away']
    if ph >= pa:
        return home, ph, away, pa
    return away, pa, home, ph


def pre_text(f, home, away):
    fav, pf, und, pu = _fav(f, home, away)
    xh, xa = f['xg_home'], f['xg_away']
    tot = xh + xa
    if pf >= .62:
        s = f'{name(fav)} klarer Favorit ({pct(pf)}).'
    elif pf >= .45:
        s = f'{name(fav)} leicht vorn ({pct(pf)}).'
    else:
        s = f'Offenes Spiel: {pct(f["p_home"])} / {pct(f["p_draw"])} / {pct(f["p_away"])}.'
    if tot >= 3.3:
        s += ' Viele Tore erwartet.'
    elif tot <= 2.3:
        s += ' Wenig Tore erwartet.'
    return s


def match_review(f, hg, ag, home, away):
    a, b = map(int, f['tip'].split(':'))
    pts = _points((a, b), (hg, ag))
    xh, xa = f['xg_home'], f['xg_away']
    goals, xtot = hg + ag, xh + xa
    winner = home if hg > ag else away if ag > hg else None
    if pts == 4:
        s = 'Volltreffer.'
    elif pts == 2:
        s = 'Sieger und Tordifferenz richtig.' if winner else 'Remis richtig getippt.'
    elif pts == 1:
        margin, tipped = abs(hg - ag), abs(a - b)
        s = f'Sieger richtig, {name(winner)} gewann {"deutlicher" if margin > tipped else "knapper"} als getippt.'
    else:
        p_res = f['p_home'] if hg > ag else f['p_away'] if ag > hg else f['p_draw']
        if winner is None:
            s = f'Remis – dafür sprachen nur {pct(f["p_draw"])}.'
        elif p_res < .3:
            s = f'Überraschung: {name(winner)} gewann, nur {pct(p_res)} Chance.'
        elif a == b:
            s = f'{name(winner)} setzte sich durch ({pct(p_res)}), getippt war Remis.'
        else:
            s = f'Falscher Sieger: {name(winner)} gewann ({pct(p_res)} Chance).'
    if goals >= xtot + 2.5:
        s += f' {goals} Tore statt der erwarteten {xtot:.1f}.'
    elif goals <= xtot - 2 and goals <= 1:
        s += f' Nur {goals} {"Tor" if goals == 1 else "Tore"}, erwartet waren {xtot:.1f}.'
    return pts, s


def _points(t, r):
    (a, b), (x, y) = t, r
    if (a, b) == (x, y):
        return 4
    if a - b == x - y:
        return 2
    if (a > b) == (x > y) and (a < b) == (x < y):
        return 1
    return 0


def _ep_sd(f):
    d = f['dist']  # P(0), P(1), P(2), P(4)
    vals = [0, 1, 2, 4]
    m = sum(v * p for v, p in zip(vals, d))
    return m, sum(p * (v - m) ** 2 for v, p in zip(vals, d))


def matchday_summary(matches):
    """matches: list of dicts with 'forecast', 'points' (None if unfinished), 'review'."""
    done = [m for m in matches if m.get('points') is not None and m.get('forecast')]
    n = len(done)
    if not n:
        return None
    pts = sum(m['points'] for m in done)
    ep, var = 0.0, 0.0
    for m in done:
        e, v = _ep_sd(m['forecast']); ep += e; var += v
    sd = math.sqrt(var) or 1
    z = (pts - ep) / sd
    tend = sum(1 for m in done if m['points'] >= 1)
    exact = sum(1 for m in done if m['points'] == 4)
    upsets = [m for m in done if m['points'] == 0 and 'Überraschung' in (m.get('review') or '')]
    draws = [m for m in done if m['points'] == 0 and (m.get('review') or '').startswith('Remis')]
    if z >= 1:
        verdict, lesson = 'Über Erwartung', 'Starker Spieltag. Gute Tage sind aber genauso Zufall wie schlechte: Das Modell bleibt, wie es ist.'
    elif z > -1:
        verdict, lesson = 'Im Rahmen', 'Normale Schwankung. Kein Grund, am Modell etwas zu ändern.'
    else:
        verdict = 'Unter Erwartung' if z > -2 else 'Deutlich unter Erwartung'
        why = []
        if upsets:
            why.append(f'{len(upsets)} Überraschung{"en" if len(upsets) > 1 else ""}')
        if draws:
            why.append(f'{len(draws)} unerwartete{"s" if len(draws) == 1 else ""} Remis')
        cause = ' und '.join(why) if why else 'viele knappe Fehltipps'
        lesson = (f'Hauptgrund: {cause}. Solche Spiele kann niemand sicher vorhersagen. '
                  'Geändert wird erst, wenn die Saison insgesamt klar unter Erwartung liegt (siehe Saison).')
    complete = n == len([m for m in matches if m.get('forecast')])
    return {'evaluated': n, 'points': pts, 'expected': round(ep, 2), 'sd': round(sd, 2), 'z': round(z, 2),
            'tendencies': tend, 'exact': exact, 'verdict': verdict if complete else 'Läuft noch', 'lesson': lesson if complete else None}


def season_lesson(rows):
    """rows: matchday summaries (complete ones). Returns verdict text on whether the model needs changes."""
    rows = [r for r in rows if r]
    if len(rows) < 3:
        return 'Noch zu wenige Spieltage für ein Urteil über das Modell.'
    pts = sum(r['points'] for r in rows); ep = sum(r['expected'] for r in rows)
    sd = math.sqrt(sum(r['sd'] ** 2 for r in rows))
    z = (pts - ep) / sd
    if z <= -2:
        return f'Achtung: {pts} statt {ep:.0f} erwarteter Punkte. Das ist mehr als Pech – das Modell wird überprüft.'
    if z < -1:
        return f'{pts} statt {ep:.0f} erwarteter Punkte: etwas unter Erwartung, aber noch im Bereich von Pech.'
    if z > 1:
        return f'{pts} statt {ep:.0f} erwarteter Punkte: besser als erwartet.'
    return f'{pts} Punkte bei {ep:.0f} erwarteten: das Modell liefert, was es verspricht.'
