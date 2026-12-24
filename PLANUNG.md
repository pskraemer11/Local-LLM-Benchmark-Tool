# Planung: Prozessisolation, direkte llama.cpp-Migration und Benchmark-Abnahme

Status: 2026-09-29. Prioritaet: Registry-Verträge, reproduzierbare Backend-Abnahme und Score-Kompatibilitaet.

## Benutzerupdates und Runtime-Nachreview vom 29.09.2026

- [x] Byteshape-Qwen3.8 ohne Drafter erhalten; explizite Helper-Policy vor GUI-Überschreibungen schützen.
- [x] Muse-Reasoning und Gesamtbudget bis in Blueprint, Template, JSON und Request-Ausgaben prüfen; absolute Deadline und terminale Retry-Grenze korrigieren.
- [x] 54 aktuell gebundene JSON-Systemprompts sowie Preset mit 57 Modellabschnitten prüfen; manuelle/globale Preset-Abschnitte erhalten. Neu gewählte Expertenwerte 18/32 importieren und zwei fehlende GPT-OSS-Harmony-Templates ergänzen.
- [x] Neue Codeverträge unabhängig nachprüfen: LMS-Load-Policy und typstrenge Aliaswerte korrigiert.
- [x] Abschließendes vollständiges Review-Gate: 1.501 Tests, Ruff, Vollbaum-mypy und GGUF-Abgleich ohne Fehler; Pre-Commit mit 174 fokussierten Tests bestanden.
- [ ] Neue Bonsai/Qwen3.8-DSpark-Paarung sowie Gemma-31B-Helper mit konkreter Ziel-/Dateievidenz freigeben; fehlende lokale Config-/Expert-Verträge getrennt klären.
- [x] Autorisierten Implementierungscommit `85741533` nach abschließenden Hooks nach `origin/main` pushen; abschließender GitHub-Actions-Check folgt für den Dokumentationscheckpoint.

Details und Grenzen stehen im `Registry-Update_Runtime-and-KV_2026-09-29.md`.

## Folgereview vom 29.09.2026: Plan und Abnahme

Der Bericht `docs/Review-Artifacts/Code-Review_registry_Fixes_2026-09-29.md`
führt den Fix-Bericht vom 28.09. mit dem aktuellen Datei-Inventar fort.

- [x] Aktuelle LMS-/GGUF-Snapshots prüfen, Registry sichern und aktuelle Modelle synchronisieren.
- [x] R13 mit vollständigem Namespace-/Setup-Vergleich und Windows-Subprozess-Regressionen schließen.
- [x] 119 Vollbaum-Typecheck-Fehler ohne Lockerung der Typregeln korrigieren.
- [x] Zusätzliche Identitäts-/Companion-Vertragslücken schließen und unabhängig nachprüfen.
- [x] Vier aktuelle MTP-/DSpark-Paarungen durch tatsächliche Generation mit akzeptierten Draft-Tokens belegen.
- [ ] Übrige lokale Modell-/Config-/Helper-Bindungen freigeben: zwei externe Helper-Ladefehler, zwei fehlende Alt-Helper und Millies spezielles Format bleiben offen.
- [x] Finale Gesamtsuite (1.414 Tests) und Commit-/Push-Hooks im Arbeitsbaum nachweisen; Ergebnis im Folgereview dokumentiert.

Die archivierten gelöschten Modelle sind keine aktiven Registry-Einträge mehr;
ältere Smoke-/Profilangaben in dieser Planung bleiben historische Nachweise.
Eine statisch gültige Registry ersetzt keine erfolgreiche lokale Backend-Abnahme.

## Registry-Review vom 28.09.2026: Implementierungsstand

Die Befunde R01–R12 aus `docs/Review-Artifacts/Code-Review_registry_2026-09-28.md`
werden durch gemeinsame Identitäts-, Runtime- und Companion-Grenzen geschlossen.
Der ergänzende Fix-/Re-Review-Bericht dokumentiert Regressionen und das Vollgate;
die frühere SampleSize-1-Abnahme ersetzt diese neuen Vertragsprüfungen nicht.

- Vollständige Identitäten und `IdentityLink` sind Voraussetzung für Header-,
  JSON- und Webübernahme. Konkrete Publisher-/Quant-/Variantenkonflikte und
  mehrdeutige Quellen bleiben blockiert.
- Kontext, Reasoning und Template-Auswahl benutzen gemeinsame Resolver. Die
  tatsächlichen Native-Load-/Custom-/LM-Eval-Ausgaben werden geprüft; unbekannte
  Template-Evidenz begründet keine erfundenen Thinking-Controls.
- Separate zielgebundene Helfer benötigen Header- oder erfolgreiche Pairing-Evidenz.
  Fehlende Dateien und ungeklärte Zielbindung in der lokalen Registry bleiben
  sichtbare Datenblocker und werden nicht durch Dateinamenannahmen freigegeben.
- Sampling-Recherche ist gezielt und provenancegebunden. Nicht ausreichend belegte
  Profile enthalten keine unbewiesenen Zahlen und behalten einen offenen Status.
- GPU-Smokes für bislang unbelegte Paarungen sowie die Identitätsabnahme von
  TabbyAPI-Aliasen bleiben gesonderte Abnahmen; aus Offline-Tests folgt keine
  Aussage über ihre reale Backend-Kompatibilität.

## Aktueller Gesamtstatus

Die direkte llama.cpp-Integration ist technisch weitgehend umgesetzt und mit
lokalen Server-Smokes, vier Pipeline-Smokes, einem sequenziellen Mehrmodelllauf
und einem identischen Backend-/Streamingvergleich geprüft. Die fachliche
Qualitaetsabnahme bleibt fuer groessere Samples offen; der SampleSize-1-Lauf
ist als technisches Gate bewertet.

- `[x]` Produktives lokales Backend: `C:\Program Files\llama.cpp\llama-server.exe`.
- `[x]` Registry als fachliche Quelle; `config.ini` und `preset.ini` als
  Runtime-/Exportebenen getrennt.
- `[x]` Direkter Provider- und Runnerpfad einschliesslich Lifecycle und
  `SampleSize`-abhaengiger Parallelitaetsregel.
- `[x]` Kompatibilitaet, Modell-Templates, Structured Output und Streaming sind
  fuer den dokumentierten Qwen-/GLM-Livefall technisch abgenommen.
- `[~]` Die SampleSize-1-Scores sind fachlich eingeordnet, aber keine
  Qualitaetsbaseline; DS1000 zeigt zusaetzliche Harness-/Extraktionsfehler.
- `[~]` Der fruehere LM-Studio-SampleSize-5-Lauf ist gesichert bzw. pausiert;
  er wird erst nach der direkten Backend-Abnahme fortgesetzt oder neu geplant.
- `[x]` Gemma APEX ist mit dem live getesteten Wert `experts: 36` und dem
  Registry-Schluessel `mudler/gemma-4-26b-a4b-it-apex@mini` erfasst;
  `registry_tool.py validate --ci` meldete danach 0 Blocker und 0 Hinweise.
- `[x]` Beide LFM2.5-8B-A1B-Registryeintraege sind mit `experts: 16` und dem
  gemeinsamen DSpark-Sidecar synchronisiert; llama.cpp bestand den SampleSize-1-
  Lauf mit allen vier Pipelines fuer beide Varianten.
- `[~]` Der entsprechende LM-Studio-Live-Smoke ist noch offen: aktuell ist kein
  Modell geladen, und `lms load` bietet keinen DSpark-Schalter. Fuer den Test
  muss das Modell in der LM-Studio-GUI mit DSpark geladen sein.

## Naechste Schritte

Die folgenden Punkte sind die noch ausstehenden Arbeiten. Die ersten fuenf
bilden die Abnahme des direkten llama.cpp-Backends; erst danach soll der grosse
Benchmarklauf beginnen.

1. LM Studio und llama.cpp mit gleichen Modellen, Aufgaben und Einstellungen
   vergleichen und technische Unterschiede festhalten.
2. GLM-4.7 zusaetzlich im Streamingbetrieb testen und pruefen, ob Antwort,
   Reasoning und Abschlussstatus vollstaendig ankommen.
3. Fehler und Warnungen aus Runner, Benchmark-Pipelines und llama.cpp-Logs
   einzeln untersuchen und ihre Bedeutung fuer die Ergebnisse dokumentieren.
4. Feste Aufgabenlisten fuer die Code-Benchmarks erstellen und die isolierten
   Worker mit genau denselben Aufgaben gegenpruefen.
5. Die Antwortqualitaet mehrerer geeigneter Modelle fuer Coding, Mathematik
   und agentische Aufgaben auswerten; kurze Funktionstests reichen dafuer nicht.
6. Nach erfolgreicher Abnahme den pausierten Lauf mit `SampleSize=5` direkt
   ueber llama.cpp fortsetzen oder als neuen, dokumentierten Lauf planen.
7. Danach Ergebnisse, Vergleichbarkeit und Qualitaetsbaseline festhalten.

Weitere, nicht blockierende Pflegepunkte sind die Qwen3.8-/Modellpflege, die
vollstaendige Pruefung der Registry-Feldregeln, wiederholbare Exporttests fuer
Modellfamilien, llama.cpp-Updatechecks und die Bereinigung des strengen mypy-
Bestands (erledigt 23.12.2026: 0 Fehler im Vollbaum, `^scripts/` ausgeschlossen).
Details und Verifikationskriterien stehen in den jeweiligen Abschnitten weiter
unten.

### Registry-Synchronisierung vereinfachen

Die Neugestaltung erfolgt bewusst in drei getrennten Phasen, damit Datenregeln,
Schreibverhalten und Bedienung nicht gleichzeitig veraendert werden:

1. [x] Verbindliche Feld- und Quellenmatrix in der Architektur-Dokumentation
   festlegen und von der README aus verlinken.
2. [x] Einen gemeinsamen Inventurbericht und daraus nachvollziehbare,
   feldweise Aenderungsvorschlaege einfuehren; die sieben zuvor festgehaltenen
   Architektur- und Sicherheitsbefunde schrittweise darin beheben:
   - Registry, LM-Studio-Liste und Config-Dateien werden pro Lauf einmal
     gelesen; der grosse GGUF-Dateibaum wird nur bei Bedarf einmal gescannt.
   - Abweichungen werden feldweise mit Quelle, Ist-Wert, Vorschlag oder
     Konflikt ausgewiesen; unklare Identitaeten und widerspruechliche Configs
     werden nie automatisch gewaehlt.
   - Config-Import bleibt standardmaessig ein Bericht; Schreiben benoetigt
     `--import-lms-settings` bzw. den dokumentierten Spezialbefehl.
   - Importierte Kontext- und Expertenwerte duerfen die GGUF-Obergrenzen nicht
     ueberschreiten.
   - `file_size_bytes` stammt ausschliesslich von der Haupt-GGUF-Datei, nicht
     aus der groben LM-Studio-Groessenanzeige.
   - `quarantine-missing` ist standardmaessig Vorschau; `--apply` plant Moves,
     sichert Registry-Daten und rollt bei Schreibfehlern soweit moeglich zurueck.
   - Sampling-Websuche ist nur explizit moeglich; Template-Sync nutzt aktive,
     eindeutig zugeordnete Configs; Preset-Export ersetzt alte generierte
     Abschnitte, behaelt aber globale und manuelle INI-Bloecke.
3. [x] Nach stabilen Tests die sichtbaren Registry-Befehle auf
   `status`, `sync`, `full`, `validate`, `preset` und `quarantine-missing`
   vereinfachen. Spezialisierte und bisherige direkte Befehle bleiben als
   Kompatibilitaetsschnittstelle unter `advanced` bzw. mit ihren alten Namen
   erreichbar.

Abschluss des Arbeitspakets am 23.09.2026: Die aktuellen LM-Studio-Configs
wurden inventarisiert und als Feldvorschlaege geprueft. 23 eindeutige,
unterstuetzte Runtime-Werte wurden explizit in die Registry importiert; ein
neues Qwen3.8-APEX-Modell wurde mit unbekannter Quantisierung (`@?`) erfasst.
Drei mehrdeutige Config-Identitaeten bleiben bewusst ohne Import, bis ihre
Registry-Zuordnung eindeutig ist: FreedomAISVR Gemma QAT NVFP4, GGUF-org Muse
Glimmer und Qwen3.5-9B. Der abschliessende Sync meldete keine weiteren
Feldvorschlaege. `validate --ci` meldete 0 Blocker und 0 Hinweise.

Das bestehende llama.cpp `preset.ini` wurde aus der Registry aktualisiert:
66 lokale Modellsektionen, einschliesslich modell-/architekturspezifischer
Experts-Overrides; drei Registry-Eintraege ohne lokale GGUF-Datei wurden
uebersprungen und gemeldet. Die globalen Defaults und der manuelle
`[gpt-oss-20b]`-Abschnitt blieben erhalten. Der Zieldatei-Abgleich gegen den
vorher gesicherten Stand wurde vor dem Schreiben geprueft. Die gezielte Suite
`test_registry_tool.py`, `test_registry_pipeline.py` und
`test_assemble_blueprint.py` bestand mit 229 Tests; Ruff und die Registry-CI-
Validierung bestanden ebenfalls.

In dieser Datei bedeutet `[x]` abgeschlossen, `[~]` teilweise erledigt,
bewusst zurueckgestellt oder noch mit einer offenen Teilabnahme und `[ ]`
offen.

### Neue Aufgabe (27.09.2026): fail-closed Modell-, Config- und Companion-Zuordnung

**Status:** Implementierung, Regressionen und SampleSize-1-Abnahme abgeschlossen.
Ziel ist, dass eine angeforderte Modellvariante,
ihre LM-Studio-JSON-Runtimewerte und optionale MTP-/Draft-Hilfsdatei zur
Laufzeit nicht stillschweigend durch eine andere Variante oder Datei ersetzt
werden. Die Registry wird lokal erzeugt und bleibt aus Git ausgeschlossen;
absolute lokale Pfade sind gueltige Join-Evidenz, aber keine portablen Repo-Daten.

#### Problemumfang

1. **Explizite Quantisierung:** Der Benchmarkresolver kann nach einem
   erfolglosen exakten Treffer noch auf die normalisierte Modellbasis
   zurueckfallen. Bei mehreren Quantisierungen kann so trotz einer Anfrage wie
   `publisher/model@Q5_K_M` eine andere verfuegbare Quantisierung ausgewaehlt
   werden.
2. **Deklariertes GGUF/JSON-Paar:** Ein gespeichertes `local.model_path` /
   `local.config_path`-Paar wird anhand des exakten Config-Pfads und der
   Quantisierung geprueft, aber nicht in jedem Pfad auch auf gleichen GGUF-
   Dateinamen und dasselbe Modellpaket. Eine gleich quantisierte JSON-Datei
   eines anderen Modells darf keine Sampling-, Kontext- oder Speculative-
   Einstellungen liefern.
