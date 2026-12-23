# Benchmark-Sampling-Policy: fixe Laufzeitparameter je Benchmark-Klasse

**Status:** 19.10.2026 - Entscheidung aus dem Review vom 19.10.2026 (PLANUNG.md,
Abschnitt "Prompt-, Modell- und Sampling-Empfehlungen"), bestaetigt durch eine
Recherche zu Harness-Defaults und Vendor-Empfehlungen.

**Abgrenzung:** Dieses Dokument beschreibt die *Entscheidung* und ihre
Begruendung. Die Registry (`data/model_registry.yaml`) bleibt die
Single Source of Truth fuer die tatsaechlich gesendeten Werte. Die
Forschungshistorie und die aehnlich benannte Bestandsdatei
`docs/Temperature Recommondations_en.md` bleiben unveraendert; dieses Dokument
ersetzt sie nicht.

## Entscheidung

Die per Modell recherchierte, differenzierte Sampling-Policy wird **nicht** weiter
verfolgt. Sie hat nach eigener Erfahrung nur fuer rund 30 Prozent der Modelle
belastbare Werte geliefert. Stattdessen gelten **starre Laufzeitparameter je
Benchmark-Klasse**. Das Sampling wird damit wieder so einfach wie zu Beginn des
Projekts, aber mit korrigierten Werten.

### Temperatur und Begleitparameter je Klasse

| Klasse              | `temperature` | `top_p` | `top_k` | `min_p` | Thinking    | Begruendung                                                       |
| ------------------- | ------------: | ------: | ------: | ------: | ----------- | ----------------------------------------------------------------- |
| `coding`            | 0.6           | 0.95    | 20      | 0.0     | gezielt     | Qwen3-Thinking-Default; Llama 3 nennt ebenfalls 0.6               |
| `math`              | 0.7           | 0.95    | 20      | 0.0     | ja          | DeepSeek-R1 (0.6), GLM-4.7 Coding/Math (0.7)                      |
| `knowledge`         | 0.6           | 0.95    | 20      | 0.0     | nein        | Llama 3 (0.6); konservativer Mittelwert der Vendor-Angaben        |
| `agentic`           | 0.6           | 0.95    | 20      | 0.0     | nur Support | Qwen3.8-Agentic (0.6); Reasoning nur bei belegter Backend-Support |
| `instruct` (schmal) | 0.5           | 0.95    | 20      | 0.0     | nein        | Kompromiss: GLM-Agentic nennt 0, IBM Granite 1.0                  |
| Thinking-Profil     | 0.6           | 0.95    | 20      | 0.0     | ja          | Qwen3-Thinking-Default, DeepSeek-R1-Empfehlung (0.5-0.7)          |

Die Werte bilden ein **Band von 0.5 bis 0.7** ueber die Klassen, nicht einen
pauschalen Wert fuer alle Aufgaben. Der Grund ist die Herstellerlage: fuer
Reasoning-Modelle empfehlen Qwen3, DeepSeek-R1 und Llama 3 uebereinstimmend
0.6, GLM-4.7 nennt 0.7 fuer Coding und Math, und Gemma 4 sowie IBM Granite
4.2 nennen 1.0 fuer ihre Zwecke. 0.5 bleibt als untere Schranke fuer
schmale Instruct-Aufgaben erhalten.

**Task-YAML-Vorgaben** (`do_sample: false`, `temperature: 0.0` in
`lm_eval_tasks/minerva_math500/minerva_math500.yaml` und
`lm_eval_tasks/hellaswag_gen.yaml`) sind **keine** Benchmark-Policy und werden
nicht durchgesetzt. Sie beschreiben die Erwartung der jeweiligen Benchmark-
Autoren, nicht die Laufzeitparameter dieses Projekts.

## Begruendung: Greedy Decoding ist auf dieser Hardware ungeeignet

`temperature = 0` (Greedy) ist fuer dieses Projekt **kein** gueltiger Default.
Zwei Gruende, in dieser Reihenfolge der Relevanz:

