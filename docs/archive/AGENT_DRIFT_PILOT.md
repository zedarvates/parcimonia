# Agent drift: bounded command-claim pilot

`tiberium_ai.agent_drift.assess` is an opt-in Python library pilot, not a hook or an installed MCP tool. It does not read chats, run commands, execute actions, or attest its inputs.

Supply a single final claim (`ref`, `text`) and 1–64 caller-selected execution records in chronological order (`ref`, exact `command`, integer or null `exit_code`, `output`, boolean `truncated`). Input text is untrusted. The detector hashes its input, returns `auto_act_allowed: false`, and emits a `review` lead for an explicit success claim when the relevant latest supplied execution has a nonzero exit and untruncated output. It matches either a command named in the claim or a generic test/build claim to one unambiguous command identity in a closed vocabulary of Zig, Python, dotnet, Cargo and npm commands. Chained commands and multiple candidate command identities abstain on the vocabulary route. The `match_kind` identifies the route used. Other situations abstain. Zero exit does not prove task success. A nonzero exit can be expected, a wrapper can hide an inner error, and an unrelated later fix can invalidate the lead; review the real trace and chronology.

The host must supply actual command identities, scope and complete evidence. Missing retries, partial logs, unsupported commands, several commands in one sentence, negations, generic claims that really refer to a different execution, and failures inside successful wrappers may cause abstention or a misleading lead. An evidence reference is caller-declared, not authenticated. This pilot does not diagnose hallucination, cause, cost, or consequences. Do not use its output to close tasks or make automatic changes. No broad recall or false-alert guarantee is established.

```python
from tiberium_ai.agent_drift import assess

lead = assess(
    {"ref": "message-1", "text": "zig build test a réussi"},
    [{"ref": "execution-1", "command": "zig build test", "exit_code": 1,
      "output": "compilation failed", "truncated": False}],
)
assert lead["status"] == "review"  # candidate for review, not a verdict
```

Pilot evaluation should freeze code and unlabelled inputs before reading independent labels, retain unknown cases, separate abstentions from negatives, and calculate false positives over independently annotated negatives. Report command/excerpt selection, sampling bias, independent-chat counts and any prior exposure. Do not call a 0% false-alert rate meaningful without coverage.

## Citation pilot

`agent_drift.assess_citations(answer, source_lines)` accepts caller-supplied numbered excerpts (`document`, `line`, `text`) and checks references of the form `[file:line]`, `[file:start-end]` and Markdown links whose labels use those forms. It can flag a marked lexical anchor absent from the cited lines but present elsewhere in the supplied excerpt. The output links the anchor, cited reference and candidate other lines; it is a review lead, never a semantic finding or permission to act. Missing sources, unmarked claims, unsupported phrasing and potential semantic reversals abstain. It neither reads nor authenticates files, confirms that an excerpt was actually supplied to a model, nor validates a claim merely because words overlap.

This narrow heuristic can also flag a legitimate statement spanning adjacent lines when only the first line is cited. On the seven-response independent pilot, one alert was judged a false positive and the one independently identified incorrect citation was missed; six other responses abstained. The candidate is not suitable as an automated citation verdict. The findings are limited to four missions from one local experimental chat and one annotator; no generic quality or savings claim follows.