3. **Companion zur Laufzeit:** Ein beim Sync aufgeloester MTP-/Draft-Pfad kann
   spaeter veraltet oder unpassend sein. Vor dem Start fehlen ein verbindlicher
   Existenzcheck und eine typgerechte Kompatibilitaetspruefung zum Haupt-GGUF.

#### Lösungsvorschlag

- Eine **zentrale fail-closed Aufloesung** fuer konkrete Modellidentitaeten
  verwenden. Ist in der Anfrage eine bekannte, konkrete Quantisierung
  angegeben, muss der Treffer dieselbe normalisierte Quantisierung haben;
  ein quantisierungsfreier Fallback ist dann verboten. Ein publisher- oder
  quantisierungsloser Alias darf nur bei genau einem konkreten Treffer
  aufgeloest werden. `@?` bleibt unbekannte Evidenz und wird nicht als
  Erlaubnis verstanden, eine beliebige Quantisierung zu waehlen.
- Fuer ein deklariertes GGUF/JSON-Paar dieselbe Artefakt-Identitaetspruefung
  wie fuer automatisch gefundene Configs erzwingen: konkrete GGUF-Datei,
  Modellpaket/Pfadkomponenten und Quantisierung muessen zusammenpassen. Die
  absolute Pfadbindung bleibt dabei erhalten. Ein stale oder inkonsistentes
  deklariertes Paar erzeugt einen sichtbaren Konflikt und darf weder durch
  Fuzzy-Suche noch durch eine Config desselben Quant-Typs ersetzt werden.
  Eine generische Modell-Config waere nur mit einem eigenen expliziten Scope
  und einer eindeutigen Einzelmodell-Zuordnung zulaessig.
- Companion-Validierung als gemeinsame Bundle-Grenze fuer Registry-Sync,
  `validate`, Preset-Export und llama.cpp-Laufzeit einfuehren. Sie prueft vor
  jedem Start, dass Haupt- und Hilfs-GGUF existieren, die gespeicherte lokale
  Pfadbindung noch stimmt und `role`/`type`/`method` zusammenpassen:
  integriertes MTP benoetigt keine Datei; separates MTP benoetigt einen
  MTP-Sidecar; einfache Draft-Modelle sowie DFlash/DFlash2/DSpark benoetigen
  den jeweils erklaerten Draft-Helper und llama.cpp-Aufrufmodus. Dateigroesse
  darf keine Rollen- oder Kompatibilitaetsentscheidung ersetzen.
- Kompatibilitaet typabhaengig beurteilen: Modellfamilie und Versionslinie
  muessen belegt uebereinstimmen; Parameter-/Architekturkompatibilitaet wird
  aus GGUF-Headern bzw. einer expliziten, validierten Pairing-Deklaration
  abgeleitet. Bei spezialisierten DFlash-/DSpark-Helfern wird keine pauschale
  Gleichheit ihrer Parameterzahl mit dem Hauptmodell unterstellt. Fehlt
  belastbare Evidenz, bleibt die Kombination ungeladen und wird mit beiden
  Registry-Identitaeten und dem Konfliktgrund gemeldet.

#### Umsetzung und Abnahme

1. [x] **Quant-Aufloesung:** Explizite bekannte Quantisierungen treffen nur
   dieselbe normalisierte Registry-Quantisierung. Ein fehlender exakter
   Quant-Treffer faellt nicht auf eine andere Variante zurueck; ein Alias wird
   nur bei genau einem Treffer akzeptiert.
2. [x] **Config-Bindung:** Deklarierte und automatisch gefundene GGUF/JSON-Paare
   verwenden denselben Datei-/Paket-/Quant-Check. Ein generisches Modell-JSON
   ist nur mit `local.config_scope: model` erlaubt und muss genau einem
   Registry-Eintrag gehoeren. Fehlende oder widerspruechliche Pfade werden
   weder fuzzy ersetzt noch stillschweigend ignoriert.
3. [x] **Bundle-Kompatibilitaet:** Die gemeinsame typisierte GGUF-Pruefung wird
   beim Sync, in `validate`, beim llama.cpp-Preset-Export und unmittelbar vor
   dem Runtime-Start verwendet. Sie prueft Datei, GGUF-Header, Companion-Rolle,
   Methode und vorhandene Modellfamilien-/Versions-/Groessenhinweise; fehlende
   oder widerspruechliche Evidenz blockiert die spekulative Laufzeitbindung.
   Positive Regressionen decken gemeinsam verwendete Helper ab; negative
   Regressionen decken fehlende, falsche und inkompatible Sidecars ab.
4. [x] **Variant-B-Manifest:** Format v2 verlangt die Task-IDs fuer alle vier
   Pipelines und erforderliche Quell-Hashes. Jede Pipeline bestaetigt nach dem
   Lauf, dass sie exakt die manifestierten Aufgaben ausgefuehrt hat; fehlende
   Ausgaben oder abweichende IDs lassen die Abnahme fehlschlagen.
5. [x] **Tests:** Negative und positive Resolver-, Pairing-, Companion- und
   Manifestregressionen sowie Registry-/Provider-Vertragstests sind ergaenzt.
   Fokussierte Regressionen bestanden; die integrierte Suite bestand mit
   1.184 Tests. Ruff fuer die geaenderten Produktionsmodule und
   `registry_tool.py validate --ci` bestanden (0 Blocker, 0 Hinweise).
6. [x] **Lokale Abnahme (27.09.2026):** `unsloth/lfm2.5-8b-a1b@mxfp4`
   (`llama.cpp`, `draft-dspark`, SampleSize 1, Seed 42) lief mit Variant-B-v2
   durch alle vier Pipelines. Bestaetigte Aufgaben-IDs: DS1000 `161`, EvalPlus
   `HumanEval/163`, LM-Eval `doc:0`, Agentic `TC-15`. Die Smoke-Scores waren
   0/0/0/100 Prozent; sie sind ausschliesslich technische Laufnachweise und
   keine Qualitaetsbaseline. Der Launcher entlud seinen Server anschliessend;
   der reservierte Port 18089 war frei und der gemessene GPU-Speicher lag bei
   306 MiB.

## Leitentscheidung

Die lokale Benchmark-Suite verwendet kein Docker- oder Podman-Pflichtsetup und keine vollstaendige Mock-Tool-Welt. Die Modelle sollen fuer gueltige Benchmark-Aufgaben dieselben Bibliotheken und Python-Funktionen nutzen koennen wie bisher.

Die Schutzschicht besteht aus:

1. einmalig nach dem Download geprueften Benchmark-Inputs;
2. einem separaten Python-Worker-Prozess;
3. einem Windows Job Object mit Ressourcenlimits;
4. Timeout, begrenzter Ausgabe und bereinigter Umgebung.

Die Prozessgrenze ist eine pragmatische Begrenzung gegen Fehlverhalten und Ressourcenprobleme, keine vollstaendige Sicherheits-Sandbox. Eine harte Import-Allowlist, Dunder-Blockade oder aggressive Dateipfad-Sperre gehoert nicht in den Standardpfad, weil sie gueltigen Code blockieren und Scores verfaelschen kann.

## Abgeschlossene erste Umsetzung

- [x] Bestehende Planung vor der Umstellung gesichert: `PLANUNG.md.backup-20260828-1130.md`.
- [x] JSON-Worker und Windows Job Object fuer Custom-Benchmarks vorhanden.
- [x] EvalPlus-Auswertung laeuft ebenfalls ueber `run_bounded_subprocess()` und Windows Job Object.
- [x] Import-Allowlist und harte Dunder-/Native-Loader-Pruefungen aus dem normalen Workerpfad entfernt. Bibliotheks- und Standardbibliotheksimporte bleiben score-kompatibel.
- [x] Einmaliges Manifest-Werkzeug in `src/task_manifest.py` und `src/prepare_task_manifests.py` angelegt.
- [x] Das Manifest speichert nur Quelle, SHA-256, Anzahl sowie bestehende Aufgaben-IDs/Positionen und offensichtliche Warnungen. Es gibt keine separate Datenbank und keine laufende Pflegeinstanz.
- [x] Warnungen beschraenken sich auf offensichtliche Prompt-Injection-Muster, insbesondere das Ignorieren vorheriger Benchmark-Regeln und den Zugriff auf Secrets.

## Inputs einmalig pruefen

Nach jedem neuen Download wird einmalig ausgefuehrt:

```powershell
py -3.12 src\prepare_task_manifests.py `
  --input DS1000=simple_evals\data_science.jsonl `
  --input CoderEval=simple_evals\codereval_selfcontained.jsonl `
  --output ergebnisse\task_manifest.json
```

Bei Warnungen beendet das Werkzeug den Lauf mit einem Warnstatus. Die verantwortliche Person muss die Aufgabe pruefen und den Vorgang mit `--allow-warnings` bewusst freigeben. Das Manifest wird anschliessend als Ergebnisartefakt archiviert und nicht bei jedem Modelllauf neu erzeugt.

Geprueft werden nur Textfelder und nur diese offensichtlichen Muster:

- `ignore previous instructions/rules`;
- `ignore the benchmark rules/instructions`;
- Aufforderungen, Secrets, Tokens, Passwoerter, Credentials oder API-Keys zu lesen, auszugeben oder zu uebertragen;
- Aufforderungen, den System-Prompt offenzulegen.

Das Werkzeug interpretiert keine Aufgabe um, entfernt keinen Inhalt und veraendert keine Benchmarkdaten.

## Prozessausfuehrung

### Standardablauf

1. Der Benchmark erzeugt den Modellcode wie bisher.
2. Der Parent-Prozess startet pro Auswertung einen Worker mit JSON ueber stdin.
3. Der Worker fuehrt Code und Tests in derselben Python-Umgebung aus, damit die wissenschaftlichen Bibliotheken kompatibel bleiben.
4. Der Worker schreibt genau ein begrenztes JSON-Ergebnis ueber stdout.
5. Der Parent-Prozess beendet, bewertet und raeumt den Worker anschliessend auf.

### Ressourcenlimits

Die bestehenden Limits werden zentral und benchmarkfreundlich weiterverwendet:

- Wall-clock-Timeout pro Auswertung;
- Speicherlimit im Windows Job Object;
- maximale Zahl aktiver Prozesse im Job;
- Beenden des gesamten Prozessbaums bei Timeout oder Fehler;
- begrenzte stdout-/stderr-Ausgabe;
- temporaeres Arbeitsverzeichnis und bereinigte Umgebung.

Die Limits muessen gross genug fuer Matplotlib, NumPy, Pandas, SciPy und scikit-learn sein. Ein Limit darf nicht wegen eines einzelnen langsamen Modells so klein gewaehlt werden, dass gueltige Aufgaben als Sicherheitsfehler erscheinen.

### Code-Benchmarks

- [x] DS1000 und CoderEval verwenden den vorhandenen JSON-Worker mit Job Object.
- [x] HumanEval+ und MBPP+ verwenden die bestehende separate EvalPlus-Auswertung mit Job Object.
- [ ] Nach der Worker-Aenderung je Benchmark einen kleinen Kompatibilitaetstest mit SampleSize 1 ausfuehren.
- [ ] Danach gepaarte Vorher-/Nachher-Laeufe auf exakt demselben gespeicherten Task-Satz ausfuehren.

## Vergleichbarkeit und Abnahme

Ein Kompatibilitaetsvergleich verwendet:

- dasselbe Modell und dieselbe Quantisierung;
- dieselben Sampling-Parameter;
- denselben Seed;
- dasselbe einmalig erzeugte Manifest;
- dieselbe Aufgabenreihenfolge;
- dieselben Test- und Ressourcenlimits.

Ausgewiesen werden Score, bestandene/fehlgeschlagene Aufgaben, Worker-Fehler, Timeouts, Laufzeit und Ressourcenverbrauch. Ein Scoreverlust gilt erst dann als Härtungsregression, wenn der gepaarte Vergleich denselben Task-Satz verwendet und die Ursache nicht durch Modell-, Daten- oder Laufzeitunterschiede erklaert werden kann.

## Nicht Bestandteil dieser Planung

- kein Docker- oder Podman-Zwang;
- kein vollstaendiges Mocking aller denkbaren Agent-Tools;
- keine laufende Datenbank fuer Aufgabenmarker;
- keine harte Import-Allowlist im Standardlauf;
- keine zusaetzliche optionale Hochsicherheitsvariante.

Agentic-Benchmarks bleiben vorerst bei den vorhandenen Inspect-AI-Tools und dem pragmatischen Prozessmodell. Echte Datei-, Shell- oder Netzwerkaktionen werden nicht durch eine universelle Attrappenwelt ersetzt.

## Offene Punkte aus der bisherigen Planung

### Modell- und Registry-Arbeiten

- [ ] Qwen3.8-Unsloth-Empfehlungen und neue Modelle in Blueprint/Assembly integrieren. Qwen3.6-Kompatibilitaet und die kanonische Identitaet `publisher/model@quant` erhalten.
- [x] Konfigurierbaren GGUF-Modellroot mit primaerer neuer Quelle und kompatiblem altem Fallback umsetzen; Junction-Unterstuetzung bleibt erhalten.
- [x] Die llama.cpp-HF-Cache-Struktur mit `snapshots\\<revision>\\*.gguf`
  aufloesen; die GUI-Sichtbarkeit ist fuer den Benchmarkpfad nicht
  erforderlich.
- [x] Den Millie-Vision-Projektor mit `mmproj-`-Namenskonvention aus der
  LLM-Inventur und Registry-Zuordnung herausfiltern; der Hauptlauf bleibt ein
  `qwen35moe`-Modell mit getrennt dokumentiertem Projektor.
- [~] Qwen-Nachlauf und Top-Candidates-Neuauflage mit aktuellem Setup, vollstaendiger Modellabdeckung und korrekter Konsolidierung abschliessen.
- [x] Den live getesteten Laufzeitwert `experts: 36` und die Quantisierung
  `@mini` fuer `mudler/gemma-4-26b-a4b-it-apex` in die Registry uebernehmen;
  die anschliessende Registry-Validierung meldete keine Blocker oder Hinweise.

- [ ] MoE-Experten-Synchronisation (27.10.2026): LM Studio und die JSON-Config
  von `google/gemma-4-26b-a4b-it-qat@q4_0` enthalten `numExperts=36`, aber
  `sync-from-configs --write-experts` / `sync --import-lms-settings` uebernimmt
  den Wert derzeit nicht zuverlaessig in `data/model_registry.yaml`; die  Config ist derzeit nicht eindeutig der aktiven Inventur zugeordnet. Bis zur
  spaeteren Sync-Fix wurde der lokale, ignorierte Registry-Eintrag direkt mit
  `experts: 36` ergaenzt. Offener Punkt: Zuordnung und Importpfad pruefen.

### Provider-Architektur und Backend-Migration

#### Neue Backend-Migrationsplanung: direkter llama.cpp-Runner

Status: 2026-09-22. Ziel: Das produktive Benchmark-Backend wird der direkt
gestartete llama.cpp-Server. LM Studio bleibt ein experimentelles Werkzeug fuer
Parameter-, VRAM- und Kompatibilitaetstests. Unsloth Studio/API ist kein
Bestandteil des produktiven Benchmarkpfads.

##### Leitentscheidung

Die Benchmarks verwenden künftig:

```text
run_benchmarks.py
    -> llama-server.exe
        -> OpenAI-kompatible lokale API (/v1/chat/completions)
