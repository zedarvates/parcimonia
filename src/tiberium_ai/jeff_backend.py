"""Optional pinned Jeff Qwen SDK bridge, using already downloaded weights."""
from __future__ import annotations

from importlib.metadata import distribution, version
from itertools import islice
import json
import re

from .laya_backend import LayaBackend


MAX_QUESTION_BATCH_SIZE = 8


class JeffBackend(LayaBackend):
    """Reuse typed-response validation, not Laya inference or language routing.

    English-trained Jeff is tested on French here as an unvalidated candidate.
    Neither script nor provider confidence establishes language competence.
    """

    backend_id = "jeff.sdk.qwen-0.8b@1"
    repo_id = "mstrasser/Jeff-Qwen3.5-0.8B"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.model = self.repo_id + "@" + self.revision
        self.runtime_revision: str | None = None
        self._question_batch_size = 1

    @property
    def backend_version(self) -> str:
        version = super().backend_version
        if self._question_batch_size == 1:
            return version
        return f"{version}|question_batch_size={self._question_batch_size}"

    @classmethod
    def load(cls, *, revision: str, runtime_revision: str, allow_load: bool = False,
             device: str = "cpu", max_calls: int = 100,
             question_batch_size: int = 1) -> "JeffBackend":
        for pin in (revision, runtime_revision):
            if not re.fullmatch(r"[0-9a-f]{40}", pin):
                raise ValueError("immutable checkpoint and runtime SHAs required")
        if not allow_load:
            raise ValueError("explicit load opt-in required")
        if device != "cpu":
            raise ValueError("this pilot supports CPU only")
        if type(max_calls) is not int or max_calls < 1:
            raise ValueError("max_calls must be positive")
        if type(question_batch_size) is not int or not 1 <= question_batch_size <= MAX_QUESTION_BATCH_SIZE:
            raise ValueError(f"question_batch_size must be in [1, {MAX_QUESTION_BATCH_SIZE}]")
        provenance = json.loads(distribution("jeff").read_text("direct_url.json") or "{}")
        if provenance.get("vcs_info", {}).get("commit_id") != runtime_revision:
            raise ValueError("installed Jeff SDK does not match pinned revision")
        from huggingface_hub import snapshot_download
        checkpoint = snapshot_download(cls.repo_id, revision=revision, local_files_only=True,
                                       allow_patterns=["config.json", "decision_config.json", "model.safetensors",
                                                       "readout.safetensors", "tokenizer.json", "tokenizer_config.json",
                                                       "processor_config.json", "chat_template.jinja"])
        from pathlib import Path
        if Path(checkpoint).name != revision:
            raise ValueError("checkpoint does not match pinned revision")
        import torch
        from jeff.models import load_decision_model
        from jeff.model import answer
        model = load_decision_model(checkpoint=checkpoint, device=device)
        model.eval()

        def predict(state, questions, *, max_len):
            answers = {}
            tokens = 0
            forward_passes = 0
            remaining = iter(questions.items())
            with torch.inference_mode():
                while group := list(islice(remaining, question_batch_size)):
                    rows = [{"state": state, "question": question} for _, question in group]
                    batch = model.prepare(rows, max_length=max_len)
                    probabilities = (model(batch) / model.temperature).softmax(-1).cpu().tolist()
                    for (name, question), values, count in zip(group, probabilities, batch.counts, strict=True):
                        answers[name] = answer(question, values[:count])
                    tokens += batch.input_tokens
                    forward_passes += 1
            return {"answers": answers, "usage": {"input_tokens": tokens, "output_tokens": 0,
                                                    "question_batch_size": question_batch_size,
                                                    "forward_passes": forward_passes}}

        backend = cls(revision=revision, predict=predict, runtime_version=version("jeff"), max_calls=max_calls)
        backend.device = model.device_name
        backend.runtime_revision = runtime_revision
        backend._question_batch_size = question_batch_size
        return backend
