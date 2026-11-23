from __future__ import annotations

import json
import subprocess

import pytest

from app.agents.consulta.v2.llm import LlmTimeout, LlmUnavailable
from app.agents.consulta.v4.qpl import QVError
from app.agents.consulta.v4.qpl.canonical import canonical_json
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.translate.backends import (
    AzureConfig,
    AzureOpenAITranslator,
    ClaudeCliTranslator,
    RecordingTranslator,
    ReplayMiss,
    ReplayTranslator,
    TranslationFailed,
    TranslatorConfig,
    build_cli_command,
    replay_key,
)

GOOD = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Revenue"}]}]}
GOOD2 = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "CCI%"}]}]}
BAD = {"type": "query", "steps": [{"id": "s1", "output": "nope"}]}


class FakeRun:
    """A `subprocess.run` stand-in answering from a script of structured outputs (or raising)."""

    def __init__(self, *outs):
        self.outs, self.calls = list(outs), []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        o = self.outs.pop(0)
        if isinstance(o, Exception):
            raise o
        body = {"is_error": False, "structured_output": o, "result": "", "total_cost_usd": 0.01}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(body), "")


def cli(*outs, cfg=None):
    r = FakeRun(*outs)
    return ClaudeCliTranslator(cfg or TranslatorConfig(model="sonnet", claude_bin="claude"), run=r), r


def test_command_is_text_only_schema_constrained_and_model_from_config():
    cmd = build_cli_command(TranslatorConfig(model="haiku", budget_usd="0.05"), "SYS", '{"x":1}')
    assert cmd[cmd.index("--model") + 1] == "haiku"
    assert cmd[cmd.index("--json-schema") + 1] == '{"x":1}'
    assert (
        cmd[cmd.index("--tools") + 1] == ""
        and "--strict-mcp-config" in cmd
        and "--no-session-persistence" in cmd
    )
    assert cmd[cmd.index("--max-budget-usd") + 1] == "0.05"


def test_model_defaults_to_sonnet_and_follows_the_env(monkeypatch):
    monkeypatch.delenv("SPP_CONSULTA_V3_MODEL", raising=False)
    assert TranslatorConfig().model == "sonnet"
    monkeypatch.setenv("SPP_CONSULTA_V3_MODEL", "opus")
    assert TranslatorConfig().model == "opus"
    assert ClaudeCliTranslator(TranslatorConfig()).version.startswith("claude-cli:opus:")


def test_happy_path_one_call():
    t, run = cli(GOOD)
    res = t.translate("S", "U")
    assert (
        isinstance(res.plan, Query)
        and res.calls == 1
        and not res.repaired
        and res.cost_usd == pytest.approx(0.01)
    )
    assert len(run.calls) == 1 and run.calls[0][1]["input"] == "U"


def test_schema_failure_gets_exactly_one_repair_with_the_findings():
    t, run = cli(BAD, GOOD)
    res = t.translate("S", "U")
    assert res.repaired and res.calls == 2
    assert "QV-01" in run.calls[1][1]["input"] and "No devuelvas el mismo plan" in run.calls[1][1]["input"]


def test_second_failure_raises_and_never_a_third_call():
    t, run = cli(BAD, BAD, GOOD)
    with pytest.raises(TranslationFailed) as e:
        t.translate("S", "U")
    assert e.value.errors and len(run.calls) == 2


def test_semantic_check_failure_repairs_and_same_plan_is_refused():
    check = lambda p: [QVError("QV-05", "m1", "no se usa")]  # noqa: E731
    t, _ = cli(GOOD, GOOD)
    with pytest.raises(TranslationFailed) as e:
        t.translate("S", "U", check=check)
    assert e.value.errors[0].code == "QV-05"
    seen = []

    def check2(p):
        seen.append(canonical_json(p))
        return [QVError("QV-05", "m1", "x")] if len(seen) == 1 else []

    t2, _ = cli(GOOD, GOOD2)
    assert t2.translate("S", "U", check=check2).repaired
    t3, _ = cli(GOOD, GOOD)
    with pytest.raises(
        TranslationFailed
    ) as e3:  # repaired to the SAME plan: refused even though check2 would pass it
        seen.clear()
        t3.translate("S", "U", check=check2)
    assert e3.value.errors[0].code == "QV-REPAIR"