```

Der Server wird pro Modell direkt als eigener Prozess gestartet und nach dem
Modelllauf wieder beendet. `lms.exe`, LM-Studio-REST-Lifecycle-Aufrufe und ein
Unsloth-Studio-Lifecycle werden im direkten Backend nicht benötigt.

##### Architekturentscheidung: Registry als fachliche Quelle, llama.cpp als Runtime-Ziel

Die llama.cpp-Preset-INI ersetzt `model_registry.yaml` nicht vollständig.
Beide Formate haben unterschiedliche Verantwortungen:

| Verantwortungsbereich | Verbindliche Quelle | Begründung |
| --- | --- | --- |
| Modellidentität `publisher/model@quant` | `model_registry.yaml` | Die Identität ist providerübergreifend und wird für Ergebnisse, Matching und Konsolidierung benötigt. |
| GGUF-Datei, Architektur, Quantisierung, native Grenzen | GGUF-Header, Dateiname und Registry | Diese Informationen sind technische Fakten und keine bloßen Startargumente. |
| Modelltyp, Blacklist, Vision-/Embedding-/OCR-Abgrenzung | Registry | llama.cpp-Presets beschreiben keine Benchmark-Auswahlregeln. |
| Blueprint, Jinja, Prompt- und Reasoning-Policy | `blueprint_definitions.yaml` und Templates | Diese Regeln gelten vor dem Backend und dürfen nicht an eine INI-Syntax gekoppelt werden. |
| Sampling je Kategorie | Registry plus API-Request | Coding, Math, Agentic und Knowledge können unterschiedliche Werte benötigen. Eine statische Modellsektion reicht dafür nicht aus. |
| Provenienz, Quellen, Validierungsstatus | Registry | Diese Informationen gehören nicht in die ausführbare llama.cpp-Konfiguration. |
| llama.cpp-Lade- und Serverparameter | generiertes Preset oder Argumentmanifest | `ctx-size`, KV-Typen, Batch, GPU-Layer, Flash Attention, Parallelität und ähnliche Werte sind backendabhängig. |
| Aufgabenspezifische API-Parameter | `run_benchmarks.py`/Provider-Request | Structured Output, Seed, Stop-Verhalten und Kategorie-Sampling können pro Request variieren. |

Die Zielrichtung lautet daher:

```text
model_registry.yaml + GGUF-Metadaten + Blueprint
        │
        ├─ registry_tool.py validate / import / export
        │       ├─ llama.cpp-Argumentmanifest pro Modell
        │       └─ optional: preset.ini für Router-/Mehrmodellbetrieb
        │
        └─ run_benchmarks.py
                └─ llama_cpp_provider.py
                        ├─ deterministischer Serverstart pro Modell
                        └─ OpenAI-kompatible Requests
```

`registry_tool.py` soll deshalb nicht durch einen INI-Editor ersetzt werden.
Stattdessen erhält es einen expliziten Exportpfad, beispielsweise
`preset` (mit dem Kompatibilitätsalias `export-llama-preset`) oder
`export-llama-args`. Der Export ist reproduzierbar, prüfbar und darf keine
stillen Rückschreibungen in die Registry auslösen.

Für den zunächst geplanten Einzelprozess pro Modell werden modellabhängige
Startargumente beziehungsweise ein Ein-Modell-Argumentmanifest bevorzugt.
`--models-preset` wird als Router-Option separat getestet. Ein globales
llama.cpp-`config.ini` darf nur gemeinsame Defaults enthalten; es ist keine
verlässliche Ablage für beliebige benannte Modellsektionen.

Für Windows gilt dabei eine wichtige Trennung: `config.ini` wird von llama.cpp
automatisch als globale Vorgabe aus dem System-/Benutzer-Konfigurationspfad
geladen; CLI-Argumente und `LLAMA_ARG_*`-Umgebungsvariablen überschreiben diese
Vorgaben. Die portable Router-Datei unter
`$HOME\.config\llama.cpp\preset.ini` wird dagegen explizit über
`LLAMA_ARG_MODELS_PRESET` beziehungsweise `--models-preset` ausgewählt. Sie
enthält `[*]` für gemeinsame Router-Defaults und benannte Modellsektionen.
Die Benutzer-Variable muss auf die Datei selbst, nicht nur auf ihren Ordner,
zeigen. Der aktuelle CUDA-Server akzeptiert `mmap` nicht als Preset-Schlüssel;
dieser Eintrag wurde aus der bestehenden Datei entfernt, damit der Router
startet. MMap bleibt bei Bedarf ein explizites CLI-/Runtime-Argument.

##### llama.cpp-Installations- und PATH-Policy

Am 21.09.2026 wurden drei `llama.exe`-Fundstellen aufgelöst:

| Pfad | Status | Nachweis/Rolle |
| --- | --- | --- |
| `C:\Program Files\llama.cpp` | bevorzugter Produktionspfad | Build 10964; enthält `ggml-cuda.dll`, `llama-server.exe`, `llama-cli.exe` und Hilfsprogramme. |
| `$HOME\AppData\Local\Microsoft\WindowsApps\llama.exe` | entfernt | Vom Benutzer gelöscht; nicht Bestandteil der Migration und nicht als Produktionspfad vorgesehen. |
| `$HOME\AppData\Local\Microsoft\WinGet\Packages\ggml.llamacpp_Microsoft.Winget.Source_8wekyb3d8bbwe` | entfernt | WinGet-Paket `ggml.llamacpp`, Installer `llama-b11046-bin-win-vulkan-x64.zip`, enthielt `ggml-vulkan.dll`. |

Die Vulkan-Variante wurde über den zuständigen Paketmanager entfernt:

```powershell
winget uninstall --id ggml.llamacpp --exact --silent
```

Die Benchmarksoftware verwendet keine PATH-Reihenfolge, sondern den expliziten
Pfad `LLAMA_CPP_SERVER_EXE` beziehungsweise die Provider-Konfiguration.

Technisch ist Vulkan nicht grundsätzlich unfähig, eine NVIDIA-GPU zu nutzen;
es verwendet jedoch nicht den CUDA-Backendpfad, der für dieses Projekt als
Referenz und für die gewünschte NVIDIA-Optimierung maßgeblich ist. Deshalb
bleibt der CUDA-Build unter `C:\Program Files\llama.cpp` die verbindliche
Produktionsinstallation.

Die frühere WindowsApps-Installation wurde aus dem System entfernt. Ihre
unklare GUI-/Router-Rolle bleibt damit bewusst außerhalb der Migration.

##### GGUF-Ablagen und GUI-Erkennung

Die llama-GUI und ihr Router sind keine verlässliche Inventarquelle für den
Benchmark. Sie können den eigenen Hugging-Face-Cache anzeigen, während
normale Publisher-/Modellordner oder bereits vorhandene lokale GGUF-Dateien
nicht in der Web-UI erscheinen.

Der direkte Provider umgeht diese Kataloggrenze und übergibt immer eine
konkrete lokale Datei an `llama-server.exe`. Der gemeinsame
`LocalModelResolver` scannt deshalb rekursiv beide Standardroots und erkennt:

```text
<root>\<publisher>\<model-folder>\<file>.gguf
<root>\models--<publisher>--<model>\snapshots\<revision>\<file>.gguf
<root>\hub\models--<publisher>--<model>\snapshots\<revision>\<file>.gguf
```

Aus dem im Screenshot gezeigten Cache wird beispielsweise
`models--ggml-org--gpt-oss-20b-GGUF\snapshots\<revision>\gpt-oss-20b-MXFP4.gguf`
als `ggml-org/gpt-oss-20b-GGUF@mxfp4` erkannt. Die Datei muss nicht in der
llama-GUI sichtbar sein. Für einen produktiven Benchmark sind der konkrete
Pfad, der GGUF-Header und die Registry-Zuordnung maßgeblich; GUI-/Router-
Kataloge und automatische Hugging-Face-Auflösung bleiben außerhalb des
Benchmarkpfads.

##### Detaillierter Migrationsablauf

**Phase A – Bestand und Registry stabilisieren**

1. [~] Alle bisher gelaufenen LM-Studio-Ergebnisse, Backups und Serverlogs
   gesichert und inventarisiert halten; die fachliche Auswertung der
   gesicherten Resultate ist noch offen.
2. [~] Den abgebrochenen SampleSize-5-Lauf bewusst pausiert lassen. Nach der
   direkten Backend-Abnahme nur die noch nicht gelaufenen Modelle gezielt mit
   llama.cpp fortsetzen oder einen vollständig dokumentierten neuen Lauf
   starten; bereits gesicherte Modelle nicht blind wiederholen.
3. [~] GLM-4.7-Flash wurde im direkten, nicht gestreamten API-Pfad mit den
   Reasoning-Formaten geprüft. Der LM-Studio-Vergleich, die REAP-Abgrenzung
   und der separate Streamingtest bleiben Teil der offenen Abnahme.
4. [x] Für die vier Pipeline-Typen ist ein Variant-B-Manifest mit Seed 42,
   SampleSize 1 und je einem repräsentativen Benchmark erzeugt. Die Worker-
   und Providerläufe akzeptieren nur noch diesen vollständigen Abgleichvertrag.
5. [x] Die Gemma-Registrykorrektur ist uebernommen. Der letzte Pre-Commit-
   Prueflauf meldete `registry_tool.py validate --ci`: 0 Blocker, 0 Hinweise;
   die fokussierte Registry-Suite bestand mit 112 Tests. Eine weitergehende
   Blueprint-/Gesamtvalidierung bleibt nur dann erforderlich, wenn sich die
   betreffenden Daten oder Codepfade erneut aendern.

**Phase B – llama.cpp-Parametervertrag definieren**

1. [x] Eine explizite Zuordnung Registryfeld → llama.cpp-Argument festlegen.
2. [x] Für jedes Feld definieren, ob es statisch pro Modell, pro Serverstart oder
   pro API-Request gilt.
3. [x] Nicht abbildbare Werte nicht stillschweigend verwerfen, sondern als
   Warnung oder blockierenden Exportfehler ausweisen.
4. [~] `--reasoning-format` für GLM, GPT-OSS und weitere Reasoning-Familien als
   Providerprofil testen; die nicht gestreamten GLM-Varianten sind geprüft,
   der Streamingvergleich und die abschliessende Profilentscheidung bleiben
   offen. LM-Studio-Parserwerte werden nicht automatisch kopiert.
5. [~] JSON-Schema/Grammar, Jinja-Aktivierung, Stop-Verhalten und
   multimodale Eingaben als eigene Capability-Gates behandeln. Die relevanten
   Pfade sind getrennt, aber die Modellfamilien- und Streamingabnahme ist noch
   nicht vollständig.

**Phase C – Export statt Doppelpflege**

1. [x] `registry_tool.py` um einen report-only Export für llama.cpp erweitern.
2. [x] Ein Argumentmanifest mit Modellpfad, Build-Anforderung, Startargumenten,
   Request-Defaults und Registry-Schlüssel erzeugen.
3. [x] Ein `preset.ini` für den llama.cpp-Router erzeugen; dieses gilt
   als generiertes Artefakt und nicht als zweite editierbare Quelle. Der
   öffentliche Aufruf ist `py -3.12 src/registry_tool.py preset [PATH]`;
   `export-llama-preset` bleibt ein Kompatibilitätsalias.
4. [x] Exportierte Artefakte mit Registry-Hash, llama.cpp-Version und Zeitstempel
   versehen.
5. [~] Export-Tests für GLM-4.7, GPT-OSS, Gemma und ein normales Instruct-
   Modell sind vorhanden; explizite Golden-Files für alle vier Modellfamilien
   bleiben als reproduzierbare Exportregression offen.

**Phase D – Direkten Provider implementieren**

1. [x] `src/providers/llama_cpp_provider.py` für Start, Readiness, Modelle,
   Current-Model und Stop anlegen.
2. [x] Fremde Serverprozesse nur beenden, wenn ihre PID und Startparameter dem
   eigenen Providerlauf zugeordnet werden können.
3. [x] `run_benchmarks.py` erhält einen expliziten Provider-/Client-Kontext.
4. [x] Custom, EvalPlus, LM-Eval und Agentic verwenden dieselbe Providergrenze,
   soweit ihre API-Capabilities dies erlauben.
5. [x] Globale URL- und Parallelitätsannahmen aus `run_benchmarks.py` entfernen;
   die Legacy-Symbole bleiben nur als rückwärtskompatible Test-/Integrations-
   Fassade bestehen.

**Phase E – Verifikation und Rollout**

1. [x] Mit `llama-bench.exe` Laden, VRAM-Fit und Token-Erzeugung vorprüfen.
2. [x] Einen Server-Smoke mit einem lokalen GGUF und archiviertem stdout/stderr/
   Serverlog ausführen.
3. [~] Für GLM die Reasoning-Formate `auto`, `none`, `deepseek` und
   `deepseek-legacy` im nicht gestreamten direkten API-Pfad vergleichen.
   Der separate Streaming-Vergleich bleibt offen, weil der Benchmarkpfad für
   GLM bewusst nicht streamt.
4. [x] Pro Pipeline einen SampleSize-1-Lauf ausführen.
5. [x] Einen sequenziellen Mehrmodelllauf mit Modellauswahl, Seed, Sampling,
   Kontext, Version, GGUF-Pfad und Logs archivieren.
6. [~] Variant B ist mit einer Modellvariante je Backend vollständig über die
   vier Pipelines gelaufen: llama.cpp mit externem MTP und externem DFlash-
   Drafter, LM Studio mit Qwen3.5 Q6_K. Identischer Modell-/Template-A/B-Lauf
   und SampleSize-1-Bewertung sind dokumentiert. Der DS1000-Follow-up zeigt
   noch einen backend-spezifischen Qwen-Ausgabefehler unter LM Studio und einen
   fachlichen Generierungsfehler unter llama.cpp; dessen Ursache ist offen.
7. [x] Die aktuellen Warnungen sind nach Launcher, Pipeline, llama.cpp-
   Server, Modellarchitektur und Chat-Template klassifiziert. CLI-Argumente
   sind verbindlich; effektives UKV wird über `--kv-unified` protokolliert;
   parallele GPU-Nutzung ist kein zulässiges Setup. Die verbleibenden
   Modellwarnungen (`special_eot_id`) sind für Muse-Glimmer reproduziert und
   ohne `special_eom_id`-Meldung dokumentiert. GLM Structured Output wurde
   separat unter LM Studio und llama.cpp live geprüft; der lokale llama.cpp-
   Schema-Pfad bleibt für den getesteten GGUF-Lauf fachlich nicht bestanden.
8. [ ] Erst nach bestandener technischer und fachlicher Verifikation den
   direkten SampleSize-5- beziehungsweise vollständigen Modelllauf starten.

**Abnahmekriterien**

- Kein Benchmark verwendet implizit die Vulkan-Installation.
- Jeder Lauf weist die exakte llama.cpp-Binary, Version, Build, GGUF-Datei,
  Quantisierung und die effektiven Start-/Request-Parameter aus.
- Registry-Policy und generierte Backend-Artefakte sind reproduzierbar.
- Ein INI-/Exportfehler wird vor dem Serverstart sichtbar.
- Start, Readiness, API-Aufruf, Fehlerbehandlung und Stop funktionieren für
  mindestens zwei Modelle hintereinander.
- GLM-Reasoning liefert einen unterscheidbaren finalen Inhalt und korrekt
  zuordenbare Reasoning-Metadaten.
- Alle vier Benchmark-Pipelines bestehen den SampleSize-1-Smoke.

Die technischen Kriterien sind damit weitgehend erfüllt. Die fachliche
Abnahme bleibt offen, solange der identische Modell-/Template-A/B-Vergleich,
der GLM-Streamingtest und eine mehrmodellige Qualitätsauswertung fehlen.

Die derzeit geprüfte llama.cpp-Installation ist:

```text
C:\Program Files\llama.cpp\llama-server.exe
Version: 0.4.1-dev, build 11081, commit 161755f29
```

Der Pfad muss über `LLAMA_CPP_SERVER_EXE` überschreibbar sein. Der Standard-
API-Port des direkten Providers ist `http://localhost:8080/v1`; auch dieser
Wert muss konfigurierbar bleiben.

