"""Reasoning efforts per model and service, from the catalog's reasoning_options; no inference calls."""
from __future__ import annotations

import pytest

from fakes import FakeResponses, say
from freehand import cli, modelmetadata, session, ui
from freehand.runtime import auth, providers
from test_provider_conformance import _dummy_agent
import test_workbench as wb

client = wb.client
KIMI = "https://api.moonshot.ai/v1"


def use_kimi(model="kimi-k3.1-pro", effort=None):
    for key, value in {"provider": "openai-chat", "api_base": KIMI, "api_key_env": "MOONSHOT_API_KEY",
                       "model": model, "reasoning_effort": effort}.items():
        if value is not None:
            session.save_setting(key, value)


@pytest.mark.parametrize("options, levels", [
    ([{"type": "effort", "values": ["low", "high", "max"]}], "low high max"),
    ([{"type": "toggle"}], "none high"),                            # off, and on at the default level
    ([{"type": "toggle"}, {"type": "effort", "values": ["max", "minimal", "high"]}], "none high max"),
    ([{"type": "effort", "values": ["max", "none", "low"]}], "none low max"),
    ([], ""),                                                       # thinks, but cannot be set
    ([{"type": "budget_tokens", "min": 1024}], None),               # no Freehand setting for a budget
    (None, None), ("toggle", None), ([{"type": "effort", "values": "low"}], None)])
def test_catalog_reasoning_options_become_freehand_levels(options, levels):
    assert modelmetadata.effort_levels(options) == levels


def test_levels_are_kept_per_service_and_looked_up_by_the_api_host():
    def entry(*options):
        return {"reasoning_options": list(options)}
    effort = lambda *values: {"type": "effort", "values": list(values)}         # noqa: E731
    catalog = {"moonshotai": {"api": KIMI, "models": {"kimi-k3": entry(effort("low", "high", "max"))}},
               "resale": {"api": "https://resale.example/v1", "models": {"kimi-k3": entry({"type": "toggle"})}},
               "anthropic": {"models": {"claude-x": entry(effort("low", "max"))}},
               "google-vertex": {"models": {"claude-x@default": entry()}},
               "twins-a": {"api": "https://twins.example/a", "models": {"m": entry(effort("low", "high"))}},
               "twins-b": {"api": "https://twins.example/b", "models": {"m": entry(effort("high", "max"))}},
               "budget": {"api": "https://budget.example", "models": {"m": entry({"type": "budget_tokens"})}},
               "broken": None}
    table = modelmetadata.build_efforts(catalog)
    assert table == {"api.moonshot.ai": {"kimi-k3": "low high max"}, "resale.example": {"kimi-k3": "none high"},
                     "anthropic": {"claude-x": "low max"}, "google-vertex": {"claude-x@default": ""},
                     "twins.example": {"m": "high"}}                # one host, two providers: what both accept

    def look(base, model):
        return modelmetadata.efforts([table], base, model)
    assert look(KIMI, "kimi-k3") == ["low", "high", "max"]
    assert look("https://resale.example/v1", "moonshotai/kimi-k3") == ["none", "high"]
    assert look("https://api.anthropic.com", "claude-x") == ["low", "max"]          # a provider without an address
    assert look("https://aiplatform.googleapis.com/v1/projects/p/locations/global", "claude-x") == []
    assert look("http://127.0.0.1:4000/v1", "kimi-k3") is None                       # a gateway: not known
    assert look("", "kimi-k3") is None and look(KIMI, "") is None
    assert modelmetadata.clean_efforts({"h": {"m": "low max", "bad": "loud", "n": 3}, "x": []}) == {"h": {"m": "low max"}}