def test_a_hang_is_retried_once_inside_the_total_cap_then_unavailable():
    t, run = cli(subprocess.TimeoutExpired("claude", 12), GOOD)
    assert t.translate("S", "U").calls == 1 and len(run.calls) == 2
    t2, _ = cli(subprocess.TimeoutExpired("claude", 12), subprocess.TimeoutExpired("claude", 8))
    with pytest.raises(LlmTimeout):
        t2.translate("S", "U")
    t3, _ = cli(FileNotFoundError())
    with pytest.raises(LlmUnavailable):
        t3.translate("S", "U")


def test_cli_error_payload_is_unavailable_not_a_plan():
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, json.dumps({"is_error": True, "result": "boom"}), "")

    with pytest.raises(LlmUnavailable):
        ClaudeCliTranslator(TranslatorConfig(), run=run).translate("S", "U")


def test_fenced_json_text_is_accepted():
    def run(cmd, **kw):
        body = {"is_error": False, "result": "```json\n" + json.dumps(GOOD) + "\n```", "total_cost_usd": 0}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(body), "")

    assert isinstance(ClaudeCliTranslator(TranslatorConfig(), run=run).translate("S", "U").plan, Query)


def test_azure_is_interface_only_here():
    az = AzureOpenAITranslator(AzureConfig(endpoint="https://x"))
    with pytest.raises(LlmUnavailable):
        az.translate("S", "U")
    body = az.request_body("S", "U")
    assert body["temperature"] == 0 and body["seed"] == az.cfg.seed
    assert body["response_format"]["json_schema"]["strict"] is True
    sent = []
    az2 = AzureOpenAITranslator(
        transport=lambda url, b, t: (
            sent.append(url) or {"choices": [{"message": {"content": json.dumps(GOOD)}}]}
        )
    )
    assert isinstance(az2.translate("S", "U").plan, Query) and "chat/completions" in sent[0]


def test_replay_round_trip(tmp_path):
    key = replay_key("como va ⟨CLIENTE⟩ ⟨VS:plan⟩", "CLIENTE|VS:plan#sin_foco")
    r = ReplayTranslator({key: GOOD})
    res = r.translate("S", "U", key=key)
    assert res.calls == 0 and canonical_json(res.plan) == canonical_json(GOOD)
    f = tmp_path / "plans.jsonl"
    r.save(f)
    again = ReplayTranslator.load(f)
    assert canonical_json(again.translate("S", "U", key=key).plan) == canonical_json(GOOD)
    with pytest.raises(ReplayMiss):
        again.translate("S", "U", key="other")


def test_recording_translator_feeds_the_replay():
    inner, _ = cli(GOOD)
    sink = ReplayTranslator()
    RecordingTranslator(inner, sink).translate("S", "U", key="k1")
    assert canonical_json(sink.translate("S", "U", key="k1").plan) == canonical_json(GOOD)


def test_replay_key_is_the_delexicalised_signature():
    assert replay_key("a", "s") == replay_key("a", "s") != replay_key("a", "t") != replay_key("b", "s")


def test_provider_schema_is_what_the_cli_and_the_api_accept():
    """Found on the first real calls: no `discriminator` (Ajv strict), an object at the root, titles are dead weight."""
    from app.agents.consulta.v4.translate.backends import provider_schema

    s = provider_schema()
    text = json.dumps(s)
    assert (
        s["type"] == "object"
        and s["required"] == ["plan"]
        and "discriminator" not in text
        and '"title"' not in text
    )
    assert "PFilter" not in text  # the model cannot emit labels (QV-03)


def test_wrapped_structured_output_is_unwrapped():
    t, _ = cli({"plan": GOOD})
    assert isinstance(t.translate("S", "U").plan, Query)