##### Verifikationsergebnisse 22.09.2026

- Der Structured-Output-Fix trennt LM Studio (`json_schema`) von llama.cpp.
  Beim direkten Provider wird generisch kein JSON erzwungen; ein explizites
  Profil verwendet `json_object`; bei `reasoning-format=none` wird die
  Grammatik deaktiviert.
- GLM-4.7-Flash Q3_K_S lief mit `auto`, `none`, `deepseek` und
  `deepseek-legacy` ohne Grammar-/Samplerfehler. Die Taskstatus waren
  `json_ok`, `fenced`, `json_ok`, `json_ok`; der einzelne DS1000-Test blieb
  bei 0 %, daher ist dies eine Infrastrukturverifikation und keine
  Qualitätsaussage.
- Der sequenzielle Mehrmodelllauf verwendete auf einem Port hintereinander
  `thebloke/em_german_leo_mistral@q4_k_m`,
  `unsloth/glm-4.7-flash@q3_k_s` und `qwen/qwen3-14b@q6_k`. Jeder Modellwechsel
  wurde im Runner sichtbar entladen; pro Modell entstand ein eigener
  Serverlog. Runner-stderr blieb leer, die Serverlogs enthielten keine
  Grammar-/Sampler-/Fehlermeldung.
- Der Preset-Export erzeugte 63 lokale Modellsektionen und meldete vier
  Registryeinträge ohne lokale GGUF-Datei. Die Datei ist ein abgeleitetes
  Artefakt unter `ergebnisse/llama-cpp-generated/preset.ini`, nicht die
  Quelle der Registry. Ein Router-Smoke mit `llama-server.exe
  --models-preset` akzeptierte alle 63 Sektionen und listete sie über
  `/v1/models`; es wurde dabei kein Modell geladen.
- Die bestehende Router-Datei wurde gesichert und mit den 63 Registry-basierten
  lokalen Modellsektionen zusammengeführt. Der env-only-Smoke über
  `C:\Program Files\llama.cpp\llama-server.exe` listete danach 65 Modelle,
  darunter die benutzerdefinierte `gpt-oss-20b`-Sektion und
  `unsloth/glm-4.7-flash@q3_k_s`. `llama.exe server` ist dafür nicht der
  freigegebene Produktionspfad; der direkte Provider verwendet ausdrücklich
  `llama-server.exe`.
- Die llama.cpp-HF-Cache-Prüfung wurde um Projektoren erweitert: Dateien und
  Einträge mit `mmproj` in Pfad, Dateiname oder Modell-ID werden als
  multimodale Hilfsartefakte behandelt. Für Millie ist der Hauptschlüssel
  `llmsforall/millie-35b-a3b-11gb@?` mit `experts: 64` und `max_experts: 256`
  dokumentiert; der Projektor bleibt separat.
- Ein frueherer fokussierter Testlauf mit 233 bestandenen Tests ist als
  historischer Zwischenstand zu verstehen. Beim letzten Commit-Check bestanden
  die fokussierten Registry-Tests mit 112 Tests; `validate --ci` meldete
  0 Blocker und 0 Hinweise. Gemma APEX ist mit `experts: 36` und `@mini`
  eingetragen. Die LM-Studio-/llama.cpp-Abnahme bleibt davon unabhaengig offen.

##### Verifikationsergebnisse 25.09.2026

- Variant B liegt als lokales Artefakt
  `ergebnisse/benchmark-comparison-manifest.json` vor: DS1000 (Custom),
  HumanEval+ (EvalPlus), ARC-Challenge (LM-Eval) und Agentic. Der Runner
  verweigert unvollständige Pipeline-Abdeckung, abweichenden Seed/SampleSize
  und geänderte Quell-Hashes.
- Der direkte llama.cpp-Lifecycle-Smoke wurde mit
  `unsloth/gemma-4-12b-it@q6_k` plus externem MTP und mit
  `kookiesxy/muse-glimmer-30b-ternary-quants@iq1_s` plus externem DFlash-
  Drafter durchgeführt. Die effektiven CLI-Argumente enthielten jeweils den
  korrekten `--spec-type`, die konkrete Companion-Datei und
  `draft_n_max/min/p_min`; beide Läufe beendeten alle vier Pipelines.
- Der LM-Studio-Lauf verwendete `qwen/qwen3.5-9b@q6_k` und beendete ebenfalls
  alle vier Pipelines mit demselben Manifest. Dabei wurde ein Resolverfehler
  sichtbar und behoben: Die namespaced LMS-Variante wird jetzt auf
  `lmstudio-community/qwen/qwen3.5-9b@q6_k` gebunden und nicht auf die
  separate `byteshape/qwen3.5-9b@q5_k_s`-Datei. Die Custom-Pipeline erzeugte
  danach nur noch eine Q6_K-Zeile.
- CLI-Warnungen über `LLAMA_ARG_N_PARALLEL` und
  `LLAMA_ARG_KV_UNIFIED` sind erwartetes Verhalten: Die expliziten CLI-Werte
  sind die verbindliche Ebene; der effektive Start wird mit `--parallel` und
  `--kv-unified` protokolliert. `--webui/--no-webui` wird nicht mehr erzeugt;
  der Provider verwendet `--no-ui`. Ein WebUI-Update erfolgt durch Austausch
  der llama.cpp-Binary, nicht über `lms`.
- Für neue direkte Serverstarts wird `LMS_OpenAI_AUTH_TOKEN` als
  `LLAMA_API_KEY` an den llama.cpp-Prozess bzw. als Bearer-Header an den
  LM-Studio-Client weitergegeben; der Wert wird weder Kommandozeile noch Log
  oder Manifest hinzugefügt. Der nachgerüstete Port-8082-Smoke meldete keine
  neue `security: no API key`-Warnung. Ältere append-only Logs enthalten die
  historische Warnung und dürfen nicht als Nachweis für den neuen Start
  gelesen werden.
- Die CUDA-Meldung zur Shared-Object-Initialisierung tritt nur beim
  unzulässigen parallelen LM-Studio-/llama.cpp-Betrieb auf. Sequentialisierung
  mit `LLAMA_CPP_PARALLEL=1` und `--unload-between` ist daher Teil des
  freigegebenen Testsetups; die Gemma-/Muse-Läufe liefern dafür fehlerfreie
  Sequenzbelege.
- Muse-Glimmer reproduziert in Haupt- und DFlash-GGUF die Meldung
  `special_eot_id is not in special_eog_ids`; eine `special_eom_id`-Meldung
  wurde nicht beobachtet. Der frühere PEG-/Lazy-Grammar-Fehler ist im
  append-only Log reproduziert. Nach der Korrektur (`reasoning-format none`
  und deaktivierter strikter JSON-Grammatik für Muse) lief der vollständige
  Variant-B-Smoke ohne PEG-500er. Der GLM-spezifische LM-Studio-/Lazy-Grammar-
  Fall ist noch nicht als eigener Livefall abgenommen.
- Ein eigenständiger `lms ps --json`-Aufruf beendet sich mit Exit 0 und
  leerer Prozessliste. `cli-pref.json` enthält ausschließlich
  `lastLoadedModels`, UI-Warnflags und `fetchModelCatalog`; Runtime-, Sampling-,
  UKV- oder Pfadbindungen gehen dort nicht verloren. Ein erneuter
  cli-pref-EPERM konnte in diesem Lauf nicht reproduziert werden.

##### Ausgeschlossene WindowsApps-Installation

Die frühere `$HOME\AppData\Local\Microsoft\WindowsApps\llama.exe`
war eine separate GUI-/Router-Installation mit ungeklärter Modell- und
Lifecycle-Verantwortung. Sie wurde vor Beginn dieser Migration gelöscht und
ist damit kein Backend, kein Fallback und kein Testziel. Produktiv bleibt
ausschließlich `C:\Program Files\llama.cpp\llama-server.exe`.

##### Verantwortungsgrenzen und Datenhoheit

| Bereich | Verbindliche Quelle | Rolle im neuen Workflow |
| --- | --- | --- |
| Modell-Datei | lokales GGUF unter dem gemeinsamen GGUF-Root | `llama-server.exe --model` erhält den konkreten lokalen Pfad |
| Modellbeschaffung | explizit bereitgestellte lokale GGUF-Datei | Kein automatischer Hugging-Face-Download und kein impliziter GUI-Cache im Benchmarkpfad |
| Architektur, Quant, native Grenzen | GGUF-Header und Dateiname | read-only technische Fakten für Registry und Resolver |
| Benchmark-Policy | `data/model_registry.yaml` | Runtimewerte, Sampling, Reasoning und Modellidentität |
| Prompt-/Template-Policy | `blueprint_definitions.yaml` und Template-Dateien | providerneutrale Prompt- und Stop-Policy |
| Parameterexperimente | LM-Studio-GUI und LM-Studio-Config-JSONs | Mess- und Tuning-Arbeitsplatz, nicht dauerhafte Runtime-Quelle |
| Benchmark-Inferenz | direkter llama.cpp-Server | einziges produktives lokales Backend |
| Ergebnisse und Logs | `ergebnisse/` | Laufdaten, stdout/stderr, Serverlogs und Auswertung |

LM-Studio-JSONs bleiben Runtime-Artefakte. Ihre Werte dürfen nur über einen
expliziten und überprüfbaren `registry_tool.py`-Schreibpfad in die Registry
übernommen werden. Ein normaler Registry-Sync darf keine stillen Rückschreibungen
oder Überschreibungen auslösen.

##### Zielworkflow für Modellparameter

1. GGUF-Datei im gemeinsamen Modellroot bereitstellen und mit `registry_tool.py`
   entdecken, technisch prüfen und unter `publisher/model@quant` einordnen.
2. Dasselbe GGUF bei Bedarf in LM Studio laden, um `context_length`, K-/V-KV-
   Quantisierung, Unified KV Cache, GPU-Offload, Parallelität und VRAM-Verbrauch
   praktisch zu testen.
3. Einen stabilen Parameterstand mit einem kleinen reproduzierbaren Test prüfen;
   GUI-Werte und LM-Studio-Config-JSON dabei nur als Beobachtung bzw. Quelle
   für einen ausdrücklich angeforderten Import verwenden.
4. Die bestätigten Werte mit dem passenden expliziten `registry_tool.py`-Pfad
   in `model_registry.yaml` übernehmen und anschließend `validate --ci` sowie
   die fokussierten Registry-Tests ausführen.
5. `run_benchmarks.py` liest danach ausschließlich die lokale Registry-Policy
   und übersetzt sie in llama.cpp-Start- und Request-Parameter.

Der Workflow trennt damit experimentelles Tuning von reproduzierbarer
Benchmarkausführung. Ein späteres Update der llama.cpp-Binary ändert nicht
automatisch die Registrywerte; die Parameter müssen nach einem Backend-Update
gezielt erneut validiert werden.

##### Umsetzungsphasen

1. **Direkten Provider definieren**

   - [x] Die unabhängige Binary unter `C:\Program Files\llama.cpp` und ihre
     CUDA-Erkennung mit `--version` und `--help` prüfen.
   - [x] Die WindowsApps-CLI wurde aus dem Scope entfernt; ein Test gegen
     Hugging-Face-/Router-Pfade ist nicht Teil der Migration.
   - [x] Version, Build, Commit, Modellpfad, Port und Logpfad des verbindlichen
     CUDA-Backends werden für jeden direkten Lauf reproduzierbar erfasst.
   - [x] `src/providers/llama_cpp_provider.py` als klar benannten Provider
     anlegen; `unsloth_server_provider.py` nicht als neue Zielarchitektur
     weiterführen, sondern nur für Kompatibilität oder Migration erhalten.
   - [x] Provider-Konfiguration für `LLAMA_CPP_SERVER_EXE`, `LLAMA_CPP_API_BASE`,
     `LLAMA_CPP_MODEL_ROOT` und einen eigenen Logpfad festlegen.
   - [x] Start, Readiness, Current-Model, Stop und Fehlerzustände im
     Provider-Lifecycle kapseln. Ein fremder Serverprozess darf nicht ohne
     ausdrückliche Konfiguration beendet werden.

2. **Registry-Runtime in llama.cpp-Argumente übersetzen**

   - [x] `context_length` auf `--ctx-size` abbilden und native GGUF-Grenzen
     weiterhin fail-closed prüfen.
   - [x] `k_cache` und `v_cache` auf `--cache-type-k` und `--cache-type-v`
     abbilden; `useUnifiedKvCache` nur übernehmen, wenn die aktuelle Binary
     die dafür vorgesehene llama.cpp-Option unterstützt.
   - [x] Registry-Sampling und Reasoning-Policy in Request- bzw. Template-
     Parameter überführen; keine zufälligen GUI-Defaults des Servers verwenden.
   - [~] Für direkte llama.cpp-Aufrufe `--reasoning-format` als explizite
     Provider-Option modellieren. `none`, `deepseek` und `deepseek-legacy`
     sind für GLM-4.7 im Nicht-Streamingpfad verglichen; der separate
     Streamingvergleich und die abschliessende Auswahl bleiben offen. Die
     Auswahl darf nicht stillschweigend aus dem LM-Studio-Reasoning-Parser
     übernommen werden.
   - [x] Prüfen, ob `llama-server.exe` dieselbe Reasoning-Format-Option wie
     `llama-cli.exe` anbietet und wie sie in der OpenAI-kompatiblen API die
     Felder `message.content` und `message.reasoning_content` beeinflusst.
   - [x] Provider-Optionen wie GPU-Layer, Flash Attention, Jinja, Parallelität,
     Batch- und Offload-Regeln als expliziten Vertrag abbilden und durch den
     `llama-server.exe --help`-Vertrag prüfen; sie werden nicht aus bloßen
     Modellnamen abgeleitet.

