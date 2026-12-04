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
    if tot >= 3.5:
        s += ' Viele Tore erwartet.'
    elif tot <= 2.5:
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
    if z >= 1:
        verdict = 'Über Erwartung'
    elif z > -1:
        verdict = 'Im Rahmen'
    else:
        verdict = 'Unter Erwartung' if z > -2 else 'Deutlich unter Erwartung'
    lesson = _lesson(done, z)
    complete = n == len([m for m in matches if m.get('forecast')])
    return {'evaluated': n, 'points': pts, 'expected': round(ep, 2), 'sd': round(sd, 2), 'z': round(z, 2),
            'tendencies': tend, 'exact': exact, 'verdict': verdict if complete else 'Läuft noch', 'lesson': lesson if complete else None}


def _lesson(done, z):
    """Two short sentences: what stood out, and what the model takes from it."""
    seen = []
    res = [m for m in done if m.get('result') and m['forecast'].get('p_home') is not None]
    if res:
        goals = sum(m['result'][0] + m['result'][1] for m in res)
        xg = sum(m['forecast']['xg_home'] + m['forecast']['xg_away'] for m in res)
        draws = sum(1 for m in res if m['result'][0] == m['result'][1])
        xdraws = sum(m['forecast']['p_draw'] for m in res)
        fav_fail = [m for m in res if max(m['forecast']['p_home'], m['forecast']['p_away']) >= .55
                    and not ((m['result'][0] > m['result'][1]) if m['forecast']['p_home'] > m['forecast']['p_away']
                             else (m['result'][1] > m['result'][0]))]
        if goals >= xg + 4:
            seen.append(f'deutlich mehr Tore als erwartet ({goals} statt {xg:.0f})')
        elif goals <= xg - 4:
            seen.append(f'deutlich weniger Tore als erwartet ({goals} statt {xg:.0f})')
        if draws >= xdraws + 2:
            seen.append(f'{draws} Remis, erwartet waren etwa {xdraws:.0f}')
        if len(fav_fail) >= 2:
            seen.append(f'{len(fav_fail)} Favoriten haben nicht gewonnen')
        elif len(fav_fail) == 1:
            seen.append('ein Favorit hat nicht gewonnen')
    exact = sum(1 for m in done if m['points'] == 4)
    if exact >= 2:
        seen.append(f'{exact} Volltreffer')
    head = ('Auffällig: ' + ', '.join(seen) + '.') if seen else 'Nichts Auffälliges, die Ergebnisse lagen im üblichen Rahmen.'
    if z >= 1:
        learn = 'Gelernt: nichts überdrehen. Ein guter Spieltag ist zum Teil Glück, das Verfahren bleibt.'
    elif z > -1:
        learn = 'Gelernt: Das Verfahren funktioniert wie geplant, keine Änderung nötig.'
    else:
        learn = ('Gelernt: Ein Spieltag ist zu wenig für Regeln. Neue Infos wie Form und Verletzungen stecken ab '
                 'nächster Woche automatisch in den Quoten. Geändert wird erst, wenn die Saison klar unter Erwartung liegt.')
    return head + ' ' + learn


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