def test_the_bundled_snapshot_has_the_levels_the_services_document():
    def look(base, model):
        return modelmetadata.efforts([modelmetadata.bundled_efforts()], base, model)
    assert look(KIMI, "kimi-k3.1-pro") == ["low", "high", "max"]
    assert look("https://open.bigmodel.cn/api/paas/v4", "glm-5.2") == ["none", "high", "max"]
    assert look("https://api.minimax.io/v1", "MiniMax-M3") == ["none", "high"]
    assert look("https://api.minimax.cn/v1", "MiniMax-M4") == ["low", "medium", "high", "xhigh", "max"]


@pytest.mark.parametrize("effort, offered, fitted", [
    ("medium", ["low", "high", "max"], "high"),                     # a tie goes to the higher level
    ("xhigh", ["low", "high", "max"], "max"),
    ("low", ["none", "high"], "high"),                              # never off in place of a level
    ("none", ["low", "high", "max"], "low"),
    ("max", ["none", "low", "medium", "high", "xhigh"], "xhigh"),
    ("high", ["low", "high"], "high"),
    ("persistent", [], "high"),
    ("max", ["high", "xhigh", "persistent"], "xhigh"),
    ("high", [], "high")])                                          # cannot be set: left as it is
def test_an_effort_a_model_does_not_take_becomes_the_nearest_it_does(effort, offered, fitted):
    assert session.fit_effort(effort, offered) == fitted


def test_new_sessions_and_model_switches_get_an_effort_the_model_takes(tmp_path):
    use_kimi(effort="medium")
    cfg = session.new_config(tmp_path, interactive=True)
    assert cfg["reasoning_effort"] == "high" and session.model_efforts(cfg) == ["low", "high", "max"]
    assert session.model_changes({**cfg, "reasoning_effort": "xhigh"}, "kimi-k3.1-pro")["reasoning_effort"] == "max"
    assert "reasoning_effort" not in session.model_changes(cfg, "kimi-k2.7-code")     # set by the model
    assert session.model_efforts(cfg, "kimi-k2.7-code") == []
    assert session.model_efforts({**cfg, "api_base": "http://127.0.0.1:4000/v1"}) == list(ui.EFFORTS)


def test_catalog_sync_stores_the_levels_and_a_model_list_refresh_keeps_them(monkeypatch):
    catalog = {"svc": {"api": "https://svc.example/v1", "models": {"m": {
        "limit": {"context": 1000, "output": 100}, "reasoning_options": [{"type": "toggle"}]}}}}
    monkeypatch.setattr(auth, "get_json", lambda *a, **kw: catalog)
    assert session.sync_catalog() == 1
    assert session.model_efforts({"api_base": "https://svc.example/v1"}, "m") == ["none", "high"]
    monkeypatch.setattr(auth, "get_json", lambda *a, **kw: {"data": [{"id": "m"}]})
    session.refresh_models("token", "https://svc.example/v1", providers.CHAT)
    assert session.model_efforts({"api_base": "https://svc.example/v1"}, "m") == ["none", "high"]


def test_the_browser_is_offered_and_may_set_only_the_efforts_of_the_model(client, monkeypatch):
    use_kimi(effort="medium")
    assert client.request("/api/state")[1]["efforts"] == ["low", "high", "max"]
    sid = wb.create(client)
    state = client.request(f"/api/sessions/{sid}")[1]["state"]
    assert state["efforts"] == ["low", "high", "max"] and state["reasoning_effort"] == "high"
    status, error = client.request(f"/api/sessions/{sid}/config", {"key": "reasoning_effort", "value": "medium"})
    assert status == 409 and "low, high or max" in str(error)
    assert client.request(f"/api/sessions/{sid}/config", {"key": "reasoning_effort", "value": "max"})[0] == 200
    changed = client.request(f"/api/sessions/{sid}/config", {"key": "model", "value": "kimi-k2.6"})[1]["state"]
    assert changed["efforts"] == ["none", "high"] and changed["reasoning_effort"] == "high"
    monkeypatch.setattr(ui, "list_models", lambda cfg: ["kimi-k3.1-pro", "kimi-k2.7-code"])
    assert client.request(f"/api/sessions/{sid}/models")[1]["efforts"] == {
        "kimi-k3.1-pro": ["low", "high", "max"], "kimi-k2.7-code": []}


