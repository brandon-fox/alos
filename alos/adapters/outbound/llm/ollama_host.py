"""The swarm's Ollama adapter: the one module that knows Ollama's HTTP API and server flags.

Implements InferencePort and ModelHostPort for spec 029 ("Inference through ports").
Standard library only, so the stage 1 dispatcher keeps running without the ALOS environment.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess  # nosec B404
import urllib.error
import urllib.request
import warnings
from typing import Any

from alos.domain.inference import JobResult

_M = dict[str, Any]
DEFAULT_BASE_URL = "http://127.0.0.1:11434"
_OOM_MARKERS = ("out of memory", "cudamalloc", "mem_buffer", "0xc0000409", "failed to allocate")


def resolve_base_url() -> str:
    """ALOS_OLLAMA_BASE_URL names the host; ALOS_SWARM_OLLAMA is a deprecated alias."""
    alias = os.environ.get("ALOS_SWARM_OLLAMA")
    if alias:
        msg = "ALOS_SWARM_OLLAMA is deprecated; set ALOS_OLLAMA_BASE_URL instead"
        warnings.warn(msg, FutureWarning, stacklevel=2)
    return os.environ.get("ALOS_OLLAMA_BASE_URL") or alias or DEFAULT_BASE_URL


def shared_server_enabled() -> bool:
    """ALOS_OLLAMA_SHARED_SERVER=1: use the base URL's server and start no server of its own."""
    flag = os.environ.get("ALOS_OLLAMA_SHARED_SERVER", "").strip().lower()
    return flag in {"1", "true", "yes", "on"}


def default_keep_alive() -> str:
    """How long a model stays loaded after a call: ALOS_OLLAMA_KEEP_ALIVE, else ten minutes."""
    return os.environ.get("ALOS_OLLAMA_KEEP_ALIVE", "").strip() or "10m"


def is_oom_failure(detail: str) -> bool:
    """True when an Ollama error text reports that the model did not fit in memory."""
    low = detail.lower()
    return any(m in low for m in _OOM_MARKERS)


def classify_warm_failure(code: int, detail: str) -> str:
    """Recoverable warm-load failure detail (missing tag or OOM); raise for anything else."""
    if code == 404 or "not found" in detail.lower():
        return f"MISSING_MODEL:{detail}"
    if is_oom_failure(detail):
        return detail
    raise RuntimeError(f"Ollama warm-load HTTP {code}: {detail}")


def serve_available() -> bool:
    """True when the ``ollama`` executable is on PATH."""
    return shutil.which("ollama") is not None


def serve(
    port: int, slots: int, *, kv_cache_type: str | None = None, new_session: bool = False
) -> subprocess.Popen[bytes]:
    """Start ``ollama serve`` on 127.0.0.1:``port`` with ``slots`` parallel requests."""
    env = dict(
        os.environ,
        OLLAMA_HOST=f"127.0.0.1:{port}",
        OLLAMA_NUM_PARALLEL=str(slots),
        OLLAMA_MAX_LOADED_MODELS="1",
    )
    if kv_cache_type is not None:
        env.update(OLLAMA_FLASH_ATTENTION="1", OLLAMA_KV_CACHE_TYPE=kv_cache_type)
    # Fixed argument list, no shell; ollama is resolved from PATH like any CLI.
    return subprocess.Popen(  # nosec B603 B607
        ["ollama", "serve"],  # noqa: S607
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        start_new_session=new_session,
    )


