# Einstellung MoE-Parameter für K2-Horizon-Mova-36B-A4B und unsloth/gemma-4-26b-a4b-it@iq3_xxs

*User:
Kontext: LLM Interferenz, Windows, CUDA, RTX Karte mit 16Gb VRAM, Backend llama.cpp, llama-server.exe.

Frage zu Modell `NANI-Nithin/K2-Horizon-MoVA-36B-A4B-IQ2_M.gguf`: wie kann ich Experten auf CPU und GPU aufteilen? Das Modell passt mit Kontextlänge ctx 65 k nur knapp ins VRAM.
Wie kann ich Layer und Experten am Besten aufteilen, ohne dass das Modell langsamer, oder besser sogar noch schneller wird?

...
Das konkrete Modell ist aus LM Studio im GGUF-Format, je nach Layer quantisiert:
0.01.249.898 I llama_model_loader: - type  f32:  392 tensors
0.01.249.898 I llama_model_loader: - type q8_0:   36 tensors
0.01.249.899 I llama_model_loader: - type q6_K:  171 tensors
0.01.249.899 I llama_model_loader: - type iq4_nl:   29 tensors
0.01.249.900 I llama_model_loader: - type iq3_s:    1 tensors
0.01.249.900 I llama_model_loader: - type iq2_s:   29 tensors
0.01.249.901 I print_info: file format = GGUF V3 (latest)
0.01.249.902 I print_info: file type   = IQ3_XXS - 3.0625 bpw

...

Prüfe den Chatverlauf und die angegebenen Daten nochmals gründlich. Welche Empfehlung und Berechnungsgrundlage kannst Du für die Experten-Parameter geben?

---
*DuckAI:
Du hast jetzt genügend Angaben für eine **brauchbare Parameterabschätzung**, aber noch nicht für eine exakte Cachegröße in MiB.
Entscheidend ist, die Modellparameter, den GGUF-Speicherbedarf und die Cache-Belegung auseinanderzuhalten.

**Was deine Logzeilen festlegen:** Es gibt 100 geroutete Experten pro MoE-Layer, pro Token werden 8 davon ausgewählt, und die Experten-FFN-Breite ist 768.
Die Metadaten nennen außerdem 3 führende dichte Layer und MoE in jedem folgenden Layer. Wenn das Modell 24 Layer hat, wären das 21 MoE-Layer.
Die Anzahl 24 steht aber nicht in den hier geposteten Zeilen – bitte für diese Rechnung im Log nach `block_count` suchen.

Bei der üblichen SwiGLU-Expertstruktur hat jeder Expert drei Gewichtsmatrizen: Gate, Up und Down. Mit Modellbreite \(H\) ergibt sich als grobe Parameterzahl pro Expert:

    P_{Expert} ~ 3 x H x 768

Für 21 MoE-Layer wären insgesamt etwa 21 x 100 x P_{Expert} Expert-Parameter gespeichert; bei einem Token werden davon 21 x 8 x P_{Expert} ausgewählt.
Diese Rechnung setzt die drei Matrizen ohne zusätzliche Bias-Parameter voraus. Für die genaue GGUF-Rechnung sollte man die Tensorformen des konkreten Modells verwenden.
Die Modellbreite \(H\) ist in deinen Angaben noch nicht enthalten; sie steht normalerweise im Log als `embedding_length`.

**Was daraus für den MoE-Cache folgt:** Die llama.cpp-Dokumentation beschreibt `--moe-cache-mib` als VRAM-Budget für häufig verwendete Experten, deren Gewichte im Host-RAM liegen.
Der Cache wird zwischen den GPUs wie die Layer aufgeteilt. Die Doku sagt auch, dass er mindestens die Experten für einen Token halten können muss;
große Batches laden weiterhin benötigte Experten hoch, statt den Cache wie beim kleinen Decode-Batch zu befüllen.

Als **untere grobe Abschätzung** für einen Token wären bei 21 MoE-Layern \(21 x 8 = 168\) geroutete Experten-Slots nötig.
In Byte ausgedrückt:

    B_{Minimum, grob} ~ 168 x B_{Expert}

