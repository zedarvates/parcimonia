# Architecture

This document has two halves. The first describes the **target architecture**;
components listed there must not be assumed to be wired into the current
prototype. The second is an **implemented map** of what actually exists under
`src/`, `plugins/` and `cloud/` today. The routing policy stays in
[Shadow routing policy](SHADOW_ROUTING.md).

## Target architecture

Parcimonia is an orchestration and economic-routing layer, not a replacement foundation model.

```text
User / Application
        |
Agent / Planner / LLM
        |
        v
+------------------------+
|     Parcimonia Core    |
|------------------------|
| Task normalizer        |
| Capability discovery   |
| Candidate generator    |
| Cost/risk estimator    |
| Policy gate            |
| Router                 |
| Evidence collector     |
| Verifier               |
| Escalation controller  |
+------------------------+
   |    |    |    |    |
   v    v    v    v    v
 rules cache KNN tinyNN LLM/tools
```

### Typed contracts (target)

- **Task**: stable task ID, kind, inputs, output schema, evidence level, risk class, locality policy, latency/cost budgets.
- **CandidateRoute**: route ID, capability IDs, estimated cost/latency, confidence, hardware requirements, known failure modes, evidence plan and fallback.
- **Decision**: selected route, rejected candidates, rationale, policy checks, uncertainty and shadow/active mode.
- **Evidence**: input fingerprint, versions/SHAs, outputs, verifier results and measured resources.

### Candidate layers (target)

T0 deterministic, T1 cache/proof reuse, T2 KNN, T3 nano-NN, T4 micro-NN /
predictive specialist, T5 small local LLM, T6 large local/cloud model. The
router may skip layers.

### Other target components

Shadow mode: V0 proposes an alternative route beside the baseline and does not
silently replace it. Botte Secrète remains the broader agent/tool orchestration
system (CapabilityAtlas exposes capabilities; Parcimonia chooses economical
combinations and evidence-aware escalation). ShardJEPA is a predictive
capability whose use, confidence threshold and escalation Parcimonia decides.

### Safety properties (target)

- deterministic hard-stop policies outrank learned routing
- uncertain routes abstain or escalate
- measured and estimated costs are distinct
- capability versions are recorded
- production activation is explicit
- no model self-promotion based only on its own score
- high-risk actions require independently verifiable evidence

## Implemented map

The Python package is `src/tiberium_ai` (~40,000 lines): about 145 flat modules
plus three sub-packages, `agent_recipes/`, `assets/` and `decisions/`. The
import name stays `tiberium_ai`; there are no runtime dependencies.

### Routing spine (wired, shadow mode)

`contracts.py`, `router.py` (`ShadowRouter`), `escalation.py`,
`verification.py`, `registry.py`, `measurement.py`, `observations.py`,
`active.py`, `benchmark.py` and `resources.py` implement the V1 gates and run end to end on the deterministic fixture corpus (`examples/fixture_suite.py`). Nothing replaces a production route; every decision is advisory.

### Import-graph pivots

By internal import count: `verification` (37), `router` (22), `contracts` (18), `decision_json` (15), `reflex` (13), `assets` (12), `task_signature` (11). `verification.py` is the base layer most modules build on; `contracts.py` holds the frozen dataclasses (`Task`, `CandidateRoute`, `Decision`, `Evidence`).

### Functional families

- `assets/` (moved from `asset_*`): catalog, inspection, media/text probes and
  enrichment, tag journal and review. See [asset perception](ASSET_PERCEPTION.md).
- `context_*` (8 modules): bounded context selection, annotation, provenance,
  review and comparison.
- `signature_*` plus `task_signature.py`: prompt signatures, cascade, ingest,
  corpora, escalation and backends. See [Task signatures](INTEGRATIONS.md).
- `audit.py`, `audit_score.py`, `audit_store.py`, `audit_calibrate.py`,
  `audit_corpus.py`: deterministic static audit. See [static audit](STATIC_AUDIT.md).
- `compact_memory.py`, `memory_capture.py`, `memory_execution.py`,
  `memory_replay.py`: bounded-context capture and replay; `decisions/`
  (moved from `decision_adapter.py`): typed-decision routes. See
  [decision adapter](DECISION_ADAPTER.md).
- `tev1_transport.py`, `tev1_cases.py`, `tev1_permutations.py`, `tev1_comparison.py`: local Ollama shadow transport and corpora.
- `screenshot_scoring.py`, `screenshot_calibration.py`, `visibility_*`, `visual_resolution.py`, `independent_visual_review.py`: screenshot scoring and visibility gates, v1 and v2 variants side by side.
- `reflex.py`, `reflex_calibrate.py`, `reflex_corpus.py`, `reflex_local.py`: typed reflex engine behind a `Protocol`.
- Experimental pilots shipped in the package: `heldout_asks.py`, `real_asks.py`,
  `criterion_questions.py`, `provider_answers.py`, `decision_gym.py`,
  `meta_loop.py`, `goal_scoring_loop.py`, `re_investigation.py`,
  `re_investigation_bench.py`.

### Other subsystems

- Shadow orchestration (advisory only): `pipeline.py`, `director.py`,
  `continuation.py`, `turn_dispatch.py`, `surface.py`, `webbrain.py`,
  `world_model.py`; project planning: `kanban.py`, `roadmap.py`.
- Optional import-guarded backends: `jeff_backend.py`, `laya_backend.py`;
  bounded local clients: `local_chat.py`, `local_probe.py`, `local_compute.py`.
- Opt-in continuity and knowledge: `inception.py`, `inception_cli.py`,
  `knowledge_cli.py`, `knowledge_crosswalk.py`, `knowledge_import.py`, `knowledge_local_export.py`.
- Deterministic reasoning: `feasibility.py`, `reduced_feasibility.py`,
  `reductions.py`, `two_sat.py`.

### Entry points and components

- `parcimonia` CLI: `src/tiberium_ai/agent_recipes/` (declared in
  `pyproject.toml`); `parcimonia-inception` CLI: `src/tiberium_ai/inception_cli.py`.
- `plugins/parcimonia-local/`: advisory local MCP plugin (`server.py`); its
  `_vendor/` copies are recorded with provenance in `SOURCES.json` and hashed
  in `FILES.json`. `cloud/parcimonia-site/`: Cloudflare Workers site,
  independent of the Python package.

### Known structural risks

- The top level is still a flat, prefix-named namespace (~145 modules); the migration below is the ongoing answer.
- `src/tiberium_ai/__init__.py` (632 lines) imports 49 internal modules and
  re-exports about 296 names, so almost everything is public API by default.
- Largest modules: `signature_backends.py` (899), `task_signature.py` (834),
  `repo_evidence.py` (718), `inception.py` (629), `evidence_workflow.py` (594),
  `surface.py` (571).
- Some modules import private (`_`-prefixed) helpers from sibling modules.

## Package layout migration (in progress)

The package is being regrouped into sub-packages while every existing import path keeps working: an old path becomes a compatibility alias, and the module object registered under the old name **is** the implementation.

- `src/tiberium_ai/decisions/` — the former 1,646-line `decision_adapter.py`
  is split into `_shared.py`, `core.py`, `two_stage.py`, `scored.py`,
  `verifiers.py` and `io.py`; `src/tiberium_ai/decision_adapter.py` remains as
  a re-export facade (171 lines).
- `src/tiberium_ai/assets/` — the twelve `asset_*` modules moved from the top
  level; each old path (for example `src/tiberium_ai/asset_catalog.py`) is a
  shim that aliases the implementation through `sys.modules`.
- Next candidates: the `signature_*`, `context_*` and memory families.