# ---------------------------------------------------------------- latency and cost (wave 3): schema size, cache bytes, timeouts
def _walk(node, key):
    """All values under `key` anywhere in a schema tree (property NAMES are looked up through `properties`)."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                yield v
            yield from _walk(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v, key)


def test_compact_schema_is_smaller_and_keeps_the_grammar():
    from app.agents.consulta.v4.translate.backends import compact_schema, provider_schema

    full, small = provider_schema(), compact_schema()
    dump = lambda s: json.dumps(s, sort_keys=True, separators=(",", ":"))  # noqa: E731
    assert len(dump(small)) < 0.75 * len(dump(full))
    sets = lambda s, k: {json.dumps(v, sort_keys=True) for v in _walk(s, k)}  # noqa: E731
    assert sets(small, "enum") == sets(full, "enum")  # every closed vocabulary is still there
    names = lambda s: {n for ps in _walk(s, "properties") for n in ps}  # noqa: E731
    assert names(small) == names(full)  # no property added or lost
    assert not any(list(_walk(small, k)) for k in ("default", "description", "maxItems"))
    assert 'additionalProperties":false' in dump(small)


def test_compact_schema_still_accepts_every_library_plan_and_refuses_unknown_keys():
    jsonschema = pytest.importorskip("jsonschema")
    from app.agents.consulta.v4.translate.backends import compact_schema
    from app.agents.consulta.v4.translate.examples import default_library

    v = jsonschema.Draft202012Validator(compact_schema())
    assert [e.id for e in default_library().examples if list(v.iter_errors({"plan": e.turnplan}))] == []
    assert list(v.iter_errors({"plan": {**GOOD, "label": "Airbus"}}))  # additionalProperties: false


def test_the_stable_part_of_every_call_is_identical_bytes():
    """Prompt caching needs the same prefix: command (system prompt + schema) and cwd must not vary per call."""
    t, run = cli(GOOD, GOOD2)
    t.translate("SYSTEM", "pregunta uno")
    t.translate("SYSTEM", "pregunta dos, distinta")
    (c1, k1), (c2, k2) = run.calls
    assert c1 == c2  # same flags, same system prompt, same schema bytes
    assert k1["cwd"] == k2["cwd"] and str(k1["cwd"]).replace("\\", "/").endswith(".cache/spp-monitor/empty")  # fixed + private (L4), not a fresh temp dir
    assert k1["input"] != k2["input"]  # only the user prompt varies


def test_the_schema_bytes_do_not_depend_on_the_process():
    a, _ = cli()
    b, _ = cli()
    assert a._schema == b._schema


def test_the_system_and_user_prompts_keep_variable_text_out_of_the_system(cat):
    from app.agents.consulta.v4.translate.prompt import build_system_prompt

    assert build_system_prompt(cat) == build_system_prompt(cat)


def test_one_long_first_attempt_then_the_retry_only_with_what_is_left():
    cfg = TranslatorConfig(model="haiku", claude_bin="claude")
    assert cfg.translate_timeout_s >= 18 and cfg.total_timeout_s == 25  # a 12-15 s haiku answer is not cut
    t, run = cli(subprocess.TimeoutExpired("claude", 20), GOOD, cfg=cfg)
    assert t.translate("S", "U").calls == 1
    first, retry = (kw["timeout"] for _, kw in run.calls)
    assert first == cfg.translate_timeout_s and 3 <= retry <= cfg.hang_retry_timeout_s


def test_no_retry_when_the_first_attempt_used_the_cap():
    t, run = cli(subprocess.TimeoutExpired("claude", 25), GOOD)
    with pytest.raises(LlmTimeout):
        t.translate("S", "U", total_s=4.0)  # less than `min_attempt_s` left after the first attempt
    assert len(run.calls) == 1  # nothing left of the 25 s: no second attempt


def test_repair_is_skipped_when_the_cap_is_spent():
    t, run = cli(BAD, GOOD)
    with pytest.raises(TranslationFailed):
        t.translate("S", "U", total_s=1.0)
    assert len(run.calls) == 1


# A `claude -p --output-format json` result as the CLI prints it (trimmed, synthetic ids): `modelUsage` is keyed by full id.
CLI_RESULT = {
    "is_error": False, "result": "", "total_cost_usd": 0.004, "duration_api_ms": 900, "num_turns": 1,
    "usage": {"input_tokens": 10, "output_tokens": 50},
    "modelUsage": {
        "claude-haiku-4-5-20251001": {"inputTokens": 10, "outputTokens": 50, "costUSD": 0.004},
        "claude-sonnet-4-5-20250929": {"inputTokens": 2, "outputTokens": 3, "costUSD": 0.0001},
    },
}  # fmt: skip


def test_issue_091_resolved_model_comes_from_the_cli_json_and_reaches_the_trace():
    from app.agents.consulta.v4.trace import TraceBuilder
    from app.agents.consulta.v4.translate.backends import resolved_model

    assert resolved_model(CLI_RESULT) == "claude-haiku-4-5-20251001"  # the model that wrote the answer
    assert resolved_model({"result": "x"}) is None and resolved_model({"modelUsage": {}}) is None  # never guessed

    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, json.dumps({**CLI_RESULT, "structured_output": GOOD}), "")

    t = ClaudeCliTranslator(TranslatorConfig(model="haiku", claude_bin="claude"), run=run)
    res = t.translate("S", "U")
    assert res.resolved == ["claude-haiku-4-5-20251001"]
    tb = TraceBuilder("v4")
    tb.llm_call("translate", model="haiku", resolved_model=res.resolved[0])
    assert tb.build().resolved_models == ["claude-haiku-4-5-20251001"]