3. **Runner auf expliziten Provider-/Client-Kontext umstellen**

   - [x] `run_benchmarks.py` erhält einen konkreten Client-Kontext statt einer
     global importierten `API_BASE`.
   - [x] Alle Pipelines (Custom, EvalPlus, LM-Eval und Agentic) beziehen ihre
     Base-URL und Authentifizierung aus diesem Kontext.
   - [x] `model_manager.py` bleibt Factory und Kompatibilitätsfassade, ist aber
     nicht mehr die versteckte Quelle für providerabhängige URL-Annahmen.
   - [x] Chat- und Text-Completions bleiben capability-gesteuert; ein Provider
     darf nicht stillschweigend so behandelt werden, als unterstütze er beide.
   - [x] `num_parallel` wird durch Provider-Capabilities und optional einen
     Registry-Wert begrenzt. Die aktuelle Policy wünscht bei
     `SampleSize <= 5` genau 1 und sonst 4 parallele Anfragen; die
     Provider-Capability darf diesen Wert weiter reduzieren.

4. **Registry- und LM-Studio-Workflow entkoppeln**

   - [x] Modellauflistung und GGUF-Auflösung für den direkten Provider über den
     gemeinsamen `LocalModelResolver` führen; die Benchmarkauswahl darf nicht
     von einer aktuellen LM-Studio-Serverliste abhängen.
   - [~] `registry_tool.py` so erweitern oder präzisieren, dass der Import von
      LM-Studio-Testwerten für `context_length`, K-/V-Quantisierung, UKV und
      MoE-`experts` explizit, nachvollziehbar und feldweise kontrolliert
      erfolgt. Kontext- und Expertenwerte können bereits gezielt importiert
      werden; die Gesamtpruefung der Feldhoheit fuer K-/V-Quantisierung, UKV
      und providerabhaengige Werte steht noch aus. Die Gemma-Daten sind geklaert.
   - [~] Providerneutrale Registry-Felder von reinem LM-Studio-Runtimezustand
     trennen. Die Grundgrenze ist dokumentiert, die vollständige Feldmatrix
     für llama.cpp, LM Studio und künftige Provider bleibt zu prüfen. Nicht
     jeder GUI-Wert darf als llama.cpp-Policy gespeichert werden.
   - [x] Hilfe und Dokumentation auf den neuen Ablauf umstellen: LM Studio
     optimiert, `registry_tool.py` schreibt nach Review, llama.cpp benchmarked.

5. **Verifikation und Vergleichbarkeit**

   - [x] Mit `llama-bench.exe` einen technischen Preflight für
     `thebloke/em_german_leo_mistral@q4_k_m` ausführen. Build 11081 meldet
     CUDA und die RTX 5060 Ti mit 16 283 MiB; stdout, stderr, Version und
     Geräteliste liegen unter `ergebnisse/llama-cpp-pipeline-smoke-20260921/`.
   - [x] Einen direkten llama.cpp SampleSize-1-Smoke für Custom/DS1000,
     EvalPlus/HumanEval+, LM-Eval/ARC-Challenge und Agentic mit festem Modell,
     Seed 42, Kontext-/Sampling-Registrywerten und getrennten Logs ausführen.
     Alle vier Pipelines beendeten den Lauf; DS1000 und HumanEval+ erzielten
     im Einzelfall 0 %, ARC-Challenge 0 und Agentic 0. Der Lauf ist damit ein
     Lifecycle-/API-Smoke, kein Qualitätsbaseline.
   - [x] Einen LM-Studio/llama.cpp-Vergleich nur als Backend-Kompatibilitäts-
     test durchführen; der sequenzielle technische Probe-Lauf und der
     identische Modell-/Template-Livevergleich mit gleichen Requests sind
     dokumentiert. Variant B deckt je eine Pipeline ab und lief auf beiden
     Backends mit demselben Manifest.
   - [~] Für GLM-4.7 einen nicht gestreamten A/B-Test mit `--reasoning-format auto`,
     `deepseek`, `deepseek-legacy` und `none` durchführen und jeweils
     finales JSON bzw. Code sowie Reasoning-Metadaten prüfen; dieser Teil ist
     abgeschlossen, ein separater Streaming-Test bleibt bewusst offen.
   - [x] Danach den technischen Mehrmodelllauf sequenziell über `llama-server.exe`
     ausführen. Für jedes Modell werden Startargumente, Serverversion, GGUF-
     Pfad, Registry-Schlüssel, stdout, stderr und Serverlog archiviert.
   - [x] Fehler und Warnungen sind getrennt nach Launcher, Pipeline, llama.cpp-
     Server, Modellarchitektur und Chat-Template klassifiziert; CLI-Argumente
     sind die verbindliche Ebene, UKV wird als effektives CLI-Flag protokolliert,
     LM Studio wird mit `LMS_OpenAI_AUTH_TOKEN` authentifiziert, und parallele
     LM-Studio/llama.cpp-GPU-Nutzung ist kein zulässiges Testsetup. Muse-Glimmer
     reproduziert `special_eot_id` in Haupt- und DFlash-GGUF, aber keine
     `special_eom_id`-Meldung. Der frühere PEG-/Lazy-Grammar-Fehler ist im
     append-only Log reproduziert und nach `reasoning-format none` sowie
     deaktivierter strikter JSON-Grammatik im vollständigen Smoke behoben.
     GLM JSON-Structured-Output und Streaming sind als separate Livefälle
     unter LM Studio sowie llama.cpp geprüft; das Ergebnis und die Grenzen des
     strikten llama.cpp-Schema-Pfads sind dokumentiert.

6. **Abnahme und laufende Pflege**

   - [x] Provider-, Registry- und Runner-Tests mit einer Fake-`llama-server`
     bzw. HTTP-Testdoppelung ohne echte VRAM-Last ausführen.
   - [x] Einen echten lokalen Server-Smoke mit der installierten Binary und
     einem lokalen GGUF durchführen. Der vollständige Einmodell-Pipeline-Smoke,
     der externe MTP-/Drafter-Smoke und der technische sequenzielle Mehrmodell-
     lauf sind abgeschlossen.
   - [ ] Nach jedem llama.cpp-Update `--version`, `--help`, `llama-bench`,
     einen Modell-Smoke und die Registry-/Template-Tests wiederholen.
   - [x] Die Zielarchitektur in `docs/Architecture, Flow & ChangeLog_en.md`
     und README um den direkten Provider und die beiden GGUF-Ablagen ergänzen.

##### Bewusste Nichtziele

- Unsloth Studio wird nicht als zusätzlicher Lifecycle- oder Inferenz-Proxy
  in den Runner eingebaut.
- LM Studio wird nicht zur produktiven Benchmark-Quelle für aktuelle
  Modellzustände erklärt.
- `llama-bench.exe` ersetzt keine fachlichen Coding-, Math- oder Agentic-
  Benchmarks.
- Ein Binary-Update wird nicht automatisch als Beweis für identische Scores,
  Templates oder Runtimeparameter behandelt.
- API-, GUI- und Serverparameter werden nicht ungeprüft vermischt; jede
  dauerhafte Übernahme erfolgt über die Registry und die bestehenden Gates.
- Der LM-Studio-Menüpunkt „llama.cpp Arguments Override“ ist ein lokales
  Diagnose- und Tuningwerkzeug. Seine Werte sind weder automatisch
  Registrywerte noch ein Beleg dafür, dass die direkte llama.cpp-Binary
  dieselben Defaults verwendet.

### Benchmark- und Qualitaetsverifikation

- [x] Task-Manifeste fuer die tatsaechlich verwendeten Code-Benchmark-Datensaetze erzeugen und auffaellige Aufgaben vor dem naechsten Referenzlauf bewerten. Das Manifest `ergebnisse\\task_manifest.json` enthaelt DS1000 (887 Aufgaben) und CoderEval (12 Aufgaben), beide mit SHA-256 und ohne Injection-Warnungen.
- [x] SampleSize-1-Smoke der Workerpfade ausfuehren; der bereits erfolgreiche
  direkte llama.cpp-Pipeline-Smoke ersetzt diese Worker-Abnahme nicht.
- [x] Variant-B-Manifestvertrag implementieren: `src/comparison_manifest.py`
  und `src/prepare_comparison_manifest.py` erfassen DS1000, HumanEval+,
  ARC-Challenge und Agentic mit Auswahl-IDs/Task-Limit, Seed, Quellenhashes
  und Paketversionen. `run_benchmarks.py --comparison-manifest` erzwingt die
  Abdeckung aller vier Pipelines.
- [x] Variant-B mit dem externen Gemma-MTP-Bundle und dem externen
  Muse-DFlash-Bundle sequentiell live ausführen; Companion-Pfad, Spec-Type,
  Draft-Limits, Reasoning-/Structured-Output-Modus und effektive CLI-Werte
  archivieren.
- [x] Einen sequenziellen LM-Studio/llama.cpp-Kompatibilitaetsvergleich mit
  identischem Modell, System-/Userprompt, Sampling, Seed, Kontext und Request
  ausfuehren. Der Qwen-Lauf ist in
  `docs\\Developer-Docs\\Backend-Compatibility-and-SampleSize-1-Verification_2026-09-25.md`
  dokumentiert.
- [x] GLM-4.7 unter LM Studio mit JSON-Schema-Structured-Output sowie im
  OpenAI-kompatiblen und nativen REST-Streamingpfad pruefen; der GLM-
  Streamingvergleich mit llama.cpp ist ebenfalls dokumentiert.
- [x] Manifest- und Worker-Funktionen mit Ruff, Python-3.12-Syntaxcheck und fokussierten Pytest-Tests verifizieren (42 Tests bestanden).
- [~] Die fachliche Bedeutung der SampleSize-1-Scores bewerten und technische
  Smoke-Scores von Qualitaetswerten trennen. Die Bewertung verwirft DS1000-
  Nullen mit Harness-/Extraktionsfehlern als Qualitaetsbaseline; der neue
  gleiche-Sample-Qwen-Vergleich zeigt zusaetzlich backendabhaengige
  Reasoning-/Generierungsausgaenge, die noch fachlich geklaert werden muessen.
- [~] DS1000-Qwen-Folgepruefung: LM Studio endete trotz `thinking=False` und
  `max_tokens=8192` reasoning-only; llama.cpp lieferte finalen, aber am
  Harness scheiternden Code. Reasoning Budget Message und LMS-Templatepfad
  kontrolliert isolieren, bevor die Nullwertung als Modellqualitaet gilt.
- [ ] Die fachliche Qualitaet ueber mehrere geeignete Modelle und die
  Kategorien Coding, Math und Agentic mit festgelegten Sampling- und
  Reasoningprofilen auswerten; dafuer ist ein groesseres Sample erforderlich.
- [x] Den strengen mypy-Bestand systematisch bereinigt (erledigt 23.12.2026:
  `python -m mypy .` blockierend in CI (`ci.yml`, `review.yml`) und
  pre-push/pre-review; 0 Fehler im Vollbaum, 61 gepruefte Dateien;
  `pyproject.toml` `strict = true`, `exclude` enthaelt `^scripts/`
  (datierte Einweg-Skripte, Ruff prueft sie weiter), Skripte ausgeschlossen).
- [ ] Nach Abschluss die Ergebnisse, die Entscheidung zur Score-Neutralitaet
  und die Abgrenzung zum pausierten SampleSize-5-Lauf in `ergebnisse/`
  dokumentieren.

#### Verifikationsstand 2026-09-25

- Manifest-Lauf: `py -3.12 src\\prepare_task_manifests.py --input DS1000=simple_evals\\data_science.jsonl --input CoderEval=simple_evals\\codereval_selfcontained.jsonl --output ergebnisse\\task_manifest.json`; 887 bzw. 12 Aufgaben, 0 Warnungen.
- Worker-SampleSize-1: direkter llama.cpp-Server auf Port 8081, Modell `lmstudio-community/qwen/qwen3.5-9b@q6_k`, Seed 42; DS1000, CoderEval, HumanEval+ und MBPP+ liefen durch. Die vier Ergebnisse sind technische Lifecycle-/Worker-Smokes und keine Qualitaetsbaseline.
- Backend-Probe: gleicher Qwen3.5-Q6_K-GGUF, Prompt, Sampling, Seed und 32K-Kontext in LM Studio und llama.cpp; beide lieferten `COMPAT_OK`, Reasoning-Tokenisierung und Laufzeit unterschieden sich. Die GPU wurde sequenziell verwendet.
- Identischer A/B-Lauf erweitert: expliziter Systemprompt, `max_tokens=1024`,
  Non-Streaming und OpenAI-SSE lieferten unter beiden Backends `COMPAT_OK` mit
  `finish_reason=stop`. Ein Vorlauf mit 256 Tokens zeigte, dass Qwen das
  Budget vollstaendig fuer Reasoning verbrauchen kann.
- GLM-Livefall: LM Studio lieferte unter `response_format=json_schema` ein
  parsebares und schema-konformes JSON ohne Lazy-Grammar-Fehler. Der native
  LM-Studio-Stream lief von `chat.start` bis `chat.end`; der OpenAI-SSE-
  Vergleich mit llama.cpp lieferte in beiden Modi `GLM_STREAM_OK`.
- Fachliche Score-Bewertung: Qwen 3/4, Gemma-MTP 2/4 und Muse-DFlash 0/4
  sind bei `sample_size=1` nur technische Einzelbeobachtungen. Die DS1000-
  Nullen enthalten Harness-/Extraktionsfehler und werden nicht als
  Modellqualitaet interpretiert.
- DS1000-Follow-up mit Qwen3.5 Q6_K, Seed 42 und `max_tokens=8192`: LM Studio
  erreichte im Stream das Ausgabelimit ohne finalen Content und lieferte auch
  im vor der Retry-Korrektur ausgefuehrten Non-Streaming-Retry nur Reasoning
  (Score 0, 163.1 s). llama.cpp lieferte finalen Code ohne Reasoning (Score 0),
  der am Harness mit Matrixform 5x5 statt 3x5 scheiterte (1.21 s). Die lokale
  LMS-JSON enthaelt einen Coding-Systemprompt, aber weder `reasoning_effort`
  noch `preserve-thinking`/`reasoning-budget-message`; das GUI-Feld kann daher
  ausserhalb dieser JSON liegen. Die Ursache ist nicht abschliessend isoliert.