1. **Quantisierung ist die Hauptursache fuer Wiederholungsschleifen.** Modelle
   jenseits von etwa 22-24 Milliarden Parametern muessen auf einer RTX 5060 Ti
   mit 16 GB VRAM auf etwa 3 Bit oder weniger quantisiert werden. Das ist
   zugleich die kritische Qualitaetsgrenze. Von rund 80 lokal getesteten
   Open-Weight-Modellen zeigt die Mehrzahl unter 3 Bit **entweder
   Wiederholungsschleifen oder starke Qualitaetseinbusse**; beides ist fuer
   den Benchmark unbrauchbar. Ternary Bonsai ist die einzige getestete
   Ausnahme, bei der unter 3 Bit weder Schleifen noch ein vergleichbar
   gravierender Qualitaetsverlust auftritt.
2. **Temperatur ist ein Mitverursacher.** Die Vendor-Dokumentation stuetzt die
   Beobachtung direkt: Qwen3 warnt explizit vor Greedy Decoding, weil es zu
   "performance degradation and endless repetitions" fuehren kann; DeepSeek-R1
   empfiehlt 0.5-0.7 "to prevent endless repetitions or incoherent outputs".

Beide Effekte ueberlagern sich. Greedy-Dekoding entfernt die probabilistische
Flucht aus einer Schleife, die ein verrauschtes, stark quantisiertes Modell
leicht verstaerkt. Die Beobachtung ist eine lokale Erfahrung aus rund 80
getesteten Modellen; die Kausalitaet der Quantisierung ist plausibel, aber
nicht isoliert bewiesen.

Die Quantisierungsgrenze ist dabei kein reines Decoderproblem, sondern eine
**Kombination aus Decoder und Aufgabentauglichkeit**: Unter 3 Bit sind beide
Ergebnisse - Schleife und Qualitaetsverlust - fuer den Benchmark unbrauchbar.
Der Wert der Temperatur liegt darin, in diesem Zustand den *schaedlicheren*
Ausfall (Schleife) zu vermeiden, waehrend der Qualitaetsverlust durch
Quantisierung unveraendert bleibt.

### Belege aus der Hersteller- und Harness-Dokumentation

| Quelle                           | Angabe                                                       | Typ                   |
| -------------------------------- | ------------------------------------------------------------ | --------------------- |
| Qwen3 Model Card                 | Thinking `T=0.6, top_p=0.95, top_k=20, min_p=0`; kein Greedy | Hersteller-Empfehlung |
| Qwen3 Model Card (Instruct)      | `T=0.7, top_p=0.8, top_k=20`                                 | Hersteller-Empfehlung |
| Qwen3.8 Unsloth-Guide (lokal)    | Thinking `1.0/0.95/20`, Instruct `0.7/0.80/20`               | Hersteller-Empfehlung |
| DeepSeek-R1 Model Card           | `T=0.5-0.7`, 0.6 empfohlen, gegen endlose Wiederholungen     | Hersteller-Empfehlung |
| Meta Llama 3 Instruct Model Card | `T=0.6, top_p=0.9`                                           | Hersteller-Empfehlung |
| Gemma 4 Model Card               | `T=1.0, top_p=0.95, top_k=64` "across all use cases"         | Hersteller-Empfehlung |
| GLM-4.7 (Z.AI)                   | Knowledge `1.0/0.95`, Coding/Math `0.7/1.0`, Agentic `0`     | Hersteller-Empfehlung |
| IBM Granite 4.2                  | `T=1.0, top_p=0.95` fuer alle Tasks                          | Hersteller-Empfehlung |
| lm-evaluation-harness            | `temperature=0.0`                                            | Code-Default          |
| OpenAI Evals                     | `temperature=0`, `top_p=1`                                   | Code-Default          |
| LightEval                        | `temperature=0` (greedy)                                     | Code-Default          |
| HELM                             | `temperature=1.0`, `top_p=1`, `top_k=1`, `max_tokens=100`    | Code-Default          |
| SWE-bench (lokaler Llama-Pfad)   | `temperature=0.0`, `top_p=1.0`                               | Code-Default          |
| SWE-bench (API-Runner)           | `temperature=0.2`, `top_p=0.95`                              | Code-Default          |
| BigCodeBench                     | `temperature=0.0`                                            | Code-Default          |
| Aider (eigene Modelle)           | QwQ-32B `0.6/0.95`, Qwen3-235B `0.7/0.8/20/0.0`              | Code-Default          |
| LiveBench                        | `max_tokens=4096`; Temperatur pro Modell-Override            | Dokumentiert          |
| Inspect AI                       | kein fixer Zahlenwert; Bereich 0-2, `max_tokens=None`        | Framework             |

