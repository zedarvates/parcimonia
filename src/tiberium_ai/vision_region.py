"""Review a typed region proposal from the existing local vision worker."""

from __future__ import annotations

from .local_chat import _identifier
from .local_vision_reply import read_vision_reply


SCHEMA = "parcimonia.vision-region/v1"


def review_vision_region(request: dict, completion: dict, *, question_id: str,
                         image_index: int = 0) -> dict:
    """Check an image-bound proposal without inference, image decoding or action."""
    _identifier(question_id)
    image, proposal, reason = read_vision_reply(request, completion, image_index, max_chars=4096)
    report = {"schema": "parcimonia.vision-region-review/v1", "question_id": question_id,
              "image_index": image_index, "image_sha256": image["sha256"],
              "request_sha256": image["request_sha256"],
              "width": image["width"], "height": image["height"],
              "box": None, "auto_act_allowed": False}
    if reason is not None:
        status = "unknown" if reason in ("completion_unavailable", "request_binding_missing") else "invalid"
        return {**report, "status": status, "reason": reason}
    if (set(proposal) != {"schema", "question_id", "image_index", "presence", "box"}
            or proposal["schema"] != SCHEMA or proposal["question_id"] != question_id
            or type(proposal["image_index"]) is not int or proposal["image_index"] != image_index
            or proposal["presence"] not in ("present", "absent", "uncertain")):
        return {**report, "status": "invalid", "reason": "invalid_proposal"}
    presence, box = proposal["presence"], proposal["box"]
    if presence != "present":
        if box is not None:
            return {**report, "status": "invalid", "reason": "box_without_presence"}
        return {**report, "status": presence, "reason": "model_reported_" + presence}
    if not isinstance(box, list) or len(box) != 4 or any(type(axis) is not int for axis in box):
        return {**report, "status": "invalid", "reason": "invalid_box"}
    left, top, right, bottom = box
    if not (0 <= left < right <= image["width"] and 0 <= top < bottom <= image["height"]):
        return {**report, "status": "invalid", "reason": "invalid_box"}
    return {**report, "status": "needs_review", "reason": "model_proposed_region", "box": box}