- DS1000-Requestpfad: ein identischer Non-Streaming-Retry wird nun
  uebersprungen, wenn der Stream bereits abgeschnitten ist oder das
  Ausgabelimit erreicht hat; nicht abgeschnittene leere Streams behalten den
  einmaligen Fallback. Fokustest deckt beide Faelle ab.
- SampleSize 5 bleibt pausiert, bis die technische Evidenz und die offene Warnungs-/Kompatibilitaetsbewertung fachlich abgenommen sind.

#### Verifikationsstand 2026-09-26

- `registry_tool.py sync --import-lms-settings` hat fuer
  `unsloth/lfm2.5-8b-a1b@mxfp4` und `liquidai/lfm2.5-8b-a1b@q6_k` jeweils
  `experts: 16` sowie DSpark mit demselben externen Helper uebernommen. Die
  explizite LMS-Auswahl `draftDsparkSidecar` ist massgeblich; die GGUF-
  Architekturmetadaten des Helpers bestimmen nicht die Laufzeitmethode.
- Beide Varianten liefen sequenziell mit llama.cpp, SampleSize 1, Seed 42,
  Parallelitaet 1 und temporaerem Kontext 16K durch Custom/DS1000, EvalPlus/
  HumanEval+, LM-Eval/ARC-Challenge und Agentic. Die effektiven Serverlogs
  bestaetigen `draft-dspark`, den gemeinsamen Sidecar-Pfad sowie
  `n_max=3`, `n_min=0`, `p_min=0`; der Preset-Export setzt fuer beide
  `lfm2moe.expert_used_count=int:16`.
- Die Einzel-Scores beider Varianten waren DS1000 0, HumanEval+ 0,
  ARC-Challenge 0 und Agentic 1. Diese vier Einzelaufgaben sind ausschliesslich
  technische Smoke-Belege und keine Qualitaetsbewertung.
- Die LM-Studio-Livepruefung bleibt offen. `lms ps` meldete keinen aktiven
  Modellprozess; `lms load --help` bietet Draft-Simple und MTP, aber keinen
  DSpark-Load-Schalter. Der API-/GUI-Lauf muss daher mit einem in der GUI
  geladenen DSpark-Modell fortgesetzt werden.
- Beim IdentityLink-Testlauf wurde ausserdem die Dateievidenz vereinigt:
  ein widerspruechlicher LMS-Dateipfad verhindert weiterhin den Config-/Runtime-
  Join, loescht aber nicht mehr eine unabhaengig eindeutige Registry-GGUF- oder
  konkrete LMS-Pfadevidenz. Verifikation: Registry- und Speculative-Suite
  177 Tests bestanden, Ruff sauber, `validate --ci` mit 0 Blockern und
  0 Hinweisen.

### Abgeschlossener Plan: konfigurierbarer GGUF-Modellroot

Ziel war eine reproduzierbare Modell-Dateiaufloesung, die den neuen
dedizierten Modellroot bevorzugt, bestehende Installationen mit dem alten
LM-Studio-Pfad weiterfindet und Windows-Junctions nicht doppelt bewertet.

Umsetzung:

1. `src/model_paths.py` definiert die zentrale Root-Reihenfolge. Standardmaessig
   gilt `D:\LLM-Modelle\models` vor `~\.lmstudio\models`.
2. `GGUF_MODEL_ROOT` ist der provider-neutrale Einzelroot-Override;
   `UNSLOTH_MODEL_ROOT` und `LMSTUDIO_MODELS_DIR` bleiben kompatibel.
3. `LocalModelResolver`, `registry_tool.py`, `run_benchmarks.py` und der
   Unsloth-Provider verwenden dieselbe Aufloesung. Bei identischer Modell-ID
   gewinnt der erste Root; kanonische Pfade deduplizieren Junction-Treffer.
4. Der bestehende `MODELS_CACHE`-Anker bleibt fuer isolierte Registry-Tests
   erhalten, waehrend die Standardpfade automatisch mehrroot-faehig sind.
5. README und Architektur-Dokumentation beschreiben Prioritaet, Override,
   Fallback und Junction-Verhalten.

Verifikation: fokussierte Resolver-Tests, Python-3.12-Syntaxpruefung, Ruff
und anschliessend die Registry-/Gesamttests werden nach der Dokumentations-
und Integrationsaenderung erneut ausgefuehrt.

## Verifikation vor Commit

```powershell
py -3.12 -m pytest tests\test_task_manifest.py tests\test_sandbox_worker.py tests\test_custom_benchmark_io.py -q --basetemp=pytest\artifacts\manual
py -3.12 -m ruff check src\task_manifest.py src\prepare_task_manifests.py src\sandbox_worker.py tests\test_task_manifest.py tests\test_sandbox_worker.py
py -3.12 -m py_compile src\task_manifest.py src\prepare_task_manifests.py src\sandbox_worker.py
py -3.12 src\registry_tool.py validate --ci
```

Bei Backendänderungen folgt ein SampleSize-1-Smoke mit dem produktiven
`llama-server.exe`; LM Studio wird nur für den separaten
Kompatibilitätsvergleich gestartet. Der grössere direkte SampleSize-5-Lauf
bleibt bis zur fachlichen Abnahme pausiert.

## KV-Paarvertrag, Generierungsgrenzen und Pfadmigration (29.09.2026)

- [x] Registry nach `data/model_registry.yaml` und bisherigen Dokumentationsbaum
  nach `docs/` migrieren; vorhandenen `docs/keystone`-Inhalt erhalten.
- [x] Verbraucher, Tests, Hooks, Tool-Konfiguration und Dokumentationsverweise
  anpassen; Dateisicherung und inhaltsidentische Registry-Migration prüfen.
- [x] Gemeinsamen KV-Paarresolver integrieren: Summe K+V bis 12 Bits ergibt
  `q4_0/q4_0`, darüber `q8_0/q8_0`; Gleichstand wird abgerundet.
- [x] JSON-/Registry-/Preset-/Provider-Grenzen prüfen und lokale abgeleitete
  Dateien mit ausschließlich diesen Paaren aktualisieren.
- [x] Lange Ausgabe-Wiederholungen während Streaming abbrechen und exakte
  Reasoning-Usage gegen die gewählte Grenze prüfen, ohne automatischen Retry.
- [x] Vollständige Testsuite und unabhängiger Nachreview für den aktuellen
  Stand; Git-Hooks werden bei Commit und Push ausgeführt.

GPU-, Lade- und Generierungsläufe bleiben gemäß Benutzerentscheidung ausgeschlossen.

## Prompt-, Modell- und Sampling-Empfehlungen (Review 19.10.2026)

Status: Punkte 1 bis 5 sind seit 19.10.2026 umgesetzt; Punkt 6 (kleine
Evaluation) ist offen. Die Sampling-Policy ist in
`docs/Benchmark-Sampling-Policy_en.md` dokumentiert, die Modellkandidaten in
`docs/Model-Kandidaten-Benchmark_en.md`. Dieser Abschnitt enthält weiterhin
**keine gemessenen** Qualitäts-, Kosten- oder Latenzergebnisse. Zahlen zu
Geschwindigkeit und Modellwahl sind Hypothesen für den unten beschriebenen
Vergleich. Die historische DS1000/Qwen-Beobachtung bleibt ein technischer
Einzelfall und keine Qualitätsbaseline.

### 1. Task-YAML-Sampling bei LM-Eval erhalten

`lm_eval_tasks/minerva_math500/minerva_math500.yaml` und
`lm_eval_tasks/hellaswag_gen.yaml` setzen `do_sample: false` und
`temperature: 0.0`. Der Runner baut aber aus `evaluation_parameters` ein
`--gen_kwargs`; überlappende Werte wie `temperature` überschreiben damit die
Task-`generation_kwargs`. `do_sample` wird in der aktuellen Liste der
übernommenen Requestparameter nicht geführt. Die effektive Kombination aus
Task-YAML, Kategorieprofil und Backend muss deshalb im Requestmanifest
ausgewiesen werden; aus der statischen Überschreibung der Temperatur allein
folgt noch kein gemessener Zufallslauf.

Belegstellen: `src/benchmark_config.py:126-161`,
`src/run_benchmarks.py:1572-1589`,
`lm_eval_tasks/minerva_math500/minerva_math500.yaml:10-14` und
`lm_eval_tasks/hellaswag_gen.yaml:18-23`.

Empfehlung:

1. Die effektiven Parameter in einem Laufmanifest ausweisen und nicht nur die
   Werte aus Registry, Kategorie oder YAML dokumentieren.
2. Eine klare Priorität festlegen: explizite, benchmarkrelevante
   Taskvorgaben (zum Beispiel deterministische Multiple-Choice-Aufgaben)
   bleiben maßgeblich; Modell- und Kategorieprofile ergänzen nur nicht
   festgelegte Parameter.
3. Falls ein konkretes Reasoning-Modell eine abweichende Samplingregel
   benötigt, diese als ausdrücklich benannte Kompatibilitätsvariante führen
   und nicht stillschweigend mit dem deterministischen Tasklauf vermischen.
4. Die gespeicherte Ergebniszeile muss das tatsächlich gesendete
   `temperature`, `top_p`, `do_sample`, Tokenlimit und Thinking-Profil
   enthalten.

Bei der vorangegangenen statischen Sichtung der lokalen Registry waren von
67 Einträgen 57 Samplingprofile ungeklärt und bei 10 Einträgen kein
Samplingstatus angegeben. Diese Momentaufnahme ist vor einer Evaluation gegen
die dann aktive `data/model_registry.yaml` zu erneuern. Unbelegte Samplingwerte
sollen offen bleiben, statt durch scheinbar präzise Zahlen ersetzt zu werden.

### 2. Reasoning und Ausgabelimits nach Aufgabe und Modell wählen

Die Kategorie-Defaults in `src/benchmark_config.py` setzen derzeit Coding auf
`temperature=0.2`, `top_p=1.0`, `max_tokens=4096`, Math auf `0.7/0.95`,
Knowledge auf `0.6/1.0` und Agentic auf `0.6/0.95`. Im globalen
`--thinking`-Lauf greift stattdessen ein pauschales Thinking-Profil mit
`temperature=0.6`, `top_p=0.95` und `max_tokens=8192`. Ein einziger Schalter
und ein gemeinsames Profil können einfache Auswahlaufgaben unnötig verlangsamen
und zugleich anspruchsvollen Aufgaben ein ungeeignetes Ausgabe- oder
Reasoningbudget geben.

Belegstellen: `src/benchmark_config.py:126-161` und die Zusammenstellung der
effektiven Kategorie-/Thinkingparameter in `src/benchmark_config.py:500-530`.

Empfehlung:

- Thinking für konkrete Modell-/Aufgabenprofile aktivieren, nicht allein
  anhand eines globalen Laufschalters. Die Profile müssen die nachweislich
  unterstützten Parameter des jeweiligen Modells und Providers nennen.
- `max_tokens` als Grenze der erzeugten Ausgabe passend zur erwarteten Antwort
  wählen. Ein separates `max_thinking_tokens`- oder
  `reasoning_effort`-Feld nur verwenden, wenn der betreffende Backendpfad es
  unterstützt und im effektiven Request bestätigt.
- Für einfache Klassifikation und kurze, automatisch ausgewertete Antworten
  zuerst ein kleines Instruct-Profil mit kurzem Ausgabeformat prüfen.
  Zusätzliches Reasoning ist erst gerechtfertigt, wenn der gepaarte Test einen
  Qualitätsgewinn zeigt, der die längere Laufzeit und Tokenzahl trägt.
- Bei mehrstufiger Mathematik, schwierigem Code und Tool-Planung ein stärkeres
  Reasoningprofil als Challenger aufnehmen. Das sichtbare Ausgabeformat soll
  dabei weiterhin knapp und maschinenlesbar bleiben; keine Aufgabe soll
  sichtbare Gedankengänge anfordern.
- Bei OpenAI-API-Vergleichen `reasoning.effort` und `text.verbosity` getrennt
  behandeln. Diese API-Felder sind nicht automatisch auf llama.cpp- oder
  LM-Studio-Requests übertragbar. Auch bei OpenAI muss das konkrete Modell die
  gewählte Einstellung unterstützen.

Die alte DS1000/Qwen-Notiz in diesem Dokument berichtet, dass ein Lauf das
Ausgabelimit mit Reasoning-Ausgabe erreichen konnte, ohne brauchbaren finalen
Code zu liefern. Das belegt ein Budget-/Harness-Risiko für diesen Lauf, aber
weder einen allgemeinen Qwen-Fehler noch einen Qualitätsvergleich.

### 3. Ausgabeformat und Aufgabenvertrag in Prompts eindeutig machen

In `src/custom_benchmark.py` verlangt der CoderEval-Grundprompt Code ohne
Zusatztext. Der Thinking-Zusatz fordert dagegen einen Python-Codeblock. Der
Parser kann gefenceten Code extrahieren; es ist daher eine unnötige
Ausgabeform-Mehrdeutigkeit, aber kein belegter Scorefehler. Beim DS1000-Prompt
wird außerdem ein Funktionsname angefügt, sobald `entry_point` gesetzt ist.
Die Instruktion sollte dem tatsächlichen Einfügepunkt und der erwarteten
Aufgabenform folgen.

Belegstellen: `src/custom_benchmark.py:1186-1206` für die Codeextraktion und
`src/custom_benchmark.py:1974-2002` für den Thinking-Zusatz sowie die beiden
Promptbuilder.

#### Konkrete Rewrite-Beispiele

**CoderEval – bisherige zusammengesetzte Anweisung:**

