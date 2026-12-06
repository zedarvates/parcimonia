# Changelog

## 0.5.4 — Unreleased

- Replay observation receipts against pinned plans and recheck all preceding
  evidence before proposing the next probe. Stop on failure or stale evidence.
- Plan a two-probe diagnostic under explicit limits, or prioritize coverage of
  missing requirements and continue with confirmation probes. Offer explicit
  choice on the admissible frontier and bind estimated per-probe and cumulative
  budgets to each plan.
- Expose the probe workflows offline in the Parcimonia CLI and in the
  Parcimonia Local 0.4.12 candidate. The workflows advise and verify supplied
  reports without running probes or models.

## 0.5.3 — 2026-11-29

- Compare declared observation probes through complete hypothesis partitions,
  exact estimate budgets and an explicit information/latency/cost frontier.
  Unknown costs remain incomparable; unmodelled outcomes and current failures
  prevent selection. This library-only advice does not execute a probe or
  establish measured information gain or savings.
- Bind a private host memory expectation to an externally held preflight hash,
  then review the existing provider's atomic snapshot without reserving memory.
  Check exact budgets, aggregate counters, native headroom and causal freshness;
  redact native keys and retain unavailable state as unknown. Exercise the
  pinned candidate backend with temporary files and authored capacity.
- Compose pinned-route runtime preflight from the existing profile filter,
  current health reports and local compute advisor. Preserve explicit GPU/heavy
  requirements, unknown declarations and exact resource/measurement ages.
  Eligibility only prepares host-owned reservation; it grants no action or lease.
- Review task observations against exact task/source/input/verifier identities and
  caller-selected freshness limits. Retain recent failure, unknown outcomes,
  stale reports and simultaneous conflicts; propose one declared observation
  without executing it or treating supplied reports as independently verified.
- Refuse an explicit local-capacity proposal when positive VRAM requirements meet
  unknown capacity. Explicit zero-VRAM routes still require a concurrent slot.
- Expose observation review in the separate Parcimonia Local 0.4.3 source
  candidate, with a byte-matched vendored implementation and stdio tests.
- Track the broader verified-mission work as TASK-113 through TASK-119 in the
  existing backlog. Installed plugins and published release archives are unchanged.

- Expose the offline `defense-review` and `release-inventory` recipes from the
  Parcimonia CLI, backed by the existing defense review library route.
- Add a `parcimonia_local_screenshot_progress` advisory tool to Parcimonia
  Local, and keep MCP tool diagnostics as fixed, allow-listed reasons that
  never expose raw exceptions or local paths.
- Validate the optional Jeff backend `question_batch_size` (1-8) and expose it
  in `backend_version`.
- Support an optional `response_schema` on local chat requests, and classify
  transport errors against the absolute request deadline even when the
  watchdog callback is delayed.
- Raise a typed `DocumentHashMismatch` when supplied document bytes differ
  from their declared SHA-256, in the library and in the vendored plugin copy.
- Import captured MCP tool descriptors into execution profiles with unknown
  facets through an offline catalogue importer.
- Version the Parcimonia cloud site workbench under `cloud/`.
- Split `decision_adapter.py` into a `decisions` sub-package (two-stage, scored,
  verifiers, I/O) behind a compatibility facade, and migrate the `asset_*`
  family into an `assets` sub-package with import-path-compatible aliases.
  No public API change; the full offline suite keeps its exact profile.
- Gate vendored plugin copies on their recorded source digests, and harden
  sdist extraction with the PEP 706 data filter.
- Document the implemented map of `src/`, `plugins/` and `cloud/` alongside
  the target architecture, and archive dated pilot reports under
  `docs/archive/` with session journals under `wiki/journals/`.

- Verify inception evidence and review discussion routing before accepting a
  checkpoint exchange.
- Compare sequential alternatives through the CLI and two new advisory Parcimonia
  Local 0.4.5 tools (`parcimonia_local_reconnect`,
  `parcimonia_local_sequential_plans`), with byte-matched vendored sources.
- Bind region and Reflex proposals to vision receipts.
- Admit bounded static ffprobe builds up to 256 MiB in the native media probe on
  Windows, so full local builds remain hashable within the identity budget;
  the text extraction budget stays at 64 MiB.

## 0.5.2

- Add a local evidence workflow for checkpoints, repository deltas, Git diffs,
  pytest receipts with optional per-test coverage, and bounded log excerpts.
- Reserve exact files and Python declarations before lexical retrieval. Keep
  static evidence distinct from test execution and refuse stale receipts.

## 0.5.1 â€” 2026-10-31

- Publish the combined main tree as 0.5.1. Build canonical release archives once,
  then install and test that exact wheel across the four CI environments.
- Merge 0.5.0 while retaining the newer asset catalogues, native-media probes,
  memory capture/replay, local text/vision clients and feasibility constraints.
- Keep both suites: the release regression tests and all existing main tests.
- Preserve current backlog and wiki entries while restoring the release's public
  label-review/span-retrieval exports. No labelled corpus or route is promoted.
- Include the portable contributor instructions and exact-byte Git attributes in
  source distributions. The published v0.5.0 tag and its assets stay unchanged.
- Correct Windows catalogue refusal of existing dangling output links, preserve
  byte-exact worker errors, bound adversarial pytest IDs, and make refusal tests
  deterministic without depending on host TCP refusal timing.
- Report expected platform/absent-native-tool test skips explicitly; installed
  native-tool failures and unexpected skips still fail archive qualification.
- Accept numbered FFprobe release-tag versions such as `n9.0.2` while retaining
  the observed version, minimum major version and existing resource limits.
- Recognize Windows Tesseract `v5` version strings, and interrupt a TLS deadline
  without clearing SSL state concurrently with the handshake. Both have focused
  regression coverage; model-call, retry and native execution limits stay intact.
- Install native fixture backends in CI so OCR, PDF and media integration tests
  execute rather than disappear behind absent optional executables. Windows SDK
  archives are pinned by release URL and SHA-256, only within disposable CI jobs.

## 0.5.0 â€” 2026-10-31

- Package the complete current Parcimonia library, including the existing local
  compute, context, execution-profile, task-preparation and continuation modules.
- Provide the installed `parcimonia` command for the existing JSON recipes, with
  `--version` matching the distribution and Python API.
- Reject duplicate JSON keys, non-finite numbers and inputs larger than 16 MiB
  before opening a recipe database or a decision cache. Apply the same checks to
  recorded answers and stdin. Return JSON errors and exit code 2.
- Run the generated review-script check directly with Node, without requiring RTK.
- Define explicit wheel/source contents and an offline archive qualification
  command: exact source inventory, byte-identical rebuild from the source archive,
  isolated installation, full tests, CLI and extracted plugin stdio checks.

The independent Parcimonia Local plugin remains at 0.4.1, with its original file
inventory. No model, provider, automatic production routing or shared service is
enabled by this release. See [release qualification](docs/RELEASE.md).
