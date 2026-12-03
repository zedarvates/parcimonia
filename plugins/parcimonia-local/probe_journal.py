"""Opt-in local journal for replaying an advisory probe chain by reference."""
from contextlib import ExitStack, closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

from _vendor.decision_json import canonical_digest
from _vendor.mcp_runtime import Server, ToolInputError, dumps, object_args

TOOL = "parcimonia_local_probe_journal"
APPLICATION_ID = 0x50505242
SCHEMA_VERSION = 2
MAX_SESSIONS = 16
MAX_CHECKPOINT_BYTES = 512 * 1024


class ProbeJournalServer(Server):
    def __init__(self, path, tools, dispatch, replay, binding, *, version):
        super().__init__("parcimonia-local", tools, dispatch, version=version)
        self.path = path
        self.replay = replay
        self.binding = binding

    def handle(self, request):
        if (not self.ready or not isinstance(request, dict) or request.get("method") != "tools/call"
                or "id" not in request or not isinstance(request.get("params"), dict)
                or request["params"].get("name") != TOOL):
            return super().handle(request)

        # The transport can refuse a response after calling the tool. Keep the
        # transaction open until the exact response has passed its wire limit.
        with ExitStack() as stack:
            db = None

            def dispatch(args):
                nonlocal db
                try:
                    # Reads and temporary planning choices never publish a checkpoint.
                    write = bool({"scope", "append_trial", "close"} & args.keys())
                    db = stack.enter_context(closing(self.connect(write=write)))
                    return self.call(db, args)
                except sqlite3.Error as exc:
                    raise OSError("probe journal unavailable") from exc

            self.dispatch[TOOL] = dispatch
            try:
                reply = super().handle(request)
                if db is not None and db.total_changes and not reply.get("result", {}).get("isError", True):
                    try:
                        db.commit()
                    except sqlite3.Error:
                        return {"jsonrpc": "2.0", "id": request["id"],
                                "result": self._tool_error("local_resource_unavailable")}
                return reply
            finally:
                del self.dispatch[TOOL]

    def connect(self, *, write):
        if write:
            try:
                descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(descriptor)
            db = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        else:
            if not self.path.exists():
                raise ToolInputError("journal_session_missing")
            db = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, isolation_level=None, timeout=5)
        try:
            if write:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            application = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if (application, version) == (0, 0) and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                if not write:
                    raise ToolInputError("journal_session_missing")
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                db.execute("""CREATE TABLE sessions (
                    id TEXT PRIMARY KEY, checkpoint TEXT NOT NULL, reference TEXT NOT NULL
                )""")
            elif (application, version) != (APPLICATION_ID, SCHEMA_VERSION):
                raise ToolInputError("journal_incompatible")
        except BaseException:
            db.close()
            raise
        return db

    def reference(self, session_id, state):
        return canonical_digest({"session_id": session_id, "verifier_sha256": self.binding, "checkpoint": state})

    def review(self, state, options):
        return self.replay({**state["scope"], **options, "trials": state["trials"], "report_detail": "next_step"})

    def call(self, db, args):
        session_id = args.get("session_id")
        if not isinstance(session_id, str) or str(UUID(session_id)) != session_id:
            raise ValueError("expected a canonical session UUID")
        row = db.execute("SELECT checkpoint, reference FROM sessions WHERE id=?", (session_id,)).fetchone()

        if "scope" in args:
            object_args(args, ("session_id", "scope"), ("trials", "expected_transcript_sha256"))
            if not isinstance(args["scope"], dict) or {"trials", "report_detail", "budget_revision",
                                                       "preferred_probe_id"} & args["scope"].keys():
                raise ValueError("invalid scope")
            trials = args.get("trials", [])
            if not isinstance(trials, list):
                raise ValueError("expected an array of trials")
            opening = {"scope": args["scope"], "trials": trials}
            opening_sha256 = canonical_digest(opening)
            if args.get("expected_transcript_sha256", opening_sha256) != opening_sha256:
                raise ToolInputError("journal_transcript_hash_mismatch")
            if row is None:
                state = {**opening, "accepted_appends": [], "opening_id": uuid4().hex}
                reference = self.reference(session_id, state)
            else:
                encoded, reference = row
                state = json.loads(encoded)
                saved = {"scope": state["scope"], "trials": state["trials"]}
                if self.reference(session_id, state) != reference:
                    raise ToolInputError("journal_incompatible")
                if canonical_digest(saved) != opening_sha256:
                    raise ToolInputError("journal_session_conflict")
            report = self.review(state, {})
            if row is None:
                if report["applied_trials"] != len(trials):
                    raise ToolInputError("journal_transcript_not_replayed")
                if db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] >= MAX_SESSIONS:
                    raise ValueError("journal session limit")
                db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                           (session_id, encode_checkpoint(state), reference))
            return {"reference_sha256": reference, "report": report}

        object_args(args, ("session_id", "reference_sha256"),
                    ("append_trial", "budget_revision", "preferred_probe_id", "close", "export"))
        operation = args.keys() - {"session_id", "reference_sha256"}
        if operation == {"close"} and args["close"] is True:
            if row is not None:
                if row[1] != args["reference_sha256"]:
                    raise ToolInputError("journal_reference_stale")
                db.execute("DELETE FROM sessions WHERE id=?", (session_id,))
            return {"status": "closed"}

        if ("close" in operation or ("append_trial" in operation and len(operation) != 1)
                or ("export" in operation and (operation != {"export"} or args["export"] is not True))):
            raise ValueError("invalid journal operation")
        if row is None:
            raise ToolInputError("journal_session_missing")
        encoded, reference = row
        state = json.loads(encoded)
        if self.reference(session_id, state) != reference:
            raise ToolInputError("journal_incompatible")
        command = canonical_digest(args)
        retry = command in state["accepted_appends"]
        if args["reference_sha256"] != reference and not retry:
            raise ToolInputError("journal_reference_stale")
        if operation == {"export"}:
            transcript = {"scope": state["scope"], "trials": state["trials"]}
            return {"reference_sha256": reference, "transcript": transcript,
                    "transcript_sha256": canonical_digest(transcript), "auto_act_allowed": False}
        adding = "append_trial" in operation and not retry
        if adding:
            trial = args["append_trial"]
            if not isinstance(trial, dict) or trial in state["trials"]:
                raise ValueError("invalid or duplicate trial")
            state["trials"].append(trial)
        options = {name: args[name] for name in ("budget_revision", "preferred_probe_id") if name in operation}
        report = self.review(state, options)
        if adding:
            # A stale prefix must never hide an unreviewed submitted trial.
            if report["applied_trials"] != len(state["trials"]):
                raise ToolInputError("journal_receipt_not_replayed")
            state["accepted_appends"].append(command)
            reference = self.reference(session_id, state)
            db.execute("UPDATE sessions SET checkpoint=?, reference=? WHERE id=?",
                       (encode_checkpoint(state), reference, session_id))
        return {"reference_sha256": reference, "report": report}


def encode_checkpoint(value):
    encoded = dumps(value)
    if len(encoded.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
        raise ValueError("journal checkpoint too large")
    return encoded


def verifier_binding(package):
    paths = ("server.py", "probe_journal.py", "_vendor/decision_json.py",
             "_vendor/compute_advisor.py", "_vendor/observation_review.py",
             "_vendor/probe_planning.py", "_vendor/resources.py", "_vendor/mcp_runtime.py")
    return canonical_digest({name: sha256((package / name).read_bytes()).hexdigest() for name in paths})
