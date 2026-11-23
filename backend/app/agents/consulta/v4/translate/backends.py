"""Translator backends (design §4.7, §4.9): who turns the prompt into a `TurnPlan`.

  - `ClaudeCliTranslator`  local: `claude -p --json-schema <turnplan.schema.json>`; no tools, no MCP, no session; the
                           model comes from config (`SPP_CONSULTA_V3_MODEL`, default sonnet: ADR-0038 D-V3-1), a budget
                           cap per call, a timeout per attempt and a TOTAL cap (25 s). The CLI cannot fix the
                           temperature, so determinism is the system's job (caches, ids), not this class's.
  - `AzureOpenAITranslator` interface and config only (structured outputs, temperature 0, fixed seed); it is not callable
                           from this machine (D-V3-2) and refuses to run unless a transport is injected.
  - `ReplayTranslator`     tests and CI: replays recorded plans by question key (`replay_key`), never calls a model.

Every backend shares `Translator.translate`: one call, parse against the schema (QV-01), and at most ONE repair call
carrying the findings (§4.7). Semantic findings (QV-02…) come from the caller's `check`; this class only enforces the
single-repair budget and that the repair does not return the same canonical plan. A second failure raises
`TranslationFailed` carrying the last findings: the fallback policy (§8.6) decides what the user sees, never a guess.

TRACE: design 18 §4.7, §4.9; ADR-0038 (D-V3-1, D-V3-2)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.agents.consulta.v2.llm import LlmTimeout, LlmUnavailable, build_command, run_cli, safe_empty_cwd
from app.agents.consulta.v4.qpl.canonical import canonical_json
from app.agents.consulta.v4.qpl.schema import Plan, turnplan_json_schema
from app.agents.consulta.v4.qpl.shape import operations_shape
from app.agents.consulta.v4.qpl.validate import QVError, parse
from app.agents.consulta.v4.translate.prompt import PROMPT_VERSION, build_repair_prompt

log = logging.getLogger(__name__)

MIN_REPAIR_S = 5.0  # a repair call with less than this left would only time out
Check = Callable[[Plan], Sequence[QVError]]
Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class TranslatorConfig:
    """Design §4.9: model a parameter, timeouts per attempt, a total cap, a budget per call."""

    model: str = field(default_factory=lambda: _env("SPP_CONSULTA_V3_MODEL", "sonnet"))
    claude_bin: str = field(default_factory=lambda: _env("SPP_CONSULTA_CLAUDE_BIN", "claude"))
    # 0.05 (design §4.9) aborted the first, cache-cold sonnet call (it writes ~13 k tokens of prefix: 0.067 USD, measured:
    # `error_max_budget_usd`). 0.10 is the p95 cost target (§1.3); warm calls cost 0.018-0.024.
    budget_usd: str = field(default_factory=lambda: _env("SPP_CONSULTA_V3_BUDGET_USD", "0.10"))
    # One attempt may use most of the total cap: measured calls take 7-18 s (sonnet) and 11-15 s (haiku), so the old
    # 12 s per attempt cut healthy answers off and the retry then burned the rest. The retry only exists for a REAL
    # hang and only with what is left of the cap (>= `min_attempt_s`).
    translate_timeout_s: float = field(
        default_factory=lambda: float(_env("SPP_CONSULTA_V3_TRANSLATE_S", "20"))
    )
    hang_retry_timeout_s: float = 8.0  # ceiling of the one retry when the first attempt hangs
    min_attempt_s: float = 5.0  # no retry / repair is started with less than this left of the total cap
    repair_timeout_s: float = field(default_factory=lambda: float(_env("SPP_CONSULTA_V3_REPAIR_S", "8")))
    total_timeout_s: float = field(default_factory=lambda: float(_env("SPP_CONSULTA_V3_TOTAL_S", "25")))


class TranslationFailed(RuntimeError):
    def __init__(self, message: str, errors: Sequence[QVError] = ()):
        super().__init__(message)
        self.errors = list(errors)


@dataclass
class Completion:
    text: str
    cost_usd: float | None = None
    ms: int = 0
    usage: dict[str, Any] = field(default_factory=dict)  # CLI diagnostics: api_ms, turns, tokens, cache hits


@dataclass
class Translation:
    plan: Plan
    raw: str
    repaired: bool = False
    calls: int = 1
    cost_usd: float = 0.0
    ms: int = 0
    backend: str = ""
    resolved: list[str | None] = field(default_factory=list)  # per call: full model id the CLI reported


class Translator:
    """Base: subclasses implement `complete`; `translate` is the shared parse + single-repair flow."""

    name = "translator"

    @property
    def version(self) -> str:
        """Part of the cache keys (T0, T1): a different backend, model or prompt is a different translator."""
        return f"{self.name}:{PROMPT_VERSION}"

    def complete(
        self, system: str, user: str, *, timeout_s: float
    ) -> Completion:  # pragma: no cover - abstract
        raise NotImplementedError

    def translate(
        self,
        system: str,
        user: str,
        *,
        key: str = "",
        check: Check | None = None,
        timeout_s: float | None = None,
        total_s: float | None = None,
    ) -> Translation:
        """`total_s`: what is left of the total cap; the repair call gets at most that, and none if it is too little."""
        t0 = time.monotonic()
        first = self.complete(system, user, timeout_s=timeout_s or 12.0)
        calls, cost = 1, first.cost_usd or 0.0
        errs = self._findings(first.text, check)
        if isinstance(errs, Plan_):
            return Translation(errs.plan, first.text, False, calls, cost, _ms(t0), self.name, [first.usage.get("model")])
        left = None if total_s is None else total_s - (time.monotonic() - t0)
        if left is not None and left < MIN_REPAIR_S:
            raise TranslationFailed("El plan no es válido y no queda tiempo para repararlo.", errs)
        repair = build_repair_prompt(user, first.text, errs)
        second = self.complete(
            system, repair, timeout_s=min(8.0, timeout_s or 8.0, left if left is not None else 8.0)
        )
        calls, cost = 2, cost + (second.cost_usd or 0.0)
        again = self._findings(second.text, check)
        if isinstance(again, Plan_):
            try:
                same = canonical_json(again.plan) == canonical_json(first.text)
            except Exception:  # first one did not even parse: nothing to compare with
                same = False
            if not same:
                return Translation(
                    again.plan, second.text, True, calls, cost, _ms(t0), self.name,
                    [first.usage.get("model"), second.usage.get("model")],
                )
            again = [QVError("QV-REPAIR", "", "La reparación devolvió el mismo plan.")]
        raise TranslationFailed("El plan no es válido tras una reparación.", again)

    @staticmethod
    def _findings(text: str, check: Check | None) -> Plan_ | list[QVError]:
        parsed = parse(_strip_fence(text))
        if isinstance(parsed, list):
            return parsed
        parsed = operations_shape(parsed)  # «Revenue» in the Operations variant with no `vs` is the Operations deviation (bank AD-11)
        errs = list(check(parsed)) if check else []
        return errs if errs else Plan_(parsed)


@dataclass
class Plan_:  # a parsed, accepted plan (private marker so `errs` can be a list or this)
    plan: Plan


def resolved_model(payload: dict) -> str | None:
    """The full model id the CLI says it ran: the `modelUsage` key with the most output tokens (a helper model, e.g.
    a Haiku sub-call, can appear next to the main one). None when the JSON does not carry it: never guessed."""
    mu = payload.get("modelUsage")
    if not isinstance(mu, dict) or not mu:
        return None
    def out(k: str) -> float:
        v = mu[k]
        return float(v.get("outputTokens") or 0) if isinstance(v, dict) else 0.0
    return str(max(mu, key=out))


def _usage(payload: dict) -> dict[str, Any]:
    u = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    return {
        "model": resolved_model(payload),
        "api_ms": payload.get("duration_api_ms"),
        "turns": payload.get("num_turns"),
        "in": u.get("input_tokens"),
        "out": u.get("output_tokens"),
        "cache_read": u.get("cache_read_input_tokens"),
        "cache_create": u.get("cache_creation_input_tokens"),
    }


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


def _strip_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    return t.strip()


# ---------------------------------------------------------------- local: claude CLI
def provider_schema() -> dict:
    """`turnplan_json_schema()` without OpenAPI's `discriminator` and the `title`s (tokens: the schema is sent on every call): the CLI's Ajv strict mode rejects the
    unknown keyword (found on the first real call), and `oneOf` / `anyOf` + the `const` of each branch say the same."""

    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k not in ("discriminator", "title")}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    schema = strip(turnplan_json_schema())
    defs = schema.pop("$defs", {})
    # the API wants an object at the root (a bare oneOf is refused: «input_schema.type: Field required»): the plan
    # travels under one key and `complete` unwraps it
    return {
        "type": "object",
        "properties": {"plan": schema},
        "required": ["plan"],
        "additionalProperties": False,
        "$defs": defs,
    }


_BOUNDS = ("default", "minItems", "maxItems", "minimum", "maximum", "pattern", "description", "examples")


def compact_schema() -> dict:
    """`provider_schema()` shrunk for the CLI, which sends it on EVERY call as a tool definition (~16 KB, ~4 k tokens).

    Kept: structure, `required`, `enum`, `const`, `additionalProperties: false`, so the model still sees the grammar.
    Dropped: `default`s (pydantic fills them), numeric/length bounds, `pattern` and prose, `type: string` next to a
    `const`, and the long `$defs` names (renamed `a`, `b`… in sorted order, so the bytes are stable). Nothing here
    is validation: `qpl.validate.parse` and `validate` run on every answer and are the authority (QV-01…)."""
    schema = provider_schema()
    names = {n: _short(i) for i, n in enumerate(sorted(schema["$defs"]))}

    def go(node: Any) -> Any:
        if isinstance(node, dict):
            out: dict[str, Any] = {}
            for k, v in node.items():
                if k in _BOUNDS:
                    continue
                if k == "$ref":
                    out[k] = "#/$defs/" + names[v.rsplit("/", 1)[1]]
                elif k == "properties":
                    out[k] = {pk: go(pv) for pk, pv in v.items()}
                elif k == "$defs":
                    out[k] = {names[dk]: go(dv) for dk, dv in sorted(v.items())}
                else:
                    out[k] = go(v)
            if "const" in out and out.get("type") == "string":
                del out["type"]
            return out
        if isinstance(node, list):
            return [go(v) for v in node]
        return node

    return _hoist_repeats(go(schema))


def _dump(x: Any) -> str:
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _count_repeats(x: Any, seen: dict[str, int], min_len: int) -> None:
    if isinstance(x, dict):
        if len(x) == 1 or "oneOf" in x:  # unions and single-key wrappers only, never whole objects
            t = _dump(x)
            if len(t) >= min_len:
                seen[t] = seen.get(t, 0) + 1
        for v in x.values():
            _count_repeats(v, seen, min_len)
    elif isinstance(x, list):
        for v in x:
            _count_repeats(v, seen, min_len)


def _replace_node(x: Any, text: str, ref: dict) -> Any:
    if isinstance(x, dict):
        return ref if _dump(x) == text else {k: _replace_node(v, text, ref) for k, v in x.items()}
    if isinstance(x, list):
        return [_replace_node(v, text, ref) for v in x]
    return x


def _hoist_repeats(schema: dict, min_len: int = 90, rounds: int = 6) -> dict:
    """Move the biggest subtree that repeats (the 8-way perimeter `oneOf` appears 9 times, the condition one 6) into
    one `$defs` entry and point each copy at it. Pure refactoring of the same grammar; deterministic (ties by text)."""
    for n in range(rounds):
        seen: dict[str, int] = {}
        _count_repeats(schema, seen, min_len)
        gain = {t: (c - 1) * len(t) - c * 24 for t, c in seen.items() if c > 1}
        if not gain or max(gain.values()) <= 0:
            break
        best = min(gain, key=lambda t: (-gain[t], t))
        name = f"_{n}"
        schema = _replace_node(schema, best, {"$ref": "#/$defs/" + name})
        schema["$defs"][name] = json.loads(best)
    return schema


def _short(i: int) -> str:
    return "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"[i] if i < 52 else f"d{i}"


def build_cli_command(cfg: TranslatorConfig, system: str, schema_json: str) -> list[str]:
    """The v2 builder (one copy of the isolation flags: ISSUE-030 was drift between two) plus `--json-schema`."""
    return [*build_command(cfg.claude_bin, system, cfg.model, cfg.budget_usd), "--json-schema", schema_json]


class ClaudeCliTranslator(Translator):
    name = "claude-cli"

    def __init__(self, cfg: TranslatorConfig | None = None, run: Runner = subprocess.run):
        self.cfg = cfg or TranslatorConfig()
        self._run = run
        self._schema = json.dumps(compact_schema(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @property
    def version(self) -> str:
        return f"{self.name}:{self.cfg.model}:{PROMPT_VERSION}"

    def complete(self, system: str, user: str, *, timeout_s: float) -> Completion:
        cmd = build_cli_command(self.cfg, system, self._schema)
        try:
            payload, ms = run_cli(cmd, user, timeout=timeout_s, cwd=safe_empty_cwd(), run=self._run)
        except LlmUnavailable as e:
            log.warning("translator CLI call failed (%s): %s", e.kind, e.detail or e.reason)
            raise
        structured = payload.get("structured_output")
        if isinstance(structured, dict) and set(structured) == {"plan"}:
            structured = structured["plan"]
        text = (
            json.dumps(structured, ensure_ascii=False)
            if structured is not None
            else str(payload.get("result") or "")
        )
        return Completion(text.strip(), payload.get("total_cost_usd"), ms, _usage(payload))

    def translate(self, system, user, *, key="", check=None, timeout_s=None, total_s=None):  # type: ignore[override]
        """Timeouts of §4.9, all inside the total cap: one long first attempt (a healthy answer is not cut), ONE retry
        only if it hangs and only with the time that is left, and a repair that gets what remains of the cap."""
        t0 = time.monotonic()
        cap = total_s or self.cfg.total_timeout_s
        first = min(timeout_s or self.cfg.translate_timeout_s, cap)
        try:
            return super().translate(system, user, key=key, check=check, timeout_s=first, total_s=cap)
        except LlmTimeout:
            left = cap - (time.monotonic() - t0)
            if left < self.cfg.min_attempt_s:
                raise
            return super().translate(
                system,
                user,
                key=key,
                check=check,
                timeout_s=min(self.cfg.hang_retry_timeout_s, left),
                total_s=left,
            )


# ---------------------------------------------------------------- Azure (interface + config only)
@dataclass(frozen=True)
class AzureConfig:
    endpoint: str = ""
    deployment: str = "consulta-translator"  # `chatModelName` is a deployment parameter (design §4.9)
    api_version: str = "2024-10-21"
    seed: int = 20261029
    timeout_s: float = 12.0


class AzureOpenAITranslator(Translator):
    """Structured outputs (`response_format=json_schema`, strict), temperature 0 and a fixed seed. Not callable here:
    D-V3-2 decides Azure, and the strict-mode schema needs the P-Azure pass (every property required, no defaults).
    `request_body` is the contract; `transport(url, body, timeout) -> dict` is injected by the deployment."""

    name = "azure-openai"

    def __init__(
        self, cfg: AzureConfig | None = None, transport: Callable[[str, dict, float], dict] | None = None
    ):
        self.cfg, self._transport = cfg or AzureConfig(), transport

    @property
    def version(self) -> str:
        return f"{self.name}:{self.cfg.deployment}:{PROMPT_VERSION}"

    def request_body(self, system: str, user: str) -> dict[str, Any]:
        return {
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
            "seed": self.cfg.seed,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "turnplan", "strict": True, "schema": provider_schema()},
            },
        }

    def complete(self, system: str, user: str, *, timeout_s: float) -> Completion:
        if self._transport is None:
            raise LlmUnavailable(
                detail="Azure OpenAI no está disponible desde este entorno (D-V3-2)", kind="no_transport"
            )
        url = f"{self.cfg.endpoint}/openai/deployments/{self.cfg.deployment}/chat/completions?api-version={self.cfg.api_version}"
        t0 = time.monotonic()
        resp = self._transport(url, self.request_body(system, user), timeout_s)
        text = resp["choices"][0]["message"]["content"]
        return Completion(text, None, _ms(t0))


# ---------------------------------------------------------------- tests and CI
def replay_key(delex: str, signature: str) -> str:
    """What a recorded plan is filed under: the delexicalised signature of the question (design §4.4)."""
    return hashlib.sha256(f"{delex}\n{signature}".encode()).hexdigest()[:24]


class ReplayMiss(LookupError):
    pass


class ReplayTranslator(Translator):
    """Replays recorded plans by key; never calls a model. `record` / `save` / `load` keep them in a JSONL file so a
    real run can be captured once (with `RecordingTranslator`) and replayed in CI (S-6)."""

    name = "replay"

    def __init__(self, plans: dict[str, str | dict] | None = None):
        self._plans: dict[str, str] = {
            k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            for k, v in (plans or {}).items()
        }
        self.calls: list[str] = []

    def record(self, key: str, plan: str | dict) -> None:
        self._plans[key] = plan if isinstance(plan, str) else json.dumps(plan, ensure_ascii=False)

    def save(self, path: Path) -> None:
        path.write_text(
            "".join(
                json.dumps({"key": k, "plan": json.loads(v)}, ensure_ascii=False, sort_keys=True) + "\n"
                for k, v in sorted(self._plans.items())
            ),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: Path) -> ReplayTranslator:
        r = cls()
        for ln in path.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                d = json.loads(ln)
                r.record(d["key"], d["plan"])
        return r

    def complete(
        self, system: str, user: str, *, timeout_s: float
    ) -> Completion:  # pragma: no cover - key-based
        raise ReplayMiss("ReplayTranslator answers by key: use translate(..., key=replay_key(...))")

    def translate(self, system, user, *, key="", check=None, timeout_s=None, total_s=None):  # type: ignore[override]
        self.calls.append(key)
        if key not in self._plans:
            raise ReplayMiss(f"no recorded plan for key {key}")
        text = self._plans[key]
        res = self._findings(text, check)
        if isinstance(res, Plan_):
            return Translation(res.plan, text, False, 0, 0.0, 0, self.name)
        raise TranslationFailed("El plan grabado no es válido.", res)


class RecordingTranslator(Translator):
    """Wraps a real backend and records every accepted plan under its key, for later replay."""

    def __init__(self, inner: Translator, sink: ReplayTranslator):
        self.inner, self.sink, self.name = inner, sink, f"recording[{inner.name}]"

    @property
    def version(self) -> str:
        return self.inner.version

    def complete(self, system, user, *, timeout_s):  # pragma: no cover
        return self.inner.complete(system, user, timeout_s=timeout_s)

    def translate(self, system, user, *, key="", check=None, timeout_s=None, total_s=None):  # type: ignore[override]
        res = self.inner.translate(system, user, key=key, check=check, timeout_s=timeout_s, total_s=total_s)
        self.sink.record(key, res.raw)
        return res