Dabei ist B_{Expert} der tatsächliche quantisierte Speicherbedarf eines Experts im GGUF – nicht seine Zahl an Parametern.
Die Angabe `3.0625 bpw` ist ein Gesamtmittel über die Datei.
Weil deine Tensoren auf `q6_K`, `iq4_nl`, `iq2_s` und weitere Typen verteilt sind, lässt sich daraus **nicht zuverlässig**
der Speicherbedarf gerade der Expert-Tensoren ableiten.
Dafür braucht man die Expert-Tensorformen und ihre tatsächlichen Quantisierungstypen.

Außerdem zeigt dein Log `attention.value_expert_count = 64` und `attention.value_expert_used_count = 4`. Das sind MoVA-Value-Experten.
Ich würde sie **nicht automatisch** in die obige 100/8-Expert-Rechnung einbeziehen:
Die genannten MoE-Cache-Optionen beziehen sich auf MoE-Experten, und ob dein konkreter Backend-Build auch MoVA-Value-Tensoren darin cached,
 muss das Log bzw. der Quellcode dieses Builds bestätigen.

**Meine Empfehlung für deine 16-GB-Karte:**
Bei „65k passt gerade so“ würde ich nicht mit einem großen Expert-Cache starten.
Der Cache braucht zusätzlich VRAM neben Gewichten, KV-Cache und CUDA-Arbeitspuffern.
Lass zunächst genügend Reserve und teste `--moe-cache-mib` nur, wenn dein LM-Studio-Backend die Option tatsächlich akzeptiert.
Für die Größenwahl ist das offizielle `moe-cache-tune.py` hilfreicher als eine Schätzung aus dem Modellnamen:
Es misst mehrere Cachegrößen und CPU-Anteile auf der eigenen Maschine und empfiehlt anhand dieser Tests.

Konkret brauchst du für die engere Rechnung noch diese drei Logwerte:
`block_count`, `embedding_length` und die Tensorliste mit **Name, Form und Quantisierung** der Expert-Gewichte.
Bis dahin ist 168 x B_{Expert} nur eine strukturelle Näherung – keine exakte MiB-Angabe und keine Empfehlung,
den Cache mindestens auf genau diesen Wert zu setzen.

*User:
0.00.580.136 I llama_model_loader: -                            k2-horizon.expert_count u32              = 100
0.00.580.136 I llama_model_loader: - kv  13:               k2-horizon.expert_used_count u32              = 8
0.00.580.136 I llama_model_loader: - kv  14:            k2-horizon.attention.key_length u32              = 128
0.00.580.137 I llama_model_loader: - kv  15:          k2-horizon.attention.value_length u32              = 128
0.00.580.137 I llama_model_loader: - kv  16:     k2-horizon.attention.group_norm_groups u32              = 2
0.00.580.138 I llama_model_loader: - kv  17:            k2-horizon.rope.dimension_count u32              = 128
0.00.580.138 I llama_model_loader: - kv  18:      k2-horizon.expert_feed_forward_length u32              = 768
0.00.580.139 I llama_model_loader: - kv  19:       k2-horizon.leading_dense_block_count u32              = 3
0.00.580.139 I llama_model_loader: - kv  20:              k2-horizon.moe_every_n_layers u32              = 1
0.00.580.140 I llama_model_loader: - kv  21:             k2-horizon.expert_shared_count u32              = 1
0.00.580.140 I llama_model_loader: - kv  22:             k2-horizon.expert_weights_norm bool             = true
0.00.580.141 I llama_model_loader: - kv  23: k2-horizon.expert_shared_feed_forward_length u32              = 768
0.00.580.142 I llama_model_loader: - kv  24:            k2-horizon.expert_weights_scale f32              = 2.500000
0.00.580.142 I llama_model_loader: - kv  25:              k2-horizon.expert_gating_func u32              = 2
0.00.580.143 I llama_model_loader: - kv  26:    k2-horizon.attention.value_expert_count u32              = 64
0.00.580.143 I llama_model_loader: - kv  27: k2-horizon.attention.value_expert_used_count u32              = 4

