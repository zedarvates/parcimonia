# Parcimonia cloud

Private French working surface and stateless MCP endpoint for an input-only,
deterministic subset of Parcimonia. The registered Sites identity is stored in
`.openai/hosting.json`. Registration does not prove publication.

## Tools and boundaries

- `parcimonia_help`: version, limits and capabilities.
- `parcimonia_route`: shadow routing over caller-declared candidates and estimates.
- `parcimonia_compare`: conservative paired pipeline comparisons.
- `parcimonia_context`: verbatim context preservation without a relevance backend.
- `parcimonia_requirements`: supplied requirement/test links and test fingerprints.
- `parcimonia_review`: full review for sensitive paths, abstention otherwise.

This JavaScript port is not the entire Python package or the local Botte adapter.
It does not index local skills, read directories, rewrite chat transcripts, call
models, execute routes or grant authorization. Every proposal has
`auto_act_allowed=false`. Declared confidence is uncalibrated. Supplied passing
test results are not independently verified. Costs must share a unit; unknown
cost remains unknown. Pipeline deltas never certify project-wide savings.

Context matches Python's no-backend fallback: all blocks are retained verbatim.
A missed size target is reported. This subset does not claim token savings.

## Access and data

Sites owns the private hosting boundary and OAuth connection. Browser pages and
data-bearing calls additionally require `oai-authenticated-user-id`, supplied by
the hosting boundary. Discovery contains no private data. A service token alone
cannot stand in for an authenticated user. Origin checks reject cross-origin
requests. The local preview simulates identity only on `127.0.0.1`.

No application persistence, prompt telemetry, secrets or model calls are configured.
Hosting infrastructure may process technical logs under its own policy. Examples
are synthetic and clearly marked. Reports are exported to the user's device.
Inputs are limited to 256 KiB, 128 rows per list and 24 JSON nesting levels.

## Provenance and parity

The Worker ports bounded behavior from `src/tiberium_ai/router.py` and
`agent_recipes/{recipes,benchmark}.py`. `scripts/python-parity.py` generates 37
synthetic references against the existing Python implementation. Tests compare
selection/abstention, verbatim Unicode context, test-source hashes, review depth
and paired comparison fields. Cloud schemas are intentionally stricter.

State fingerprints use versioned `cloud-json/1` encoding, not Python state identity:
JavaScript cannot preserve Python int/float distinctions. Test-source string hashes
match Python canonical string fingerprints. Complete Python-package equivalence
and calibrated semantic relevance are not claimed.

## Local checks

```text
python scripts/python-parity.py
node --test tests/cloud.test.mjs
node scripts/build.mjs
node scripts/validate-artifact.mjs
node scripts/preview.mjs
```

Preview: `http://127.0.0.1:8791`. The build emits `dist/server/index.js` and
`dist/.openai/hosting.json`. No dependencies or installation are required.

## Publication

Use the Sites hosting workflow and preserve this project's identity. It commits
the dedicated Site repository with message `Update Site source`, pushes it, and
packages the build. The user's explicit commit authorization is required first.
Do not stage or commit the enclosing TiberiumAI repository.

After successful deployment, read `get_site(include_mcp_connection=true)` and
suggest the exact provisioned private plugin ID. Installation/connection remains
a user action; verify a read-only tool call afterward. Do not create a separate
app or local MCP configuration. Public marketplace submission is a later gate.

MCP follows the [Streamable HTTP specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).