**Kein kanonischer Wert.** SWE-bench verwendet in derselben Codebasis 0.0
lokal und 0.2 per API. Die Harness sind sich uneinig; die Vendor-Angaben
liegen je nach Modell zwischen 0.6 und 1.0.

### Warum nicht t=0.0 und nicht t=0.5 fuer alles

- **Greedy ist aktiv schaedlich, nicht nur restriktiv.** Neben den
  Herstellerwarnungen nennt eine Studie zu Reasoning-Loops
  (arXiv 2512.12895) eine Greedy-Loop-Rate von 30 Prozent bei
  OpenThinker3-1.5B. Eine Low-Bit-Studie (arXiv 2606.02011) dokumentiert
  Wiederholungsschleifen und Budget-Erschöpfung bei aggressiver 2-Bit-
  Inferenz.
- **Einheitliches 0.5 liegt zu niedrig.** Die Herstellerangaben fuer
  Reasoning-Modelle beginnen bei 0.6. 0.5 ist als schmale Instruct-Variante
  vertretbar, nicht als globaler Default.
- **Sampled Decoding erzeugt Seed-Rauschen.** Die Min-P-Studie
  (arXiv 2407.01082) misst auf AlpacaEval `58.12 +/- 3.67` bei min_p 0.1 und
  T 1.5 gegenueber `49.90 +/- 3.67` fuer Greedy. Bei kleinen Stichproben ist
  diese Spanne relevant; sie ist bei groesseren Stichproben beherrschbar.
- **Min-P ist kein belastbarer Default.** Die Paper empfehlen min_p 0.05-0.1,
  die Ergebnisse sind aber aufgabenabhaengig (GPQA, GSM8K). Min-P 0.0 ist der
  konservative, Hersteller-konforme Wert und bleibt hier gesetzt.
- **Kein Beleg fuer eine systematische Ranking-Umkehr.** Es wurde kein
  belastbarer Nachweis gefunden, dass die Temperatur die Rangordnung zwischen
  Modellen systematisch veraendert. Was belegt ist: aufgabenabhaengige
  Unterschiede, etwa der Min-P-Vorteil auf GPQA und GSM8K.

## Reasoning: generell `medium`, 4096 statt 8192 Token

| Parameter            | Wert       | Begruendung                                                              |
| -------------------- | ---------- | ------------------------------------------------------------------------ |
| Reasoning-Level      | `medium`   | Volles Potential wird nicht ausgeschoepft, Laufzeit bleibt vertretbar    |
| Antwort-Budget       | 4096 Token | Halbiert die Laufzeit gegenueber 8192                                    |
| Thinking-Budget      | 2048 Token | Deckel fuer die Reasoning-Spur bei getrennten Reasoning-/Answer-Kanaelen |
| Thinking-Aktivierung | pro Profil | Nur bei belegter Backend-Unterstuetzung                                  |

Die Stufe wird nur gesendet, wenn das ausgewaehlte Chat-Template sie
tatsaechlich versteht. Gemma-4 kennt nur `enable_thinking` und erhaelt
deshalb kein Stufenfeld; GPT-OSS kennt `reasoning_effort` und erhaelt
`medium`; das Muse-Template kennt `reasoning_strength` und erhaelt ebenfalls
`medium`. Blueprint-Werte duerfen die Stufe nicht mehr absenken - sie
bestimmen den interaktiven Pfad, nicht den Benchmarklauf.

Die Reasoning-Beschraenkung ist eine **Laufzeit- und Kostenentscheidung**,
keine Qualitaetsaussage. Sie ist bewusst konservativ gewaehlt, weil
Benchmarks sonst zu lange laufen.

**Motivationsbefund:** Bei manuellen Aufrufen in LM Studio wurden bei
manchen Modellen - vor allem unter 4 Bit oder bei REAP-Varianten -
Wiederholungsschleifen beobachtet, in denen nur noch Zeit verbraucht wird.
Ein niedrigeres Antwort-Budget beendet eine solche Schleife frueher. Eine
Erschopfung des Reasoning-Budgets ohne finale Antwort ist als eigenes
Fehlerbild dokumentiert (DS1000/Qwen-Beobachtung vom 25.09.2026 in
PLANUNG.md).

**Abgrenzung zum Agentic-Pfad:** Die GLM-4.7-Dokumentation warnt ausdruecklich,
das Antwort-Budget nicht pauschal auf 1024 Token zu senken. 4096 Token bleiben
deshalb das Minimum; der Agentic-Pfad wird nicht weiter abgesenkt.

