# Repro-Issues: model_registry.yaml vs. LM Studio Hub

Generated automatically: 2026-12-24 13:53:11

Source of truth for model facts are the GGUF files (immutable).
The `model_registry.yaml` is editable (python programs/manual) and is
checked here against the Hub `model.yaml` (`metadataOverrides`), which is
shipped by LM Studio and never touched anywhere in the process.

## Validate summary

- **Total issues (validate):** 0
- `template_missing_file`: 0
- `template_missing_config`: 0
- `missing_reasoning`: 0
- `missing_capabilities`: 0
- `missing_blueprint`: 0
- `sampling_invalid`: 0
- `sampling_research_status_invalid`: 0
- `quantization_status_invalid`: 0
- `identity_collision`: 0
- `publisherless_identity_ambiguity`: 0
- `registry_no_config`: 0
- `local_config_pair_invalid`: 0
- `local_binding_missing`: 0
- `local_companion_invalid`: 0
- `reasoning_arch_mismatch`: 0
- `config_context_drift`: 0
- `config_experts_drift`: 0
- `runtime_experts_missing`: 0
- `runtime_experts_exceed_max`: 0
- `config_np_ukv_drift`: 0
- `config_context_too_small`: 0
- `gguf_header_drift`: 0

## Hub deviations (Registry vs. model.yaml)

No deviations between registry and hub model.yaml.

## Hub notes (no model.yaml in local hub)

33 entries have no local hub model.yaml (no comparison possible, manual GGUF check required):

- **tiiuae/falcon3-10b-instruct@q8_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **mradermacher/f2llm-v2-4b@q6_k**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **mradermacher/f2llm-v2-1.7b@q8_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **unsloth/gemma-4-26b-a4b-it@iq3_xxs**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **lmstudio-community/rnj-1-instruct@q8_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **qwen/qwen2.5-coder-14b-instruct@q5_k_m**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **unsloth/gemma-4-12b-it-qat@q4_k_xl**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **lmstudio-community/glm-4.6v-flash@q6_k**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **ista-daslab/qwen3.8-27b-gsq-rco@iq3_xxs**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **magnitudedev/gemma-4-26b-a4b-it-qat-mtp@q4_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **prism-ml/ternary-bonsai-2-4b@q2_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **prism-ml/ternary-bonsai-2-9b@q2_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **lmstudio-community/ernie-4.5-21b-a3b-pt@q3_k_l**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **ista-daslab/inkling-2-mini-gsq-rco@iq3_s**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **lmstudio-community/nvidia-nemotron-3.5-bolt-e4b@q6_k**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **prism-ml/ternary-bonsai-2.5-27b@q2_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **mradermacher/darwin-28b-coder@q3_k_s**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **xylolabs/inkling-2-mini@iq3_xxs**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **xylolabs/qwen3.8-27b@iq3_s**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **xylolabs/muse-glimmer-1.5-30b@iq3_s**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **mradermacher/qwen3.8-27b-i1@iq3_m**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **unsloth/ernie-4.5-21b-a3b-pt@q4_k_s**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **mradermacher/sauerkrautlm-v2-14b-sft-i1@q6_k**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **mradermacher/eurollm-22b-instruct-2512-ft-i1@q4_k_s**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **liquidai/lfm2.5-24b-a2b@q4_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **mradermacher/nemotron-3.5-content-safety@iq4_xs**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **mradermacher/nemotron-3.5-content-safety@q6_k**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **google/gemma-4-e4b-it-qat@q4_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **nari-labs/qwen3.8-27b-nariq-3-0bpw@?**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **unsloth/qwen3.5-9b-mtp@q6_k**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **bartowski/mistralai_voxtral-small-24b-2507@iq3_m**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **qwen/qwen3-asr-1.7b@q8_0**: quant variant without its own model.yaml (base model in hub carries the architecture info)
- **ifm/k2-horizon-7b@q6_k**: quant variant without its own model.yaml (base model in hub carries the architecture info)