def test_persistent_is_an_astra_responses_mode_even_after_catalog_sync(client, monkeypatch):
    model = "gpt-6.3-astra"
    session.save_setting("model", model)
    assert client.request("/api/state")[1]["efforts"][-1] == "persistent"
    catalog = {"openai": {"models": {model: {"reasoning": True, "reasoning_options": [
        {"type": "effort", "values": ["low", "high", "max"]}]}}}}
    monkeypatch.setattr(auth, "get_json", lambda *a, **kw: catalog)
    session.sync_catalog()
    assert client.request("/api/state")[1]["efforts"] == ["low", "high", "max", "persistent"]
    sid = wb.create(client)
    route = f"/api/sessions/{sid}/config"
    effort = {"key": "reasoning_effort", "value": "persistent"}
    assert client.request(route, effort)[1]["state"]["reasoning_effort"] == "persistent"
    changed = client.request(route, {"key": "model", "value": "gpt-6.2-astra"})[1]["state"]
    assert changed["reasoning_effort"] == "max"
    assert client.request(route, effort)[0] == 409
    cfg = {"api_base": "https://api.openai.com/v1", "provider": providers.CHAT}
    assert "persistent" not in session.model_efforts(cfg, model)


def test_persistent_cli_sends_a_deadline_and_hosted_clock_instead_of_fixed_effort(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    srv = FakeResponses([[say("done")]])
    try:
        assert cli.main(["--api-base", srv.url, "--model", "gpt-6.3-astra", "--effort", "persistent", "-p", "hi"]) == 0
    finally:
        srv.close()
    body, = srv.requests
    assert body["reasoning"] == {"experimental": {"persistent": {"deadline": "24h"}}}
    assert {"type": "clock"} in body["tools"]
    assert any(tool["type"] == "function" for tool in body["tools"])


def test_persistent_cannot_be_used_in_raw_mode_even_as_a_saved_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "run_print", lambda *a, **kw: pytest.fail("must not start a session"))
    session.save_setting("model", "gpt-6.3-astra")
    assert cli.main(["--effort", "persistent", "--raw", "hi"]) == 2
    session.save_setting("reasoning_effort", "persistent")
    assert cli.main(["--raw", "hi"]) == 2


def test_chatgpt_persistent_uses_codex_effort_without_changing_tools_or_session():
    agent = _dummy_agent("gpt-6.3-astra", effort="persistent")
    agent.cfg["reasoning_summary"] = "auto"
    tools = list(agent.tools)
    body = providers.Responses().body(agent, plan=True)
    assert body["reasoning"] == {"effort": "disabled", "summary": "auto"}
    assert body["tools"] == tools
    assert body["instructions"] == agent.prompt
    assert agent.cfg["reasoning_effort"] == "persistent"


def test_persistent_continuation_replays_timing_and_phase_without_executing_the_clock():
    provider = providers.Responses()
    agent = _dummy_agent("gpt-6.3-astra", effort="persistent")
    agent.cfg["reasoning_summary"] = "auto"
    output = [{"type": "reasoning_deadline", "deadline": "2026-12-08T14:00:00Z", "reason": "activated"},
              {"type": "current_time_reminder", "current_time": "2026-12-07T14:00:00Z"},
              {"type": "clock_call", "call_id": "clock_1"},
              {"type": "clock_call_output", "call_id": "clock_1", "output": "2026-12-07T14:20:00Z"},
              {"type": "message", "role": "assistant", "phase": "commentary", "content": []},
              {"type": "function_call", "call_id": "tool_1", "name": "bash", "arguments": "{}"}]
    agent.items, calls, _ = provider.digest({"output": output})
    assert [call["call_id"] for call in calls] == ["tool_1"]
    result = provider.tool_result("tool_1", "done")
    agent.items.append(result)
    body = provider.body(agent, plan=False)
    assert body["input"] == [*output, result]
    assert body["reasoning"] == {"summary": "auto", "experimental": {"persistent": {"deadline": "24h"}}}
    assert body["tools"] == [*agent.tools, {"type": "clock"}]
    agent.cfg["reasoning_effort"] = "max"
    fixed = provider.body(agent, plan=True)
    assert fixed["reasoning"] == {"summary": "auto", "effort": "max"}
    assert {"type": "clock"} not in fixed["tools"]