class OllamaHost:
    """Client for one Ollama server: generation, embedding and model lifecycle."""

    def __init__(self, host: str | None = None) -> None:
        self.host = host or resolve_base_url()

    @classmethod
    def on_port(cls, port: int) -> OllamaHost:
        """Client for a server this process started on a loopback port."""
        return cls(f"http://127.0.0.1:{port}")

    def call(self, path: str, body: _M | None = None, timeout: float = 10.0) -> _M:
        """POST ``body`` (or GET when it is None) and return the decoded JSON object."""
        if not self.host.startswith(("http://", "https://")):
            raise ValueError(f"Ollama host must be an http(s) URL, got {self.host!r}")
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(self.host + path, data=data, headers=headers)  # noqa: S310
        # The scheme is checked above, so file:/ and custom schemes cannot reach urlopen.
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            decoded: _M = json.loads(resp.read().decode("utf-8"))
        return decoded

    def version(self, timeout: float = 10.0) -> str:
        """Server version; raises OSError or ValueError when the server does not answer."""
        return str(self.call("/api/version", timeout=timeout).get("version", ""))

    def loaded(self, timeout: float = 10.0) -> list[_M]:
        """Models in memory: ``name``, ``size_vram`` and ``context_length`` per entry."""
        return list(self.call("/api/ps", timeout=timeout).get("models", []))

    def installed(self, timeout: float = 10.0) -> list[_M]:
        """Pulled models: ``name`` and ``size`` per entry."""
        return list(self.call("/api/tags", timeout=timeout).get("models", []))

    def capabilities(self, model: str, timeout: float = 10.0) -> list[str]:
        """Capability names the model reports, such as ``thinking``."""
        shown = self.call("/api/show", {"model": model}, timeout=timeout)
        return [str(c) for c in shown.get("capabilities", [])]

    def generate(
        self,
        model: str,
        prompt: str,
        *,
        options: _M,
        timeout: float,
        keep_alive: str | None = None,
        schema: _M | None = None,
        think: bool | None = None,
    ) -> JobResult:
        """One non-streamed completion."""
        body: _M = {"model": model, "prompt": prompt, "stream": False}
        body.update(keep_alive=keep_alive or default_keep_alive(), options=options)
        if schema is not None:
            body["format"] = schema
        if think is not None:
            body["think"] = think
        r = self.call("/api/generate", body, timeout=timeout)

        def ms(key: str) -> float:
            return float(r.get(key) or 0) / 1_000_000.0

        return JobResult(
            text=str(r.get("response", "")),
            model=model,
            done_reason=r.get("done_reason"),
            tokens_in=r.get("prompt_eval_count"),
            tokens_out=r.get("eval_count"),
            thinking=str(r.get("thinking") or ""),
            load_ms=ms("load_duration"),
            prompt_ms=ms("prompt_eval_duration"),
            answer_ms=ms("eval_duration"),
            total_ms=ms("total_duration"),
        )

    def embed(
        self, model: str, text: str, *, timeout: float, keep_alive: str | None = None
    ) -> JobResult:
        """Embed one text; the result carries the vector size, not the vector."""
        body = {"model": model, "input": text, "keep_alive": keep_alive or default_keep_alive()}
        r = self.call("/api/embed", body, timeout=timeout)
        vectors = r.get("embeddings") or []
        dim = len(vectors[0]) if vectors and isinstance(vectors[0], list) else 0
        return JobResult("", model, "stop", tokens_in=r.get("prompt_eval_count"), embedding_dim=dim)

    def warm(
        self, model: str, *, embedding: bool, keep_alive: str, num_ctx: int, timeout: float = 60.0
    ) -> str | None:
        """Load ``model``; return recoverable failure detail, or None once it is warm."""
        try:
            if embedding:
                self.embed(model, "ok", timeout=timeout, keep_alive=keep_alive)
            else:
                opts = {"num_ctx": num_ctx, "num_predict": 1}
                self.generate(model, "ok", options=opts, timeout=timeout, keep_alive=keep_alive)
        except urllib.error.HTTPError as exc:
            return classify_warm_failure(exc.code, exc.read().decode("utf-8", errors="replace"))
        return None

    def keep_warm(self, model: str, *, embedding: bool, timeout: float = 5.0) -> None:
        """Extend the model's lease by ``default_keep_alive()`` without generating."""
        key = "input" if embedding else "prompt"
        path = "/api/embed" if embedding else "/api/generate"
        body = {"model": model, "keep_alive": default_keep_alive(), key: ""}
        self.call(path, body, timeout=timeout)

    def unload(self, model: str, *, embedding: bool = False, timeout: float = 10.0) -> None:
        """Ask the server to drop ``model`` from memory now."""
        path = "/api/embed" if embedding else "/api/generate"
        self.call(path, {"model": model, "keep_alive": 0}, timeout=timeout)
