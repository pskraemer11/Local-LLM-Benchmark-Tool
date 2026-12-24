---
status: accepted
date: 2026-12-24
---

# KV-Cache-Paare werden seitenweise erhalten (gemischte Paare erlaubt)

## Context

`normalize_kv_pair` symmetrisierte jedes K/V-Paar zu `q4_0/q4_0` oder
`q8_0/q8_0`. Das war die Antwort auf ein altes Backend-Verhalten: LM
Studios gebündelter llama.cpp-Build konnte gemischte KV-Quantisierung
nicht und fiel auf F16 zurück. Die heutigen lokalen Backends können es
— der native Build mit kompilierten FlashAttention-Paaren (u. a.
`q8_0/q5_1`, `q5_1/q5_1`) und LM Studios gebündeltes Backend in neuerer
Version (Nutzerangabe, 24.12.2026). Der Nutzerstandard ist K `q8_0` /
V `q5_1`, für sehr große Modelle `q5_1/q5_1` — beides war unter der
alten Politik wirkungslos (wurde zu `q8_0/q8_0` bzw. `q4_0/q4_0`
gerundet und in der Registry-Datei zurückgedreht).

## Decision

Explizite K/V-Typen werden je Seite kanonisiert und erhalten
(`src/kv_cache_policy.py`). Fehlende Seite spiegelt die gesetzte,
beide fehlend bleibt Provider-Default `q8_0/q8_0`, Müllwerte werfen
weiterhin fail-closed. Die LM-Studio-Effektivprüfung vergleicht
seitenweise und lehnt F16-Rückfall/`invalid` als Mismatch ab. TabbyAPI
kann nur symmetrische Modi — ein unabbbildbares Paar verweigert den
Load dort laut, statt still auf den Server-Default zu fallen.

## Consequences

- Seither sichtbare, vorher verdeckte seitenweise KV-Differenzen in
  `status`/`compare` (24 config_changes am 24.12.) — Anzeige, kein
  automatischer Import.
- Keine Paar-Allowlist: Exotische Paare ohne kompilierten
  FlashAttention-Kernel können nativ mit F16-Fallback laufen (nur im
  Server-Log sichtbar); im LM-Studio-Pfad fängt der
  Effektivvergleich das ab.
- Verworfene Alternative: Symmetrisierung beibehalten und den
  Nutzerstandard auf `q8_0/q8_0` bzw. `q4_0/q4_0` umdeuten — verworfen,
  weil sie Speicher-/Qualitätsabsicht des Standards still verändert
  hätte.
