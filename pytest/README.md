# Pytest-Bereich

`pytest/` enthält neue Pytest-Testquellen; die bestehende Suite bleibt in
`tests/`. `pyproject.toml` sammelt beide Pfade. `pytest/artifacts/` bündelt
lokal, ignorierte Temporär- und Laufdaten und wird von der Testsuche
ausgeschlossen.

Die früheren losen `.pytest*`-Ordner wurden nach `artifacts/` verschoben. Der führende Punkt und das Präfix `.pytest-` entfallen im Zielnamen; `.pytest` selbst wurde zu `default/`.

Für manuelle Läufe den gemeinsamen Artefaktpfad verwenden:

```powershell
py -3.12 -m pytest -q --basetemp=pytest\artifacts\manual
```

Der Ordner ist über `.gitignore` ausgeschlossen. Ein Löschen alter Laufartefakte ist erst nach Prüfung und ausdrücklicher Freigabe zulässig.
