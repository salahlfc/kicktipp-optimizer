# KickTipp · Häuser Buli Cup

Online: https://salahlfc-kicktipp.streamlit.app/

Bundesliga-Tipps für Kicktipp (4/2/1 Punkte). Nichts eintippen, kein Konto, kein Token, keine Kosten.

## So entsteht der Tipp

1. Durchschnittsquoten vieler Buchmacher (1X2, über/unter 2,5, Asian Handicap) von football-data.co.uk.
2. Daraus wird ein Dixon-Coles-Torverteilungsmodell angepasst: Wahrscheinlichkeit für jedes Ergebnis.
3. Getippt wird das Ergebnis mit den meisten erwarteten Punkten nach 4/2/1.
4. Ohne Quoten tippt ein zeitgewichtetes Poisson-Modell aus den Ergebnissen der letzten drei Jahre.

Backtest (jede Woche nur mit Wissen vor Anpfiff, ab 2021): neues Verfahren 0,94 Punkte pro Spiel, alte App 0,88, reines Modell 0,85. Das sind etwa 20 Punkte pro Saison mehr als die alte App. Details: `data/backtest.json`, Skript `tools/backtest.py`.

## Ablauf

- Eine GitHub Action (`.github/workflows/update.yml`) läuft täglich und an Spieltagen mehrmals vor den Anstoßzeiten. Sie führt `python -m kicktipp.update` aus.
- Spielplan und Ergebnisse kommen von OpenLigaDB (Ersatz: OpenFootball), Quoten von football-data.co.uk.
- Jeder Tipp wird beim Anpfiff eingefroren. Nach Abpfiff werden Punkte und ein kurzer Rückblick pro Spiel und Spieltag geschrieben.
- Alles wird im Repo gespeichert (`tips/<saison>/md_XX.json`, `data/`). Damit ist der Verlauf auf jedem Gerät gleich, und die App braucht keinen Mac.
- Die Streamlit-App (`app.py`) liest nur diese Dateien und zeigt Live-Stände von OpenLigaDB.

## Lokal starten

```
pip install -r requirements.txt
python -m kicktipp.update     # Tipps aktualisieren
streamlit run app.py
```

Hell/Dunkel: Menü ⋮ oben rechts → Settings → Theme.
