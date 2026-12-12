"""The prompt executor sizes num_ctx so a long prompt still leaves room for the answer.

Spec: specs/039-self-correcting-build-executor/spec.md (FR-3917)
"""

from __future__ import annotations

import threading

from alos.swarm.queue import MAX_NUM_CTX, default_prompt_executor
from tests.test_generation_trace import FULL, FakeOllama, make_job


def _sent_num_ctx(client: FakeOllama) -> int:
    return int(client.bodies[-1]["options"]["num_ctx"])


def test_short_prompt_keeps_the_loaded_context() -> None:
    client = FakeOllama(FULL, context_length=4096)
    default_prompt_executor(
        make_job({"prompt": "hi", "max_tokens": 512}), client, threading.Event()
    )
    assert _sent_num_ctx(client) == 4096


def test_long_prompt_grows_context_to_fit_prompt_and_answer() -> None:
    client = FakeOllama(FULL, context_length=4096)
    prompt = "x" * 12_000  # a feeder code_review body at its 12,000-character cap
    default_prompt_executor(
        make_job({"prompt": prompt, "max_tokens": 512}), client, threading.Event()
    )
    sent = _sent_num_ctx(client)
    assert sent >= 12_000 // 3 + 512
    assert sent % 1024 == 0


def test_context_growth_is_capped() -> None:
    client = FakeOllama(FULL, context_length=4096)
    default_prompt_executor(
        make_job({"prompt": "x" * 200_000, "max_tokens": 512}), client, threading.Event()
    )
    assert _sent_num_ctx(client) == MAX_NUM_CTX


def test_a_larger_loaded_context_is_never_shrunk() -> None:
    client = FakeOllama(FULL, context_length=32_768)
    default_prompt_executor(
        make_job({"prompt": "x" * 200_000, "max_tokens": 512}), client, threading.Event()
    )
    assert _sent_num_ctx(client) == 32_768
