"""One-off: carry over the tips that survived from the old app (matchday 9) and the chat (matchday 10)."""
import json
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kicktipp.model import best_tip  # noqa: E402

OLD = Path(sys.argv[1])  # lean_latest.json of the old app (matchday 9, saved 05.11.2026 17:34)
out = ROOT / 'tips' / '2026'
out.mkdir(parents=True, exist_ok=True)

old = json.loads(OLD.read_text())
assert old['round'] == 9
matches = []
for r in old['results']:
    p = np.asarray(r['probability_matrix'], float)[:11, :11]
    p /= p.sum()
    a, b = map(int, r['tip'].split(':'))
    tend = {1: p[np.subtract.outer(range(11), range(11)) > 0].sum(), 0: np.trace(p),
            -1: p[np.subtract.outer(range(11), range(11)) < 0].sum()}[int(np.sign(a - b))]
    diff = np.diagonal(p, offset=b - a).sum()
    p4 = p[a, b]
    xh = float((p.sum(axis=1) * np.arange(11)).sum()); xa = float((p.sum(axis=0) * np.arange(11)).sum())
    matches.append({'home': r['home'], 'away': r['away'], 'kickoff': r['kickoff'], 'forecast': {
        'source': 'alte App', 'tip': r['tip'], 'ep': round(r['ep'], 3),
        'dist': [round(float(1 - tend), 4), round(float(tend - diff), 4), round(float(diff - p4), 4), round(float(p4), 4)],
        'p_home': round(r['prob_home'], 4), 'p_draw': round(r['prob_draw'], 4), 'p_away': round(r['prob_away'], 4),
        'p_exact': round(r['prob_exact'], 4), 'xg_home': round(xh, 2), 'xg_away': round(xa, 2),
        'updated_at': old['created_at'], 'text': 'Tipp der alten App (Modell ohne Quoten).'}})
(out / 'md_09.json').write_text(json.dumps({'season': 2026, 'matchday': 9, 'matches': matches}, ensure_ascii=False, indent=1) + '\n')

chat = [('elversberg', 'freiburg', '2:1'), ('bayern', 'koln', '3:0'), ('leverkusen', 'paderborn', '2:1'),
        ('frankfurt', 'hoffenheim', '2:1'), ('gladbach', 'dortmund', '1:2'), ('union', 'leipzig', '1:2'),
        ('augsburg', 'mainz', '1:1')]
doc = {'season': 2026, 'matchday': 10, 'legacy': True,
       'note': 'Nur 7 Tipps aus dem Chat erhalten, ohne Wahrscheinlichkeiten.',
       'matches': [{'home': h, 'away': a, 'forecast': {'source': 'Chat', 'tip': t}} for h, a, t in chat],
       'summary': {'evaluated': 7, 'points': 6, 'expected': None, 'tendencies': 4, 'exact': 0,
                   'verdict': 'Schwach', 'lesson': 'Vier von sieben Siegern richtig, kein exaktes Ergebnis. '
                   'Für diese Tipps gibt es keine gespeicherten Wahrscheinlichkeiten, daher kein fairer Vergleich mit der Erwartung.'}}
(out / 'md_10.json').write_text(json.dumps(doc, ensure_ascii=False, indent=1) + '\n')
print('ok')