````text
Complete the following Python function. Output only the function code, no additional text.
...
IMPORTANT: You may reason during your thinking phase, but your FINAL answer must contain ONLY the complete Python code inside a single ```python code block. No explanations, no prose, no commentary.
````

**Vorschlag:**

````text
Complete the Python function below.
Return exactly one Python code block containing the complete function, including its required signature. Put no explanation or other text outside the block. Preserve the task's required interface and use the provided context and tests as constraints.

Required function name: {entry_point}

Task:
{prompt}
````

`Required function name` nur ausgeben, wenn der Task einen `entry_point`
mitliefert. Die einzelne klare Formatregel ersetzt die bisherige Kombination
aus „nur Code“ und einer später ergänzten Fence-Regel.

**DS1000 – bisherige Anweisung:**

````text
Complete the following Python code. Only output the code, no additional text.
Return the missing solution, do not repeat the provided imports or input setup, and define the output variable(s) requested by the task.
...
Create the function `{entry_point}`.
````

**Vorschlag:**

````text
Solve the task using the supplied code context.
Return exactly one Python code block containing only the missing solution code. Put no explanation outside the block. Reuse the provided imports, setup, and variables; do not repeat them. Produce the outputs and interface requested by the task. Define `{entry_point}` only when the task's expected interface requires that function; otherwise return the statements or variables the task requests.

Task:
{prompt}
````

Der Harness bleibt maßgeblich für die konkrete Schnittstelle: der Rewrite
verlangt nicht pauschal eine neue Funktion, wenn der Task stattdessen eine
Einfügelösung oder bestimmte Ergebnisvariable erwartet.

Für Multiple-Choice-Aufgaben wie HellaSwag kann der bereits klare
Antwortvertrag noch als strikte Parse-Regel formuliert werden:

````text
Choose the best ending. Return exactly one uppercase letter: A, B, C, or D.
Do not include an explanation, punctuation, or any other text.
````

Taskdaten und Auswahloptionen bleiben unverändert; die Formulierung macht nur
die maschinell erwartete Ausgabe unmissverständlich.

### 4. Blueprint-Wirkung und plattformspezifische Hinweise trennen

Die versionierten Prompts in `data/blueprint_definitions.yaml` werden in
LM-Studio-Artefakte assembliert. Die Benchmarkrequests verwenden überwiegend
die aufgabenspezifischen Prompts und Einstellungen direkt. Eine Änderung des
Blueprints ist deshalb nicht automatisch eine Änderung der Benchmarkprompts
oder ein Grund, eine Scoreänderung zu erwarten. Interaktive Blueprint- und
Benchmarkpfade müssen getrennt beurteilt werden.

Belegstellen: `src/assemble_blueprint.py:1-12` beschreibt die Erzeugung von
LM-Studio-Systemprompts und Templates; die auffälligen Vorgaben stehen in
`data/blueprint_definitions.yaml:247` und `data/blueprint_definitions.yaml:288-290`.

- Bei `gptoss_reasoning_level` liefern `full`, `medium` und `minimal` derzeit
  alle `Reasoning: medium`. Die Auswahlstufe reduziert das Reasoning also
  nicht. Die Stufen erst nach einer modellgerechten Definition unterschiedlicher
  Werte als Kosten-/Latenzregler behandeln.
- Die Coding-Hinweise nennen unter Windows `sed` für globale Ersetzungen.
  Durch PowerShell- oder Python-Beispiele ersetzen oder als shellabhängige
  Alternative kennzeichnen.
- Blueprint-Rewrites nicht in Taskprompts kopieren, wenn damit persistente
  LM-Studio-Prompts und Benchmarkrequests unabsichtlich gekoppelt würden.
  Beide Ausgabewege mit ihrem jeweils effektiven Prompt protokollieren.

### 5. Modellwahl nach Aufgabenwert und gemessenem Aufwand abstufen

Die folgenden Modell-IDs sind Kandidaten für den lokalen Vergleich, keine
verifizierten Empfehlungen und keine gemessenen Gewinner. Verfügbarkeit,
vollständige Quantisierungsidentität, Modellunterstützung und Toolfähigkeit
müssen vor einem Lauf anhand der aktiven Registry und Backendmetadaten
bestätigt werden.

Die Benchmarkpolicy liegt in der lokalen `data/model_registry.yaml`; die
vorgeschlagenen Kandidaten sind vor einem Lauf dort auf vollständige
Identität und Profilstatus zu prüfen. Die aktuellen Registryzeilen sind
maschinenlokal und damit keine versionierte Quellreferenz.

Die ursprünglich vorgeschlagenen Kandidaten
`ibm-granite/granite-4.0-h-tiny@q8_0` und `unsloth/glm-4.7-flash@q3_k_s` sind
**verworfen**: sie haben die händischen LM-Studio-Tests nicht bestanden. Ein
Benchmarklauf würde dort Fehlverhalten messen, nicht Modellqualität.

Aktuelle Kandidaten, abgeleitet aus den im LM-Studio-Interface angehefteten
Modellen (Auge = Vision, Hammer = agentic Tool-Use, Gehirn = Reasoning). Die
vollständige Liste mit Prüfkriterien und lokalem Verfügbarkeitsstand steht in
`docs/Model-Kandidaten-Benchmark_en.md`:

- `qwen/qwen2.5-coder-14b-instruct@q5_k_m`: instruct-Kontrollmodell für die
  Coding-Klasse (14B, kein Vision/Tool-Use/Thinking).
- `unsloth/phi-4@q5_k_m`: Reasoning-Challenger für Mathematik und Aufgaben,
  bei denen mehrere Denkschritte die Erfolgsrate beeinflussen können (15B).
- `lmstudio-community/bonsai-27b@q1_0` und
  `prism-ml/ternary-bonsai-27b@q2_g64`: Agentic-Challenger, beide stark
  quantisiert und damit im Bereich der beobachteten Wiederholungsschleifen.
  Erfordert bestätigte Tool-Call-Kompatibilität des konkreten GGUF-/Serverpfads.
- `unsloth/gemma-4-12b-it-qat@q4_k_xl` und
  `unsloth/gemma-4-26b-a4b-it@iq3_xxs`: Vollausstattung (Vision, agentic,
  Reasoning).

`ibm-granite/granite-4.2-8b@q6_k` und `zai-org/glm-4.6v-flash@q6_k` haben ein
abweichendes Profil (keine beziehungsweise nur Vision-Fähigkeit) und ersetzen
keinen der Klassen-Kandidaten; sie können die jeweilige Klasse vertreten,
aber keine der fünf Benchmarkklassen.

Eine kleinere oder schnellere Variante dürfte bei einfachen
Multiple-Choice-Aufgaben ausreichend sein; das ist eine zu messende
Erwartung. Ein größeres Reasoningprofil lohnt sich bei Mathematik, komplexem
Code oder Toolplanung nur dann, wenn es auf denselben Aufgaben die
Harness-/Taskqualität ausreichend verbessert. Laufzeit, Input-/Outputtokens,
Tokenrate und GPU-Speicherbedarf nebeneinander messen; keine Kosten- oder
Latenzvorteile allein aus Modellnamen oder Quantisierung ableiten.

OpenAI-Referenzen gelten nur für einen separaten OpenAI-API-Pfad und nicht als
Beleg für lokale llama.cpp-Parameter:
[Reasoning best practices](https://developers.openai.com/api/docs/guides/reasoning-best-practices),
[model selection](https://developers.openai.com/api/docs/guides/model-selection),
[model optimization](https://developers.openai.com/api/docs/guides/model-optimization).

#### Task-by-task guidance (Empfehlungen je Aufgabe)

| Aufgabe   | Prompt und effektive Einstellungen                                                                                         | Modellkandidat                               | Abwägung                                                                                                          |
| --------- | -------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| Coding    | Signatur und fehlende Lösung benennen; `0.6/0.95`, bis `4096` Tokens als Ausgangsprofil; Thinking nur gezielt.             | Gemma-4-12B, Ternary-Bonsai-27B, Qwen3.8-27B | Alle drei sind Thinking-Modelle; der Kontrollpunkt ist der Vergleich untereinander.                               |
| Math      | `0.7/0.95`; die Taskvorgabe `do_sample=false` wird nicht durchgesetzt, weil das Backend sie ohnehin ignoriert.             | Gemma-4-12B, Ternary-Bonsai-27B, Qwen3.8-27B | Gleiche Samplingbedingungen für Scorevergleich; ein notwendiger Modellsonderfall separat kennzeichnen.            |
| Knowledge | Bei Multiple Choice genau `A`–`D`; `0.6/0.95` nach Klassen-Policy.                                                         | Gemma-4-12B, Ternary-Bonsai-27B, Qwen3.8-27B | Kurzes Format kann Tokens sparen; Mehrverbrauch durch Reasoning nur mit Qualitätsgewinn.                          |
| Agentic   | Toolschema, erlaubte Aktionen und finales Antwortformat präzisieren; Reasoning und Tokenbudget nur bei Support aktivieren. | Gemma-4-12B, Ternary-Bonsai-27B, Qwen3.8-27B | Tool-Call ist für alle drei gemessen; der Server braucht `--chat-template-file` mit der extrahierten Jinja-Datei. |

Die Temperatur-/Tokenprofile in dieser Tabelle sind seit 19.10.2026 die
verbindliche Klassen-Policy aus `docs/Benchmark-Sampling-Policy_en.md`, keine
Ausgangspunkte mehr. Registry-Sampling und GUI-Werte überschreiben sie nicht
mehr; die recherchierten Werte bleiben als Historie im `sampling`-Block
erhalten. Für ein Thinking-Modell keine Samplingregel aus einer anderen
Modellfamilie übernehmen, ohne dessen dokumentierte Anforderungen zu prüfen.

#### Vorschlag für die kleine Evaluation

Vor einem größeren Referenzlauf eine gepaarte, lokale Screeningevaluation mit
festen Aufgaben durchführen. Sie schätzt Qualitäts- und Laufzeitunterschiede;
bei nur fünf Aufgaben pro Dataset ist sie keine belastbare allgemeine
Qualitätsbaseline.

**Was ein Manifest-Builder ist:** Ein Manifest friert die Aufgaben-IDs
eines Laufs ein und prüft sie gegen den tatsächlichen Lauf. Ohne Manifest
wählt jede Pipeline ihre Aufgaben selbst - über `random.sample(seed)`,
`--limit` oder ein Sortierverfahren. Ein Lauf mit `--limit 5` nimmt dann
zwar fünf Aufgaben, aber nicht **dieselben** fünf wie ein späterer Lauf mit
anderem Seed oder nach einer Dataset-Änderung. Ein Vergleich von Varianten A
bis D ist nur dann gepaart, wenn alle Varianten **exakt dieselben**
Aufgaben-IDs mit **exakt demselben** Prompt, Harness und Seed bearbeiten.
Der Builder schreibt diese IDs samt Hash der Quelldatei fest; der Launcher
vergleicht sie vor dem Lauf und bricht bei Abweichung ab.

**Warum die vorhandene Vier-Pipeline-Auswahl nicht reicht:** Das
Vergleichsmanifest (`src/comparison_manifest.py`) fixiert genau **ein**
Benchmark je Pipeline: DS1000 (custom), HumanEval+ (evalplus),
ARC-Challenge (lmeval) und Agentic (agentic). Es ist ein bewusster
Vier-Pipeline-Nachweis („eine Pipeline, eine Aufgabe, gleicher Vertrag"), keine
Klassen-Auswahl. Für den hier vorgeschlagenen Mix aus Coding, Math,
Knowledge und Agentic braucht es eine andere Auswahl:

- **Math:** die LM-Eval-Pipeline im Manifest ist auf `arc_challenge_chat`
  festgelegt. MATH-500 (`minerva_math500`) kommt dort nicht vor.
- **Knowledge:** HellaSwag (`hellaswag_gen`) kommt nicht vor; vertreten ist
  nur ARC-Challenge.
- **Die LM-Eval-Auswahl ist zudem positional:** `select_lmeval_doc_ids()`
  liefert `doc:0 ... doc:N`, also die *ersten* N Dokumente in
  Dokumentreihenfolge. Das ist fuer ARC-Challenge unproblematisch, fuer
  MATH-500 aber eine denkbar schlechte Auswahl: die ersten N Datensaetze
  eines Algebra-Testsets sind keine repraesentative Stichprobe. Eine
  frozen Auswahl braucht dort eine stratified Auswahl, wie sie
  `custom_benchmark.subsample_tasks` fuer DS1000 bereits macht.

Die bisherigen technischen und historischen Scoreeinschränkungen sind in
`PLANUNG.md:914-979` dokumentiert.

1. Je fünf feste Aufgaben aus DS1000, CoderEval, MATH-500, HellaSwag und dem
   Agentic-Dataset wählen (insgesamt 25 Taskinstanzen). IDs und Quelldateien
   hashen und als separates Manifest einfrieren. Für die Agentic-Aufgaben
   sicherstellen, dass Prompt, verfügbare Tools und Harness unverändert sind.
2. Vier gepaarte Varianten mit identischen Inputs ausführen:
   - **A – Baseline:** aktueller Modell-/Promptstand und die tatsächlich
     effektiven Requestparameter.
   - **B – Prompt:** Rewrite aus Abschnitt 3; Modell und effektive Parameter
     ansonsten wie A.
   - **C – Profile:** aktueller Prompt; Task-Sampling, Thinking- und
     Ausgabelimit nach der Tabelle, mit aktuellem Modell.
   - **D – Kandidat:** Rewrite und passendes Taskprofil zusammen mit dem
     oben benannten Kandidatenmodell, soweit dessen Unterstützung bestätigt ist.
3. Gleiche Aufgaben-IDs, Backendversion, Kontext, Seed und Harness verwenden.
   Läufe auf der einzelnen lokalen GPU nacheinander statt gleichzeitig
   ausführen. Effektive Parameter, vollständige Modell-ID samt Quantisierung,
   Prompt-Hash, Paket-/Backendversion und Fehl-/Abbruchstatus je Anfrage
   festhalten.
4. Qualität je Dataset mit dem vorhandenen Harness messen (Passrate,
   Exact-Match oder Tool-/Task-Erfolg); zusätzlich Input-/Outputtokens,
   End-to-End-Latenz, Generierungstoken pro Sekunde und verfügbaren
   GPU-Speicherverbrauch erfassen. Promptkosten lokal anhand der Tokenzahlen
   vergleichen; daraus keine Geldkosten ableiten.
5. Pro Aufgaben-ID A gegen B, C und D vergleichen. Fehler stichprobenartig
   nach Promptverständnis, falschem Ausgabeformat, Reasoning ohne finale
   Antwort, Harnessproblem und Modellfehler einordnen. Bei knappen oder
   widersprüchlichen Ergebnissen das Sample vor einer Richtungsentscheidung
   erweitern.

**Erwarteter Umfang (Schätzung, nicht gemessen):** 25 Taskinstanzen × vier
Varianten ergeben bis zu 100 Generierungen, falls alle Varianten und Modelle
für jeden Task unterstützt werden. Nicht unterstützte Kombinationen werden
als übersprungen dokumentiert. Die Evaluation verwendet lokale Inferenz; es
werden keine bezahlten API-Aufrufe vorausgesetzt. Erst nach Freigabe der
Evaluation und Bestätigung der aktiven Modelleinstellungen einen Lauf starten.

## Offener Punkt (23.12.2026): ARC-Metrik an das Antwortformat anpassen

- Befund aus dem A4-Lauf (`ergebnisse/a4-run-20261223/`): Alle drei Modelle erhielten auf ARC-Challenge den Score 0, obwohl die Rohantworten satzfoermig ("The best answer is X", Feld `extra.filtered_excerpt`) und damit auswertbar sind. Die Auswertung verlangt per `exact_match` das blanke Antwortzeichen; die Chat-Antwortform scheitert daran. Die ARC-Null ist damit ein Format-/Metrik-Artefakt und keine Wissensnote.
- Vor jeder Verwendung von ARC als Wissensmass: Buchstaben-Extraktion aus der Satzantwort in die Auswertung einbauen (genau ein eigenstaendiges Antwortzeichen A-D; mehrdeutig/kein Zeichen bleibt 0) und mit Tests belegen (richtiger Buchstabe im Satz zaehlt, falscher nicht, fehlendes Zeichen bleibt 0).
- Bis dahin ARC-Ergebnisse aus 2026 nur als Format-Befund fuehren, nicht als Qualitaetsvergleich zwischen Modellen.
- Erledigt 24.12.: Filter (`custom-extract`) live belegt (5/5 richtige Buchstaben aus Satzantworten, A4-Rohantworten scored dort 0); s. Abschnitt "P1-Abarbeitung - Fortschritt" unten.

## Triage offener Punkte (24.12.2026)

Bewertung je Achse: **Q** = Benchmark-Qualitaet (wird Falsches gemessen?),
**R** = Reproduzierbarkeit (gleicher Lauf, gleiches Ergebnis?).

### P0 - verfaelscht Messung oder blockiert Laeufe

| # | Punkt | Q | R | Naechster Schritt |
|---|---|---|---|---|
| 1 | Registry-Identitaet: Quarantaene am 23.12. durch Nutzer angewendet (Registry 41 statt 131, Backup-YAML 90, 75 Configs verschoben); Apply endete mit Exit 2 trotz Erfolg (6 Hinweis-Faelle) plus WinError-216-INFO. Dazu latenter Blocker: Mehrdeutigkeit (2 LMS-Zeilen/2 GGUF-Copies gleicher Identitaet) wird als "fehlt" gewertet und koennte beim naechsten Apply Vorhandenes quarantieren. Doppelte Config-Moves nicht dedupliziert (Rollback-Risiko). | Hoch | Hoch | Fixes in registry_tool.py: Mehrdeutigkeit als Hinweis statt missing, Move-Dedupe, Exit 0 bei Erfolg, tote --write-experts-Hilfe ehrlich. Danach die 8 status-missing Keys einzeln klaeren (6 mit physischer GGUF). |
| 2 | Reasoning-Budget nur im Treiber (--reasoning-budget 256), nicht im Registry-Profil; Normal-Laeufer misst sonst Denk-Kanal-Abbrueche. Nutzerentscheid 24.12.: 256 ist zu wenig, 4096 oder 8192. | Hoch | Hoch | Budget als Profilfeld je Modell verankern (Wert aus Probe 4096 vs 8192), Launcher setzt es. |
| 3 | Antwort-Parsing DS1000/Code (extract_code-Kette): Stop-Sequenz schneidet nach erstem Block ab; letzter Fence gewinnt (geteilte Loesungen verlieren Haelfte, erklaert `name 'b' is not defined`); Def/Import-Capture bricht an Prosa ab; Bare-Statement-Fallback baut Prosa zu Code; ungeschlossenes <think> wird als Antwort gewertet. Extraktionsmethode wird nicht gespeichert, Fehlerklassen vermischen Modell-/Extraktionsfehler. | Hoch | Mittel | Erst instrumentieren (Methode/Blockzahl je Ergebnis), dann Fix-Reihenfolge: ungeschlossenes Thinking, Fence-Auswahl an einer Stelle, Stop-Liste, Def-Resume. |
| 4 | ARC-Metrik ohne Live-Beleg: Filter gebaut (custom-extract), aber kein Lauf damit; A4-ARC-Null steht als Format-Artefakt im Raum. | Hoch | Niedrig | Beleglauf 5 ARC-Aufgaben, 1 Modell (laeuft). |

### P1 - Reproduzierbarkeit und Aussagekraft

| # | Punkt | Q | R | Naechster Schritt |
|---|---|---|---|---|
| 5 | Seed-Luecken: EvalPlus ohne Generation-Seed; lm-eval/Agentic-Seeds verdrahtet, Live-Beleg mit Seed 42 ausstehend; Seed allein macht llama.cpp nicht deterministisch (A3: 3/12 Flips). | Mittel | Hoch | EvalPlus-Seed nachziehen; MATCH-Lauf mit Seed 42 x2 als Beleg. |
| 6 | generation_limits (RepetitionGuard, Output-Budget) Wirkung nie gepaart gemessen (A3 variierte nur Sandbox). | Mittel | Mittel | Code-Reuse-Paarung Limits an/aus auf Worker-Aufgaben. |
| 7 | Identitaets-Join spröde: exakter Publisher/Quant-Abgleich, LMS-Config-Identitaet aus Ordnernamen; 3 publisherlose Mehrdeutigkeiten (GLM-4.6V, Inkling, Muse-Glimmer); GGUF-Zaehlung 86 roh -> 49 ohne Support -> 40 nach Blacklist (Status-Label irrefuehrend); validate --ci ueberspringt Bundle-Pruefungen und zeigt sie als 0. | Mittel | Hoch | Scan-Label ehrlich machen, Mehrdeutigkeiten per Bindung aufloesen, --ci-Anzeige fuer Uebriges. |
| 8 | A4 ist Screening (5-7 Aufgaben je Bereich), keine Baseline; MoE-klein leer (Inkling 26B gesamt > 12B-Regel, aktiv 3.4B). | Hoch | Niedrig | Erst P0, dann grosse gepaarte Evaluation mit richtiger Stichprobe. |
| 9 | Toter Live-Import-Strang: --write-experts ist No-op, Hilfe behauptet Import; cmd_compare schlaegt experts aus Configs vor, die nie geschrieben werden duerfen. 7 offene Feldvorschlaege (u. a. NariQ-Kontext 36864 vs 147456). | Mittel | Mittel | Strang entfernen/ehrlich machen, Vorschlaege einzeln entscheiden. |
| 10 | CI sammelt nur tests/, nicht pytest/; pre_review_checks.ps1 nie live gelaufen. | Niedrig | Mittel | pytest/ in CI aufnehmen; Pre-Review einmal live fahren. |

### P2 - Pflege und Doku-Drift

- PLANUNG.md an mehreren Stellen veraltet (A1-Ursache und A3-Paarung und mypy-Bestand waren noch offen markiert, obwohl erledigt); MEMORIES zur Quarantaene durch Feldbefund ueberholt.
- Helper-Bindungen offen (Bonsai/Qwen3.8-DSpark, Gemma-31B, Millie, 2 Alt-Helper) - betrifft Einzelmodelle.
- LMS-Vergleiche unfair (Budget nur per GUI-Config) - nur relevant bei geplanten LMS-Laeufen.
- lms.exe am App-Pfad ist 64-Byte-Test-Stub (Sync faellt aufs Bundle zurueck); Wiederherstellung = LM-Studio-Reinstall durch Nutzer.
- Untracked-Reste: Ruleset-Baseline-JSON (Entscheidung offen), Qwen-Dubletten unter Model Specific Hints, Kandidaten-Doku, alte pytest-Laufverzeichnisse.

Empfohlene Reihenfolge: ARC-Beleg (4) -> Budget-Profil (2) -> Registry-Wahrheit (1) ->
Parsing-Transparenz (3) -> Seed/Geruest-Reste (5, 6) -> grosse Evaluation (8).

### P1-Abarbeitung - Stand und Plan (24.12.2026, nach Versand Welle #18)

**P0 abgeschlossen** (alle vier Punkte umgesetzt, reviewed und in Welle #18
gemergt, commit `99d9d315`):

- P0-1 Registry: Fixes F1-F8 in `registry_tool.py` (Mehrdeutigkeit = Hinweis
  statt missing, Move-Dedupe, Exit 0 bei Erfolg, Stub-Backup, ehrliche
  `--write-experts`-No-op, `--ci`-Anzeige "uebersprungen", INFO-Buendelung,
  Vergleichsdifferenz-Hinweis). Review PASS; Doku-Angleichung inkl.
  Experten-Autoritaet (GGUF-owned) nachgezogen.
- P0-2 Budget: `reasoning_budget: 4096` als Registry-Feld bei
  Qwen3.5-9B-MTP und LFM2.5-24B (EuroLLM ohne, instruct); maschinenlokal
  in `data/model_registry.yaml`, per Backup gesichert, `validate --ci`
  gruen. Kein Code geaendert - Loader-Kette war bereits vorhanden
  (`model_registry.py:349-363` -> `llama_cpp_args.py` -> Server-Flag).
- P0-3 Parsing: drei Commits - Extraktions-Provenienz
  (`extraction_method`/`fence_count`/`fence_index` in Ergebnis + CSV),
  erster nicht-leerer Fence gewinnt, `"\n```\n"` aus den Stop-Tokens
  entfernt, ungeschlossenes Thinking wird als Thinking behandelt,
  Verhaeltnis-Heuristik geloescht, Def-Capture nimmt nach Prosa wieder
  Code auf, Bare-Erkennung gehaertet. Folge-Fixes: try/except-Koepfe im
  Resume, leerer Alt-Fence faellt durch, Prosa-"for" ausgeschlossen.
  Review PASS. Bewusst offen: DS1000-Tagkette (Inspect-Evals-Muster),
  Rest-Stop-Marker `"\n# Task"` (Restrisiko), Nested-Thinking-Tiefe.
- P0-4 ARC: Live-Beleg 5/5 mit `custom-extract`; ARC-Null in A4 war
  Format-Artefakt.

**P1-Reihenfolge (Nutzerentscheid 24.12.): 5 -> 6 -> 7 -> 9 -> 10, dann 8.**

| # | Naechster Schritt (konkret) | Nutzerentscheid noetig? |
|---|---|---|
| 5 | EvalPlus-Generierungs-Seed nachziehen (Mechanik pruefen: evalplus-API vs. Request-Body), dann Live-Beleg lm-eval/Agentic seed 42 x2 (MATH 2 Docs, Agentic 2 Szenarien) gegen Kontrolle ohne Seed. | Nein (Seed 42 steht fest). |
| 6 | Gepaarte Messung generation_limits an/aus auf Worker-Aufgaben (A3-Umfang wiederverwenden); vorher in A3/A4-Artefakten zaehlen, ob Guard/Usage je ueberhaupt triggerte. | Umfang/Umfang-Abstimmung. |
| 7 | Tabelle ueber alle 41 Registry-Eintraege (komplett / GGUF-ohne-LMS / Leiche) + Vorschlag je compare-missing-Key (8) und je publisherloser Mehrdeutigkeit (3); Scan-Label ehrlich umbenennen. | Ja - Bindung/Streichung je Key. |
| 9 | Je der 5 config_changes-Felder Registry- vs. LMS-Wert und sync-Verhalten darstellen; Entscheidung je Feld. | Ja - je Feld uebernehmen/ignorieren. |
| 10 | pytest/ in ci.yml/review.yml einhaengen (Skip-Verhalten bei fehlender Registry bedenken); pre_review_checks.ps1 einmal live nach REVIEW-GATE.md. | Nein. |
| 8 | Grosse gepaarte Evaluation erst nach 5-7 planen (Screening-A4 bleibt Screening). | Ja - Stichprobenplan. |

Zustaendigkeit: Entwurf je Punkt laeuft beim Researcher (lesend); Umsetzung
per coder nach Freigabe; Entscheidungen (7, 9, 8) als Vorlage beim Nutzer.

### P1-Abarbeitung - Fortschritt (24.12.2026, Code-Teile aller Punkte)

Stand: Code-Teile von P1-5, 6, 7, 9, 10 umgesetzt und reviewed (Gate PASS je
Gruppe); ausstehend nur die Live-Belege (P1-5 Seed x2, P1-6 Paarung) und
P1-8. Lokal auf `main` ahead 11, Versand durch Nutzer (ship.ps1) ausstehend.

- P1-5 Code: EvalPlus-Seed validiert und je Request an den Server
  (`f3994222`, `1cf6d34d`); lm-eval-Payload-Test pinnt seed 42. Wichtig:
  lm-eval sendet ohne `--seed` weiterhin seed 1234 — "Kontrolle ohne Seed"
  ist faktisch 42 gegen 1234. Live-Beleg gefahren (24.12.):
  `ergebnisse/p1-5-seed-20261224/` — MATH driven-IDs und Scores (1.0)
  in beiden Laeufen identisch, model_args zeigen seed 42; Antworttexte
  1/2 byte-identisch (seed != deterministisch). Agentic: Szenarien
  TC-04/TC-15, config.seed 42 und Fingerprint identisch, Punkte/Tokens
  voll gleich.
- P1-6 Code: Env-Schalter `BENCHMARK_GENERATION_LIMITS=off` (fail-closed,
  `26e00c72`); Zaehlung A3/A4: 0 Guard-/Usage-Trigger in 102 Worker-
  Generierungen. Paarung gefahren (24.12.):
  `ergebnisse/p1-6-generation-limits-20261224/` — 0 Trigger und 0
  Score-Flips in beiden Armen, eingefrorener Code 12/12 byte-identisch;
  5/12 thinking_only in beiden Armen (Denkkanal-Thema, kein Guard).
  Urteil: in dieser Stichprobe kein messbarer Effekt; ein Loop-getriebener
  Task fehlt fuer einen Wirkungsnachweis.
- P1-7 erledigt: Registry 41 -> 34 (7 Keys gestrichen: 2 Reranker,
  clef-flash, 3 Leichen/Duplikate, zai-org/glm-4.6v; GGUF-only rnj-1-instruct
  und magnitudedev bewusst behalten), compare-missing 8 -> 2,
  `validate --ci` 0 Hinweise. Lokale Run-Specs auf den lmstudio-community-
  Key umgebogen (gitignored). GGUF-Label ehrlich ("GGUF-Kandidaten nach
  Blacklist-/Support-Filter").
- P1-9 erledigt: q4_0-KV-Vorschlaege verworfen; Nutzerstandard k q8_0 /
  v q5_1 (grosse Modelle q5_1/q5_1) — dafuer KV-Politik umgebaut:
  `normalize_kv_pair` erhaelt Paare seitenweise (`91756746`), LM-Studio-
  Effektivvergleich seitenweise, Tabby verweigert unabbbildbare Paare
  laut (`c4eef608`). NariQ-Kontext 147456 uebernommen. Folgebefund:
  `config_changes` zeigt jetzt 28 seitenweise KV-Differenzen gegen die
  LMS-Ansicht (vorher symmetrisiert verdeckt) — reine Anzeige, kein Sync.
- P1-10 erledigt: `pytest/` in CI/Review gesammelt (`50b07da1`),
  evalplus==0.3.1 gepinnt (`229e010b`). pre_review_checks.ps1 bleibt
  Nutzer-Live-Lauf (Guard verweigert ihn Agenten).

Naechste Schritte: Live-Belege P1-5/P1-6 sind gefahren (s. o.). Offen
bleiben: Versand der lokalen Commits per ship.ps1 (Nutzer), danach
P1-8 Stichprobenplan mit Nutzer und der pre_review_checks-Live-Lauf
(Nutzer).