...

0.00.580.126 I llama_model_loader: - kv   4:                     k2-horizon.block_count u32              = 48
0.00.580.127 I llama_model_loader: - kv   5:                  k2-horizon.context_length u32              = 524288
0.00.580.127 I llama_model_loader: - kv   6:                k2-horizon.embedding_length u32              = 2560
0.00.580.128 I llama_model_loader: - kv   7:             k2-horizon.feed_forward_length u32              = 6144
0.00.580.128 I llama_model_loader: - kv   8:            k2-horizon.attention.head_count u32              = 32
0.00.580.129 I llama_model_loader: - kv   9:         k2-horizon.attention.head_count_kv u32              = 8

...

*DuckAI:
Damit lässt sich die Architektur jetzt deutlich genauer berechnen – und eine frühere Annahme muss ich korrigieren:
**Bei 48 Layern, davon 3 dichte Layer, sind es nach deinen Metadaten 45 MoE-Layer**, nicht 21.
Ich hatte die Layerzahl vorher nicht und hätte die frühere 21-Layer-Beispielrechnung nicht auf dein Modell übertragen dürfen.

Unter der üblichen SwiGLU-Struktur mit Gate-, Up- und Down-Matrizen gilt:

    P_{Expert} ~ 3 x 2560 x 768 = 5.898.240 {Parameter}

Damit ergeben sich:

- **Geroutete Expertengewichte insgesamt:** 45 x 100 x P_{Expert} ≈ **26,54 Milliarden Parameter**
- **Geroutete Experten pro Token:** \(45 x 8 x P_{Expert} ≈ **2,12 Milliarden aktive Parameter**
- **Shared Experts:** Zusätzlich gibt es 45 immer verfügbare Shared-Expert-Gewichte, zusammen ≈ **265 Millionen Parameter**.
Ich würde sie nicht automatisch zum MoE-Cachebedarf zählen; ob dein Backend sie cached, muss dessen Verhalten zeigen.

Für eine **grobe Speicherabschätzung** kann man die gemeldeten 3,0625 bpw einsetzen. Das ergibt etwa **2,26 MB (2,15 MiB) pro Expert**.
Für die 8 gerouteten Experten in jedem der 45 Layer wären das ungefähr **776 MiB**.
Würden die Shared Experts ebenfalls im selben Cache landen, kämen grob **97 MiB** hinzu; zusammen also etwa **872 MiB**.

Das ist eine Näherung, **keine exakte Cachegröße**: 3,0625 bpw ist der Mittelwert der GGUF-Datei, nicht der nachgewiesene Bitbedarf der Expert-Tensoren.
Deine Typ-Zählung zeigt außerdem gemischte Quantisierung.
llama.cpp beschreibt den Cache als VRAM-Budget für häufig verwendete CPU-residente Experten und verlangt, dass er mindestens die Experten für einen Token aufnehmen kann;
die tatsächliche Belegung hängt von den Tensoren und der Cache-Implementierung ab. <citation src="2"></citation>

**Meine Empfehlung:** Miss zuerst, wie viel VRAM nach Modellladung und bei `ctx 65k` tatsächlich frei bleibt.
Wenn weniger als ungefähr **1 GiB** frei ist, würde ich keinen Cache in dieser Größenordnung erzwingen – er kann mit KV-Cache und
CUDA-Puffern um VRAM konkurrieren und zum OOM führen. Wenn mindestens rund **1,2–1,5 GiB** frei sind, teste zunächst **768 MiB**, dann **1024 MiB**,
und vergleiche Decode-Tokens/s sowie Stabilität. Das sind Teststufen, keine garantierten optimalen Werte.
Falls dein konkretes LM-Studio-Backend die Cache-Option unterstützt, ist dessen `moe-cache-tune.py`-Tuning hilfreicher als die Näherung mit dem globalen bpw-Wert.

Für eine exakte Rechnung bräuchte man noch die GGUF-Tensorliste für die Expert-Gewichte – Tensorname, Form und Quantisierungstyp.
Die Modellmetadaten liefern nun die Parameterzahl, aber nicht, wie viele Bytes gerade diese Expertentensoren in deinem quantisierten GGUF belegen.

=================================

*User:
Die gleiche Berechnung möchte ich gerne für das Modell `unsloth/gemma-4-26b-a4b-it@iq3_xxs` wissen.
HF-Modellkarte: https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF
config.json: https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF/blob/main/config.json

*DuckAI:
Für **`unsloth/gemma-4-26B-A4B-it-GGUF` in UD-IQ3_XXS** ergibt sich diese Näherung.
Die Modellkarte nennt 30 Layer, 128 geroutete Experten, 8 aktive Experten pro Token und einen Shared Expert;
die `config.json` gibt Modellbreite \(H=2816\) und Expert-FFN-Breite \(F=704\) an.

Unter der üblichen Expertstruktur mit Gate-, Up- und Down-Projektion:


    P_{Expert} ~ 3HF = 3 x 2816 x 704 = 5.947.392 Parameter

**Geroutete Experten:**

    - Insgesamt: 30 * 128 * 5.947.392 ≈ **22,84 Milliarden Parameter**
    - Für ein Token aktiv: 30 * 8 * 5.947.392 ≈ **1,43 Milliarden Parameter**
    - Zu cachende geroutete Experten-Slots für einen Token: 30 * 8 = 240

Gemma 4s Shared Expert ist laut Architekturangabe **dreimal so groß** wie ein normaler Expert.
Das entspricht etwa **17,84 Millionen Parametern pro Shared Expert** bzw. **535 Millionen über 30 Layer**.
Er ist ständig aktiv, aber ich rechne ihn unten nicht automatisch zum *MoE-Expert-Cache* hinzu:
Ob der LM-Studio-/llama.cpp-Build ihn dort mitbehandelt, muss der GGUF-Log oder das Backend zeigen.

Bei durchschnittlich **3,0625 bpw** – nur als Modellmittel angesetzt – wären das etwa **2,28 MB bzw. 2,17 MiB je geroutetem Expert**.
Für die 240 Expert-Slots eines Tokens ergibt sich damit:

    240 x 2,17 MiB ~ 521 MiB

Das ist die **grobe Mindestgröße für den gerouteten Ein-Token-Fall**, nicht ein exakter Messwert.
Würde der Cache auch die 30 Shared Experts aufnehmen, kämen wegen ihrer dreifachen Breite rechnerisch weitere rund **195 MiB** hinzu.
Das ergäbe etwa **716 MiB**.
Die llama.cpp-Dokumentation beschreibt die Cachegröße als VRAM-Budget und weist auf die nötige Kapazität für die Experten eines Tokens hin;
die konkrete Belegung hängt von den tatsächlichen Tensoren und der Cache-Implementierung ab.

**Empfehlung für deine 16-GB-Karte:** Wenn nach Laden des Modells und Einstellen deines Kontexts noch ausreichend VRAM frei ist,
wäre **768 MiB** ein sinnvoller erster Testwert; danach **1024 MiB** vergleichen.
Nicht blind setzen: Miss den tatsächlich freien VRAM unter deiner gewünschten Kontextlänge und lass Reserve für KV-Cache und CUDA-Puffer.
Die angegebene Downloadgröße von rund **11,4 GB** für UD-IQ3_XXS ist die GGUF-Dateigröße, nicht der garantierte VRAM-Verbrauch nach dem Laden.

Die Zahl **521 MiB** bleibt eine Schätzung, weil das globale bpw nicht zwingend dem Expertenteil entspricht – besonders bei dynamischen UD-Quants.
Für den exakten Wert braucht man aus deinem konkreten GGUF die Expert-Tensorformen und deren Quantisierungstypen.
Prüfe außerdem im GGUF-Log, ob `block_count=30`, `expert_count=128`, `expert_used_count=8` und `expert_feed_forward_length=704` bestätigt werden;
falls die Zahl der MoE-Layer nicht 30 ist, skaliert die Rechnung proportional mit dieser Layerzahl.
