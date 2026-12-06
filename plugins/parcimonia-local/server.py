"""Advisory plugin entry point; never executes a proposed route."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _vendor.compute_advisor import advise, TASKS
from _vendor.hardware import observe
from _vendor.mcp_runtime import Server, ToolInputError, main, object_args
from _vendor.context_selection import ContextSelector, DocumentHashMismatch
from _vendor.scoring_decisions import decide as screenshot_decide
from _vendor.observation_review import review_observations
from _vendor.probe_planning import (
    advise_two_observation_probes, continue_binary_probe_chain, follow_two_probe_advice,
    plan_observation_probes, probe_planning_report, probe_replay_report, review_binary_probe_result,
)
from _vendor.reconnection_review import review_reconnection
from _vendor.resources import DIMENSIONS
from _vendor.sequential_plans import SCHEMA as SEQUENTIAL_SCHEMA, review_sequential_plans

SELECTOR = ContextSelector()


def plan(args):
    object_args(args, ("request", "snapshot", "candidates"))
    return advise(args["request"], args["snapshot"], args["candidates"])


def hardware(args):
    object_args(args)
    return observe()


def context(args):
    object_args(args, ("query", "documents"), ("top_k", "max_selected_bytes"))
    try:
        return SELECTOR.select(args["query"], args["documents"], top_k=args.get("top_k", 5),
                              max_selected_bytes=args.get("max_selected_bytes", 524288))
    except DocumentHashMismatch as exc:
        raise ToolInputError("document_hash_mismatch") from exc


def observations(args):
    object_args(args, ("request",))
    return review_observations(args["request"])


PROBE_ARGS = ("observation_request", "planning_model")
PROBE_CAPS = ("max_estimated_latency_ms", "max_estimated_cost")
PROBE_TOTAL_CAPS = ("max_total_estimated_cost", "max_total_estimated_latency_ms")
PROBE_RESULT_ARGS = PROBE_ARGS + ("receipt", "expected_plan_sha256", "planned_at")


def probe_plan(args):
    object_args(args, PROBE_ARGS, (*PROBE_CAPS, "report_detail"))
    inputs = dict(args)
    detail = inputs.pop("report_detail", "full")
    return probe_planning_report(plan_observation_probes(**inputs), detail)


def probe_result(args):
    object_args(args, PROBE_RESULT_ARGS, (*PROBE_CAPS, "report_detail"))
    inputs = dict(args)
    detail = inputs.pop("report_detail", "full")
    return probe_replay_report(review_binary_probe_result(**inputs), detail)


def probe_continue(args):
    object_args(args, (*PROBE_ARGS, "trials"),
                (*PROBE_CAPS, *PROBE_TOTAL_CAPS, "objective", "preferred_probe_id", "budget_revision", "report_detail"))
    inputs = dict(args)
    detail = inputs.pop("report_detail", "full")
    return probe_replay_report(continue_binary_probe_chain(**inputs), detail)


def probe_advise_two(args):
    object_args(args, PROBE_ARGS + PROBE_TOTAL_CAPS, ("objective", "report_detail"))
    inputs = dict(args)
    detail = inputs.pop("report_detail", "full")
    return probe_planning_report(advise_two_observation_probes(**inputs), detail)


def probe_follow_two(args):
    object_args(args, (*PROBE_ARGS, "selection", "trials"), ("report_detail",))
    inputs = dict(args)
    detail = inputs.pop("report_detail", "full")
    return probe_replay_report(follow_two_probe_advice(**inputs), detail)


def reconnect(args):
    object_args(args, ("request",))
    return {**review_reconnection(args["request"]),
            "evidence_trust": "host_reported_not_independently_attested"}


def sequential_plans(args):
    object_args(args, ("request",))
    return {**review_sequential_plans(args["request"]),
            "evidence_trust": "host_reported_not_independently_attested"}


def screenshot_progress(args):
    object_args(args, ("contract", "current"), ("previous", "iteration", "max_iterations", "independent_review", "previous_independent_review", "require_independent_review"))
    decision = screenshot_decide(contract=args["contract"], current=args["current"],
        previous=args.get("previous"), iteration=args.get("iteration", 1),
        max_iterations=args.get("max_iterations", 4), independent_review=args.get("independent_review"),
        previous_independent_review=args.get("previous_independent_review"),
        require_independent_review=args.get("require_independent_review", True))
    return {"schema": "parcimonia.screenshot-progress/v1", "decision": decision,
            "auto_act_allowed": False,
            "limitation": "Caller-supplied reports and reviewer identity are not authenticated; no image, model, or action is run."}


NUMBER = {"type": "number", "minimum": 0}
BYTES = {"type": "integer", "minimum": 0}
NULL_NUMBER = {"type": ["number", "null"], "minimum": 0}
NULL_BYTES = {"type": ["integer", "null"], "minimum": 0}
SHA = {"type": "string", "pattern": "^[a-f0-9]{64}$"}
TEXT = {"type": "string", "minLength": 1, "maxLength": 128}


def obj(properties, optional=()):
    return {"type": "object", "properties": properties, "additionalProperties": False,
            "required": [name for name in properties if name not in optional]}


MEASUREMENT = obj({
    "workload_sha256": SHA, "hardware_key": SHA, "recorded_at": NUMBER,
    "samples": BYTES, "passed": BYTES, "verifier_revision": TEXT,
    "p50_ms": NUMBER, "p95_ms": NUMBER, "cold_start_ms": NUMBER,
    "warm_start_ms": NUMBER, "cloud_cost_usd": NULL_NUMBER})
CANDIDATE = obj({
    "id": TEXT, "task": {"enum": list(TASKS)}, "device": {"enum": ["cpu", "gpu", "npu", "cloud"]},
    "availability": {"enum": ["ready", "unknown", "unavailable"]},
    "warm": {"type": "boolean"}, "heavy": {"type": "boolean"},
    "ram_bytes": BYTES, "commit_bytes": BYTES, "disk_bytes": BYTES, "vram_bytes": BYTES,
    "measurement": {"anyOf": [MEASUREMENT, {"type": "null"}]}})
ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False,
               "idempotentHint": True, "openWorldHint": False}
REQUIREMENT = obj({
    "id": TEXT, "source_id": TEXT, "source_revision": TEXT, "input_sha256": SHA,
    "verifier_id": TEXT, "verifier_version": TEXT, "max_age_seconds": NUMBER})
OBSERVATION = obj({
    "id": TEXT, "requirement_id": TEXT, "task_id": TEXT, "task_revision": TEXT,
    "source_id": TEXT, "source_revision": TEXT, "input_sha256": SHA,
    "verifier_id": TEXT, "verifier_version": TEXT, "observed_at": NUMBER,
    "outcome": {"enum": ["pass", "fail", "unknown"]}})
OBSERVATION_REQUEST = obj({
    "task_id": TEXT, "task_revision": TEXT,
    "requirements": {"type": "array", "minItems": 1, "maxItems": 64, "items": REQUIREMENT},
    "observations": {"type": "array", "maxItems": 128, "items": OBSERVATION},
    "probes": {"type": "array", "maxItems": 32, "items": obj({
        "id": TEXT, "requirement_ids": {"type": "array", "minItems": 1,
            "maxItems": 64, "uniqueItems": True, "items": TEXT},
        "estimated_latency_ms": NULL_NUMBER})}})
HYPOTHESIS_IDS = {"type": "array", "minItems": 1, "maxItems": 64, "uniqueItems": True, "items": TEXT}
OUTCOME_GROUP = obj({"id": TEXT, "hypothesis_ids": HYPOTHESIS_IDS})
PLANNING_MODEL = obj({
    "schema": {"const": "parcimonia.probe-planning-model/v1"},
    "task_id": TEXT, "task_revision": TEXT, "revision": TEXT,
    "observation_request_sha256": SHA, "cost_unit": TEXT,
    "hypothesis_ids": {**HYPOTHESIS_IDS, "minItems": 2},
    "probes": {"type": "array", "maxItems": 32, "items": obj({
        "id": TEXT, "estimated_cost": NULL_NUMBER, "unmodelled_outcome_possible": {"type": "boolean"},
        "outcomes": {"type": "array", "minItems": 1, "maxItems": 64, "items": OUTCOME_GROUP},
    })},
})
PROBE_INPUT = {"observation_request": OBSERVATION_REQUEST, "planning_model": PLANNING_MODEL,
               "max_estimated_latency_ms": NULL_NUMBER, "max_estimated_cost": NULL_NUMBER}
PROBE_RECEIPT = obj({"schema": {"const": "parcimonia.binary-probe-receipt/v1"}, "plan_sha256": SHA,
                     "probe_id": TEXT, "observation": OBSERVATION})
PROBE_TRIAL = {"receipt": PROBE_RECEIPT, "expected_plan_sha256": SHA, "planned_at": NUMBER}
PROBE_TOTAL_LIMITS = {key: {**NUMBER, "maximum": 10**18} for key in PROBE_TOTAL_CAPS}
PROBE_BUDGET_REVISION = obj({**PROBE_TOTAL_LIMITS, "expected_reviewed_receipts_sha256": SHA}, PROBE_TOTAL_CAPS)
PROBE_CONTEXT = {key: PROBE_INPUT[key] for key in PROBE_ARGS}
PROBE_OBJECTIVE = {"enum": ["diagnose", "verify_requirements"]}
PROBE_REPORT_DETAIL = {"enum": ["full", "compact", "next_step"]}
PROBE_SELECTION = obj({
    **PROBE_TOTAL_LIMITS, "expected_advice_sha256": SHA, "advised_at": NUMBER,
    "first_probe_id": TEXT, "after_pass_probe_id": {**TEXT, "type": ["string", "null"]},
    "objective": PROBE_OBJECTIVE,
}, ("objective",))
NULL_LABEL = {"type": ["string", "null"], "minLength": 1, "maxLength": 128}
NULL_BOOL = {"type": ["boolean", "null"]}
RECONNECT_ORIGIN = {"run_id": TEXT, "revision_sha256": SHA, "source_sha256": SHA}
RECONNECT_ACTION = {"anyOf": [obj({"id": TEXT, "effect": NULL_BOOL}), {"type": "null"}]}
RECONNECT_SERVER = obj({
    **RECONNECT_ORIGIN, "action_id": NULL_LABEL, "complete": {"type": "boolean"},
    "application_ids": {"type": "array", "maxItems": 256, "items": TEXT},
})


RECONNECT_REQUEST = {
    **obj({
        "run_id": TEXT, "action_id": NULL_LABEL,
        "action_phase": {"enum": ["after_rejoin", "before_interruption"]},
        "client": {
            **obj({
                **RECONNECT_ORIGIN, "interrupted": NULL_BOOL, "rejoined": NULL_BOOL,
                "first_action": RECONNECT_ACTION, "reconciled_action": RECONNECT_ACTION,
            }, ("first_action", "reconciled_action")),
            "oneOf": [{"required": ["first_action"]}, {"required": ["reconciled_action"]}],
        },
        "server": RECONNECT_SERVER,
    }, ("action_phase",)),
    "oneOf": [
        {"properties": {
            "action_phase": {"enum": ["after_rejoin"]},
            "client": {"required": ["first_action"]},
        }},
        {"required": ["action_phase"], "properties": {
            "action_phase": {"enum": ["before_interruption"]},
            "client": {"required": ["reconciled_action"]},
        }},
    ],
}
PLAN_QUANTITY = {"type": ["integer", "null"], "minimum": 0, "maximum": 10**12}
PLAN_DURATION = {"anyOf": [
    obj({"amount": {"type": "integer", "minimum": 0, "maximum": 10**12},
         "unit": {"enum": ["ms", "s", "min"]}}),
    {"type": "null"},
]}
PLAN_RESOURCES = {key: PLAN_QUANTITY for key in DIMENSIONS if key != "latency_ms"}
PLAN_CONDITIONS = {"type": "object", "maxProperties": 128, "propertyNames": TEXT,
                   "additionalProperties": {"type": "boolean"}}
PLAN_STEP = obj({
    "id": TEXT, "after": {"type": "array", "maxItems": 64, "uniqueItems": True, "items": TEXT},
    "requires": PLAN_CONDITIONS, "effects": PLAN_CONDITIONS,
    "duration": PLAN_DURATION, "resources": obj(PLAN_RESOURCES),
})
PLAN_AXIS = {"type": "array", "maxItems": len(DIMENSIONS), "uniqueItems": True,
             "items": {"enum": list(DIMENSIONS)}}
SEQUENTIAL_REQUEST = obj({
    "schema": {"enum": [SEQUENTIAL_SCHEMA]}, "task_id": TEXT,
    "initial": {**PLAN_CONDITIONS, "additionalProperties": NULL_BOOL},
    "goal": {**PLAN_CONDITIONS, "minProperties": 1},
    "limits": obj({**PLAN_RESOURCES, "duration": PLAN_DURATION}),
    "compare_on": {**PLAN_AXIS, "minItems": 1}, "preferences": PLAN_AXIS,
    "alternatives": {"type": "array", "minItems": 1, "maxItems": 32, "items": obj({
        "id": TEXT, "steps": {"type": "array", "minItems": 1, "maxItems": 64, "items": PLAN_STEP},
    })},
})
TOOLS = [
    {"name": "parcimonia_local_plan", "title": "Proposer une route de calcul",
     "description": "Comparer au plus 32 routes avec ressources fraîches et mesures liées au matériel et à la charge. Inclut démarrage, qualité et réserves. Rapports fournis non attestés ; proposition seulement, aucune exécution.",
     "inputSchema": obj({
         "request": obj({"task": {"enum": list(TASKS)}, "workload_sha256": SHA,
                         "objective": {"enum": ["latency", "cloud_spend"]},
                         "max_latency_ms": NULL_NUMBER}, ("objective", "max_latency_ms")),
         "snapshot": obj({"observed_at": NUMBER, "hardware_key": SHA,
                          "ram_available_bytes": NULL_BYTES, "commit_available_bytes": NULL_BYTES,
                          "disk_free_bytes": NULL_BYTES,
                          "gpu_free_bytes": {"type": "array", "maxItems": 32, "items": BYTES},
                          "heavy_busy": {"type": ["boolean", "null"]}}),
         "candidates": {"type": "array", "maxItems": 32, "items": CANDIDATE}}),
     "annotations": ANNOTATIONS},
    {"name": "parcimonia_local_hardware", "title": "Observer le matériel local",
     "description": "Lire les ressources disponibles sur l'hôte du plugin. Les capacités inconnues restent nulles. Aucun service lancé, aucune inférence ni autorisation de tâche lourde.",
     "inputSchema": obj({}), "annotations": ANNOTATIONS},
    {"name": "parcimonia_local_context", "title": "Proposer des fichiers utiles",
     "description": "Classer des documents fournis selon termes rares, chemins et symboles. Hashes vérifiés, budget et omissions explicites ; score lexical sans probabilité. Aucun accès au disque, modèle ou exécution. Pour éviter d'envoyer tous les textes, utiliser Botte local_sources sur l'hôte.",
     "inputSchema": obj({"query": {"type": "string", "minLength": 1, "maxLength": 16000},
                         "documents": {"type": "array", "maxItems": 128, "items": obj({
                             "id": {"type": "string", "minLength": 1, "maxLength": 768},
                             "path": {"type": "string", "minLength": 1, "maxLength": 512},
                             "text": {"type": "string", "maxLength": 262144}, "content_sha256": SHA})},
                         "top_k": {"type": "integer", "minimum": 1, "maximum": 16},
                         "max_selected_bytes": {"type": "integer", "minimum": 1, "maximum": 16777216}},
                        ("top_k", "max_selected_bytes")), "annotations": ANNOTATIONS},
    {"name": "parcimonia_local_screenshot_progress", "title": "Suivre une évaluation de capture",
     "description": "Comparer les critères et éléments de rapports fournis, appliquer une revue indépendante liée au rapport et proposer une décision. Aucune image, identité, note ou comparabilité de scène n'est attestée ; aucune exécution.",
     "inputSchema": obj({"contract": {"type": "object"}, "current": {"type": "object"},
                         "previous": {"type": ["object", "null"]},
                         "independent_review": {"type": ["object", "null"]},
                         "previous_independent_review": {"type": ["object", "null"]},
                         "require_independent_review": {"type": "boolean"},
                         "iteration": {"type": "integer", "minimum": 1, "maximum": 100},
                         "max_iterations": {"type": "integer", "minimum": 1, "maximum": 100}},
                        ("previous", "independent_review", "previous_independent_review", "require_independent_review", "iteration", "max_iterations")),
     "annotations": ANNOTATIONS},
    {"name": "parcimonia_local_observations", "title": "Contrôler les observations d'une tâche",
     "description": "Comparer des observations fournies aux exigences exactes d'une tâche : dates, versions, empreintes et identité du vérificateur. Signaler manques, péremptions, contradictions et échecs récents ; proposer une observation suivante par couverture et latence déclarée. Rapports hôte non attestés, aucune action autorisée ou exécutée.",
     "inputSchema": obj({"request": OBSERVATION_REQUEST}),
     "annotations": {**ANNOTATIONS, "idempotentHint": False}},
    {"name": "parcimonia_local_probe_plan", "title": "Choisir une vérification discriminante",
     "description": "Comparer les sondes d'après les hypothèses, les coûts et les délais déclarés. Propose un choix ou expose les compromis. N'exécute aucune sonde.",
     "inputSchema": obj({**PROBE_INPUT, "report_detail": PROBE_REPORT_DETAIL}, (*PROBE_CAPS, "report_detail")),
     "annotations": {**ANNOTATIONS, "idempotentHint": False}},
    {"name": "parcimonia_local_probe_result", "title": "Relire une preuve et réexaminer les hypothèses",
     "description": "Rejouer le plan épinglé et lire un reçu binaire récent. Une preuve indisponible conserve les hypothèses. Le résultat reste consultatif.",
     "inputSchema": obj({**PROBE_INPUT, **PROBE_TRIAL, "report_detail": PROBE_REPORT_DETAIL},
                        (*PROBE_CAPS, "report_detail")),
     "annotations": {**ANNOTATIONS, "idempotentHint": False}},
    {"name": "parcimonia_local_probe_continue", "title": "Choisir la prochaine sonde après rejeu",
     "description": "Rejouer les reçus liés aux plans depuis la requête d'origine. En cas de compromis, preferred_probe_id permet de choisir sur le front proposé. Avec verify_requirements, démarrer avec une liste vide. Ne lance aucune sonde.",
     "inputSchema": obj({**PROBE_INPUT, **PROBE_TOTAL_LIMITS, "objective": PROBE_OBJECTIVE, "preferred_probe_id": TEXT,
                         "budget_revision": PROBE_BUDGET_REVISION, "report_detail": PROBE_REPORT_DETAIL,
                         "trials": {"type": "array", "maxItems": 32,
                                    "items": obj({**PROBE_TRIAL, "preferred_probe_id": TEXT,
                                                  "budget_revision": PROBE_BUDGET_REVISION},
                                                 ("preferred_probe_id", "budget_revision"))}},
                        (*PROBE_CAPS, *PROBE_TOTAL_CAPS, "objective", "preferred_probe_id", "budget_revision", "report_detail")),
     "annotations": {**ANNOTATIONS, "idempotentHint": False}},
    {"name": "parcimonia_local_probe_advise_two", "title": "Comparer une ou deux sondes sous budget",
     "description": "Classer les choix de sondes binaires sous deux plafonds cumulés. L'objectif verify_requirements privilégie la couverture si les sondes réussissent. La deuxième sonde dépend du premier succès. Ne lance aucune sonde.",
     "inputSchema": obj({**PROBE_CONTEXT, **PROBE_TOTAL_LIMITS, "objective": PROBE_OBJECTIVE,
                         "report_detail": PROBE_REPORT_DETAIL}, ("objective", "report_detail")),
     "annotations": {**ANNOTATIONS, "idempotentHint": False}},
    {"name": "parcimonia_local_probe_follow_two", "title": "Épingler une sélection et relire ses reçus",
     "description": "Rejouer au plus deux reçus distincts liés à une sélection explicite. Une liste vide prépare le premier plan. Les retransmissions identiques comptent une seule fois. Ne lance aucune sonde.",
     "inputSchema": obj({**PROBE_CONTEXT, "selection": PROBE_SELECTION, "report_detail": PROBE_REPORT_DETAIL, "trials": {
         "type": "array", "maxItems": 32, "items": obj(PROBE_TRIAL),
     }}, ("report_detail",)), "annotations": {**ANNOTATIONS, "idempotentHint": False}},
    {"name": "parcimonia_local_reconnect", "title": "Vérifier une action liée à une reconnexion",
     "description": "Rapprocher l'effet client et les applications serveur pour le même essai et la même action. "
                    "Distinguer première action après retour et action réconciliée. Rapports fournis non attestés.",
     "inputSchema": obj({"request": RECONNECT_REQUEST}), "annotations": ANNOTATIONS},
    {"name": "parcimonia_local_sequential_plans", "title": "Comparer des plans séquentiels",
     "description": "Vérifier l'ordre des étapes, l'objectif et les limites dures avant de comparer "
                    "temps, tokens, pic VRAM ou énergie selon les axes et préférences fournis.",
     "inputSchema": obj({"request": SEQUENTIAL_REQUEST}), "annotations": ANNOTATIONS},
]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-journal", type=Path, help="SQLite file in a private local profile directory")
    args = parser.parse_args()
    dispatch = {
        "parcimonia_local_plan": plan, "parcimonia_local_hardware": hardware,
        "parcimonia_local_context": context,
        "parcimonia_local_observations": observations,
        "parcimonia_local_probe_plan": probe_plan,
        "parcimonia_local_probe_result": probe_result,
        "parcimonia_local_probe_continue": probe_continue,
        "parcimonia_local_probe_advise_two": probe_advise_two,
        "parcimonia_local_probe_follow_two": probe_follow_two,
        "parcimonia_local_screenshot_progress": screenshot_progress,
        "parcimonia_local_reconnect": reconnect,
        "parcimonia_local_sequential_plans": sequential_plans}
    version = "0.4.20"
    if args.probe_journal is None:
        server = Server("parcimonia-local", TOOLS, dispatch, version=version)
    else:
        from probe_journal import ProbeJournalServer, TOOL, verifier_binding

        package = Path(__file__).resolve().parent
        journal = args.probe_journal.resolve()
        if args.probe_journal.is_symlink() or journal.is_relative_to(package) or not journal.parent.is_dir():
            parser.error("Choose a journal outside the package, in an existing private local directory.")
        tool = {
            "name": TOOL,
            "title": "Reprendre une boucle de sondes depuis le journal local",
            "description": "Rejouer les reçus de la boucle dans le journal activé par l’hôte. Aucune sonde exécutée.",
            "inputSchema": obj({"session_id": TEXT, "scope": {"type": "object"}, "reference_sha256": SHA,
                                "append_trial": {"type": "object"}, "budget_revision": PROBE_BUDGET_REVISION,
                                "trials": {"type": "array", "maxItems": 32, "items": {"type": "object"}},
                                "preferred_probe_id": TEXT, "close": {"type": "boolean"},
                                "export": {"type": "boolean"}, "expected_transcript_sha256": SHA},
                               ("scope", "reference_sha256", "append_trial", "budget_revision",
                                "trials", "preferred_probe_id", "close", "export", "expected_transcript_sha256")),
            "annotations": {**ANNOTATIONS, "readOnlyHint": False, "destructiveHint": True, "idempotentHint": False},
        }
        server = ProbeJournalServer(journal, [*TOOLS, tool], dispatch, probe_continue,
                                    verifier_binding(package), version=version)
    raise SystemExit(main(server))
