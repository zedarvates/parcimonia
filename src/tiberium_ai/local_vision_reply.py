"""Shared receipt and JSON checks for local vision proposals."""

from hashlib import sha256
import json

from .decision_json import canonical_json
from .local_chat import _identifier, _validate_messages
from .local_probe import _reject_constant, _unique_object


def vision_request_sha256(request: dict) -> str:
    """Fingerprint the original worker envelope before optional context insertion."""
    return sha256(canonical_json(request).encode("utf-8")).hexdigest()


def _matching_images(expected, observed):
    if not isinstance(observed, list) or len(expected) != len(observed):
        return False
    shift = None
    for original, actual in zip(expected, observed, strict=True):
        if not isinstance(actual, dict) or actual.keys() != original.keys():
            return False
        index = actual["message_index"]
        if type(index) is not int or not 0 <= index < 32:
            return False
        difference = index - original["message_index"]
        if difference not in (0, 2) or shift is not None and difference != shift:
            return False
        shift = difference
        if any(type(actual[key]) is not type(value) or actual[key] != value
               for key, value in original.items() if key != "message_index"):
            return False
    return True


def read_vision_reply(request, completion, image_index, *, max_chars):
    if (not isinstance(request, dict) or type(request.get("schema_version")) is not int
            or request["schema_version"] != 2):
        raise ValueError("Expected a version 2 local vision request.")
    model = _identifier(request.get("model"))
    images = _validate_messages(request.get("messages"), 2)
    if type(image_index) is not int or not 0 <= image_index < len(images):
        raise ValueError("Image index must identify an image in the request.")
    request_sha256 = vision_request_sha256(request)
    image = {**images[image_index], "request_sha256": request_sha256}
    if (not isinstance(completion, dict) or completion.get("kind") != "local_completion"
            or type(completion.get("schema_version")) is not int or completion["schema_version"] != 4
            or type(completion.get("request_schema_version")) is not int or completion["request_schema_version"] != 2
            or completion.get("requested_model") != model
            or completion.get("task_id") != _identifier(request.get("task_id"))
            or not _matching_images(images, completion.get("images"))):
        return image, None, "completion_receipt_mismatch"
    if "request_sha256" not in completion:
        return image, None, "request_binding_missing"
    if completion["request_sha256"] != request_sha256:
        return image, None, "request_binding_mismatch"
    if completion.get("status") != "completed":
        return image, None, "completion_unavailable"
    content = completion.get("content")
    if not isinstance(content, str) or len(content) > max_chars:
        return image, None, "invalid_proposal"
    try:
        proposal = json.loads(content, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return image, None, "invalid_proposal"
    if not isinstance(proposal, dict):
        return image, None, "invalid_proposal"
    return image, proposal, None