## Technische Nebenbefunde am LM-Eval-Pfad

Bei der Umsetzung wurden drei Eigenschaften des `local-chat-completions`-
Backends verifiziert (lm-eval 0.4.13.dev0, lokal geprueft):

1. **`do_sample` hat keine Wirkung.** Der Wert wird beim Erzeugen des Payloads
   entfernt (`gen_kwargs.pop("do_sample", False)`) und nie gesendet. Nur
   `temperature` steuert die Stichprobe. Ein in der Task-YAML gesetztes
   `do_sample: false` hat keine Wirkung auf das Backend.
2. **`--gen_kwargs` merged keyweise, es ersetzt nicht.** `set_config(update=True)`
   fuehrt `current_value.update(value)` aus. YAML-Werte, die nicht in den
   CLI-Keywords stehen, bleiben erhalten.
3. **Widerspruechliche Tokenfelder werden mitgesendet.** Der Pfad uebertraegt
   heute `max_tokens` (Kategorie-Profil) und `max_gen_toks` (Task-YAML)
   gleichzeitig an den Server. Der Server wertet `max_tokens` aus; das zweite
   Feld bleibt als widerspruechliches Extra-Feld im Request. Das ist zu
   bereinigen.

Punkt 1 und 3 begruenden, warum die Task-YAML-Vorgabe `temperature: 0.0`
heute wirkungslos ist: die Kategorie-Vorgabe ueberschreibt sie im Merge, und
`do_sample` als zweite Absicherung greift nicht.

## Registry-Migration: Recherche-Historie erhalten, Laufzeit trennen

Die per Modell recherchierten `sampling`-Bloecke in `data/model_registry.yaml`
werden **nicht** geloescht. Sie bleiben als eigene Felder erhalten, damit die
Recherche-Historie sichtbar bleibt. Die Laufzeit entscheidet aber nicht mehr
der `sampling`-Block, sondern eine davon getrennte Runtime-Policy.

| Ebene                                      | Registry-Feld                                                | Funktion                                                                           |
| ------------------------------------------ | ------------------------------------------------------------ | ---------------------------------------------------------------------------------- |
| Benchmark-Runtime-Policy (neu, maßgeblich) | `benchmark_policy` (Klassenwerte)                            | Temperatur, `top_p`, `top_k`, `min_p`, Antwort-Budget je Benchmark-Klasse          |
| Recherche-Historie (bleibt erhalten)       | `sampling` (bestehende Bloecke)                              | Per Modell recherchierte Kategorie-Profile mit `evidence_kind`, Quellen und Status |
| Start-Parameter (unveraendert)             | `context_length`, `k_cache`, `experts`, `llama_cpp`, `local` | ctx-size, KV-Cache, Expert-Zahl, Template, Speculative-Binding, GGUF-Pfad          |

Die Trennung ist zwingend, weil die Registry **mehr** ist als eine
Benchmark-Datenbank: `data/model_registry.yaml` ist nach der Konvertierung
zugleich die Quelle fuer die llama.cpp-`preset.ini` und fuer das
Argument-Manifest. Diese Artefakte sind Start-Konfigurationen fuer die
spaetere, nicht nur benchmarkbezogene Nutzung.

### Was das fuer die abgeleiteten Artefakte bedeutet

- **`preset.ini` ist nicht betroffen.** Der Export liest ausschliesslich
  Start-Parameter (`ctx-size`, `cache-type-k/v`, `kv-unified`, `batch-size`,
  `ubatch-size`, `gpu-layers`, `flash-attn`, `jinja`, `chat-template-file`,
  `reasoning-format`, `reasoning-effort`, `reasoning-budget`, `spec-*`).
  Sampling-Werte werden bewusst **nicht** geschrieben; der Generator vermerkt
  das ausdruecklich im Dateikopf: "Sampling defaults stay request-level and
  are intentionally omitted." Die Sampling-Policy wird damit nur manuell
  und bei Bedarf ueber `registry_tool.py preset` in die `preset.ini`
  exportiert; sie wird nicht automatisch synchron gehalten.
- **Das Argument-Manifest ist betroffen.** `export-llama-args` schreibt
  `request_defaults` in jeden Modelleintrag. Diese Werte sind
  **Request-Defaults** und stammen jetzt aus der Runtime-Policy, damit
  Manifest und Benchmarklauf dieselben Werte senden.
