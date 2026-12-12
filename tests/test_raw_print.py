"""Raw print mode sends only the supplied text, regardless of provider or local context."""
import io
import sys

import pytest

from fake_providers import FakeAnthropic, FakeChat, text
from fakes import FakeResponses, call, say
from freehand import cli, session
from freehand.runtime import providers, shell


@pytest.mark.parametrize("provider,flag", [(providers.RESPONSES, "-r"), (providers.CHAT, "--r"),
                                            (providers.ANTHROPIC, "--raw")])
def test_raw_request(tmp_path, monkeypatch, capsys, provider, flag):
    task = "  first line\r\nsecond line\n"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "context_block", lambda *a, **kw: pytest.fail("raw mode looked up context"))
    session.save_setting("progress_updates", True)
    if provider == providers.CHAT:
        srv = FakeChat([{"content": "ok"}])
        monkeypatch.setattr(sys, "stdin", io.StringIO(task))
        argv = [flag, "-p", "-"]
        expected = [{"role": "user", "content": task}]
    elif provider == providers.ANTHROPIC:
        srv = FakeAnthropic([[text("ok")]])
        monkeypatch.setenv("ANTHROPIC_API_KEY", "offline-test")
        argv = ["--api-key-env", "ANTHROPIC_API_KEY", "-p", task, flag]
        expected = [{"role": "user", "content": [text(task)]}]
    else:
        srv = FakeResponses([[say("ok")]])
        argv = [flag, task]
        expected = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": task}]}]
    try:
        assert cli.main(["--provider", provider, "--api-base", srv.url, "--model", "test", *argv]) == 0
    finally:
        srv.close()
    body, = srv.requests
    assert body.get("input", body.get("messages")) == expected
    assert not {"instructions", "system", "tools", "tool_choice", "parallel_tool_calls"} & body.keys()
    assert capsys.readouterr().out.strip() == "ok"


def test_raw_does_not_execute_unsolicited_tool_calls(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    srv = FakeResponses([[call(shell.TOOL_NAME, 1, command="echo unexpected > ran.txt")]])
    try:
        assert cli.main(["--api-base", srv.url, "-r", "hi"]) == 1
    finally:
        srv.close()
    assert len(srv.requests) == 1 and not (tmp_path / "ran.txt").exists()
    assert "no tool was run" in capsys.readouterr().err


@pytest.mark.parametrize("args", [["--r"], ["-r", "one", "-p", "two"], ["--continue", "-r", "one"],
                                  ["--resume", "abc", "--raw", "one"]])
def test_raw_requires_one_fresh_task(args):
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2