def test_the_command_line_refuses_an_effort_the_model_does_not_take(tmp_path, monkeypatch, capsys):
    use_kimi()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "run_print", lambda *a, **kw: pytest.fail("must not start a session"))
    assert cli.main(["--effort", "medium", "-p", "hi"]) == 2
    assert "kimi-k3.1-pro takes the reasoning effort low, high, max" in capsys.readouterr().err
    assert cli.main(["--model", "kimi-k2.7-code", "--effort", "high", "-p", "hi"]) == 2
    assert "cannot be set" in capsys.readouterr().err


def test_names_said_for_the_levels():
    assert ui.effort_label("none", ["none", "high"]) == "off" and ui.effort_label("high", ["none", "high"]) == "on"
    assert ui.effort_label("high", ["none", "high", "max"]) == "high"
    assert ui.efforts_text(["low", "high", "max"]) == "low, high or max"


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-haiku-5-5"])
def test_claude_turns_thinking_off_for_none_instead_of_sending_an_effort_it_rejects(model):
    params = providers.Anthropic().params(_dummy_agent(model, "https://api.anthropic.com", effort="none"))
    assert params["thinking"] == {"type": "disabled"} and "output_config" not in params


@pytest.mark.parametrize("effort", ["none", "high"])
def test_mistral_medium_35_cli_accepts_documented_efforts(tmp_path, monkeypatch, effort):
    monkeypatch.chdir(tmp_path)
    captured = []

    def run_print(task, cwd, overrides, *args, **kwargs):
        cfg = session.new_config(cwd, interactive=False, overrides=overrides)
        captured.append(cfg)
        return 0

    monkeypatch.setattr(cli, "run_print", run_print)
    assert cli.main(["--provider", "openai-chat", "--api-base", "https://api.mistral.ai/v1",
                     "--model", "mistral-medium-3.5", "--effort", effort, "-p", "hi"]) == 0
    assert captured[0]["reasoning_effort"] == effort
    assert session.model_efforts(captured[0]) == ["none", "high"]
    agent = _dummy_agent(captured[0]["model"], captured[0]["api_base"], effort=effort)
    assert providers.Chat().body(agent)["reasoning_effort"] == effort


@pytest.mark.parametrize("effort", ["low", "medium", "xhigh", "max"])
def test_mistral_medium_35_cli_rejects_unsupported_efforts(tmp_path, monkeypatch, capsys, effort):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "run_print", lambda *a, **kw: pytest.fail("must not start a session"))
    assert cli.main(["--provider", "openai-chat", "--api-base", "https://api.mistral.ai/v1",
                     "--model", "mistral-medium-3.5", "--effort", effort, "-p", "hi"]) == 2
    assert "takes the reasoning effort none, high" in capsys.readouterr().err


def test_mistral_medium_35_defaults_fit_without_changing_other_services(tmp_path):
    overrides = {"provider": "openai-chat", "api_base": "https://api.mistral.ai/v1",
                 "model": "mistral-medium-3.5"}
    cfg = session.new_config(tmp_path, interactive=False, overrides=overrides)
    assert cfg["reasoning_effort"] == "high"
    cfg = session.new_config(tmp_path, interactive=False, overrides={**overrides, "reasoning_effort": "none"})
    assert cfg["reasoning_effort"] == "none"
    assert session.model_efforts({**cfg, "api_base": "https://gateway.example/v1"}) == list(ui.EFFORTS)
    assert session.model_efforts({**cfg, "api_base": "https://api.cortecs.ai/v1"}) == []
