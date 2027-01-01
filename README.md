# URBANNER čítačka – zber článkov

Skript `fetch.py` každé 3 hodiny (GitHub Actions) prejde zdroje zo `sources.json`,
nájde nové články a zapíše ich do `data/new_items.json`. Stav zdrojov je v `data/status.json`.
Claude potom spracuje iba nové články a zapíše ich do Command Center (sekcia Novinky).

`sources.json` sa synchronizuje automaticky so zdrojmi v Command Center (Novinky → Spravovať zdroje)
pri každom spracovaní v Claude (5:41 a 16:41). Ručne ho netreba upravovať.

## Konkurencia

`comp.py` raz denne (4:37) skontroluje weby konkurentov zo `competitors.json` (zmeny titulku, popisu, nadpisov, nové podstránky zo sitemapy, blog) a Google Ads Transparency Center (odhad počtu reklám, formáty, ako dlho bežia). Výsledok je v `data/competitors.json`. Zoznam konkurentov sa synchronizuje z Command Center (klient → Konkurencia).