- **Die per Modell recherchierten Werte bleiben abrufbar.** Sie sind
  weiterhin in der Registry dokumentiert und koennen fuer
  modellspezifische Empfehlungen oder als Vergleichsbasis herangezogen
  werden - nur nicht mehr als blinde Laufzeitvorgabe.

### Luecke auf dem direkten llama.cpp-Pfad (geschlossen)

Der native Server startet **einmal pro Modell** und nicht pro Benchmark.
Ohne eigene Startparameter fiel er auf seine internen Defaults zurueck
(`temp 0.80`, `top-k 40`, `top-p 0.95`, `min-p 0.05`) und auf die globale
`config.ini` des Servers (`temp 1.0` in der lokalen Konfiguration). Die
Kategorie-Policy hatte auf diesem Pfad damit **keinen Einfluss**.

Die Sampling-Werte werden deshalb jetzt als Startparameter uebergeben
(`--temp`, `--top-p`, `--top-k`, `--min-p`). CLI-Parameter ueberschreiben die
`config.ini`, sodass die Prioritaetenregel eindeutig bleibt: Registry und
Policy bestimmen den Request, der Server fuehrt sie aus.

Da der Server pro Modell laeuft, ist sein Wert der **Fallback fuer alle
Klassen**; jeder Request sendet seine klassenspezifischen Werte und
ueberschreibt damit den Server-Default. Der Server wird beim Modellstart mit
der Kategorie des ersten Benchmarks dieser Modellrunde konfiguriert.

## Umsetzungsstand (19.10.2026)

Die Policy ist implementiert. Die Registry bleibt SSOT; die Recherche-
Historie bleibt im `sampling`-Block erhalten und ist weiterhin abrufbar.

| Bereich               | Umsetzung                                                                                                               |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Policy-Quelle         | `src/sampling_policy.py` - Klassenwerte, Thinking-Profil, Instruct-Profil                                               |
| Kategorie-Defaults    | `src/benchmark_config.py` bezieht die Werte aus der Policy statt sie zu duplizieren                                     |
| Reasoning-Stufe       | `medium` generell; Blueprint-Werte duerfen sie nicht absenken; Antwort-Budget 4096, Thinking-Budget 2048                |
| Laufzeitprioritaet    | `get_model_config()` nutzt die Klassenwerte; Registry-Sampling und GUI-Werte ueberschreiben sie nicht mehr              |
| Server-Startparameter | `src/parameter_bindings.py` + `src/providers/llama_cpp_args.py` reichen `--temp`, `--top-p`, `--top-k`, `--min-p` durch |
| Kategorie-Uebergabe   | `src/providers/llama_cpp_provider.py` und `src/model_manager.py` setzen die Klasse vor dem Server-Start                 |
| Argument-Manifest     | `src/registry_tool.py` schreibt die Policy-Werte als `request_defaults`                                                 |
| Preset-Export         | unveraendert ohne Sampling-Werte (bewusste Entscheidung)                                                                |

**Verifikation (gemessen):**

- Vollsuite: 1.671 Tests bestanden; `ruff check src/` und der fokussierte
  mypy-Scope ohne Befund; `registry_tool.py validate --ci` mit 0 Blockern.
- Echter Serverstart mit `llama-server.exe` und einem lokalen Gemma-4-12B
  Q4_K_XL: die gesetzten Flags appeared im Server-`/props` unter
  `default_generation_settings` als `temperature 0.7`, `top_p 0.95`,
  `top_k 20`, `min_p 0.0` - statt der Server-Defaults (0.80/40/0.95/0.05)
  und statt der lokalen `config.ini` (`temp 1.0`).

## Offene Punkte

- **Unbelegte Herstellerangaben.** Fuer Qwen3.5/Qwen3.6 wurde kein expliziter
  Greedy-Warnhinweis verifiziert, nur fuer Qwen3 und Qwen3.8. Fuer REAP wurde
  verifiziert, dass es Expert-Pruning ist - **nicht** eine Quelle fuer
  Wiederholungsschleifen. Die REAP-Beobachtung bleibt lokale Erfahrung.
- **Messung fehlt.** Die Parameter sind literatur- und herstellerseitig
  begruendet, aber nicht in diesem Projekt gemessen. Der gepaarte Screening-
  Lauf aus PLANUNG.md (Varianten A-D) liefert die fehlenden Qualitaets-,
  Token- und Latenzdaten.
