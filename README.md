# URBANNER čítačka – zber článkov

Skript `fetch.py` každé 3 hodiny (GitHub Actions) prejde zdroje zo `sources.json`,
nájde nové články a zapíše ich do `data/new_items.json`. Stav zdrojov je v `data/status.json`.
Claude potom spracuje iba nové články a zapíše ich do Command Center (sekcia Novinky).

Zdroj pozastavíš nastavením `"active": false` v `sources.json`.
