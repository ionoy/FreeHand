import base64
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from fake_providers import FakeChat
from freehand import session

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows")
CLI = (sys.executable, "-m", "freehand")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    cwd = tmp_path / "workspace with spaces"
    cwd.mkdir()
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    return cwd


def run_cli(cwd, *args):
    return subprocess.run([*CLI, *args], cwd=cwd, capture_output=True, encoding="utf-8", timeout=20)


def new_session_args(provider):
    return ("--provider", "openai-chat", "--model", "fixture-model", "--api-base", provider.url + "/v1")


@pytest.mark.parametrize(("shell", "exit_code"), [("pwsh.exe", 0), ("powershell.exe", 1)])
def test_doctor_requires_powershell_7(workspace, isolated_home, monkeypatch, shell, exit_code):
    powershell = Path(shutil.which(shell))
    monkeypatch.setenv("PATH", str(powershell.parent))
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-only")
    monkeypatch.delenv("PYTHONIOENCODING")
    monkeypatch.setenv("PYTHONUTF8", "0")
    isolated_home.mkdir(exist_ok=True)
    (isolated_home / "auth.json").write_text("{}", encoding="utf-8")

    result = subprocess.run([*CLI, "doctor"], cwd=workspace, capture_output=True, timeout=20)

    assert result.returncode == exit_code, (result.stdout, result.stderr)


def test_headless_powershell_runs_in_workspace_and_reports_failures(workspace):
    child_script = "$PID | Set-Content -LiteralPath 'child pid.txt'; Start-Sleep -Seconds 90"
    child_payload = base64.b64encode(child_script.encode("utf-16-le")).decode("ascii")
    child_pid = workspace / "child pid.txt"
    commands = [
        {"command": "Set-Content -LiteralPath 'tool result.txt' -Value 'written by PowerShell'; "
                    "Get-Content -LiteralPath 'tool result.txt'"},
        {"command": "cmd.exe /d /c exit 23"},
        {"command": "$child = Start-Process -FilePath (Get-Process -Id $PID).Path "
                    f"-ArgumentList '-NoProfile', '-EncodedCommand', '{child_payload}' -WindowStyle Hidden -PassThru; "
                    "$child.WaitForExit()", "timeout_s": 5},
    ]
    provider = FakeChat([{"tool_calls": [("powershell", args) for args in commands]}, {"content": "turn finished"}])
    try:
        result = run_cli(workspace, *new_session_args(provider), "-p", "Use the shell", "--json")
    finally:
        provider.close()
        if child_pid.exists():
            pid = int(child_pid.read_text(encoding="ascii").strip())
            remaining_child = subprocess.run(
                ["pwsh.exe", "-NoProfile", "-Command",
                 f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ Stop-Process -Id {pid} -Force; exit 1 }}"],
                capture_output=True, timeout=10,
            )
            assert remaining_child.returncode == 0, f"PowerShell child {pid} survived the timeout"

    assert result.returncode == 0, result.stderr
    final = json.loads(result.stdout.splitlines()[-1])
    assert final["status"] == "done"
    assert final["summary"] == "turn finished"
    assert (workspace / "tool result.txt").read_text(encoding="ascii").strip() == "written by PowerShell"
    assert child_pid.exists(), "PowerShell did not start a child before the timeout"
    tools = provider.requests[0]["tools"]
    assert "powershell" in {tool["function"]["name"] for tool in tools}
    outputs = [m["content"] for m in provider.requests[1]["messages"] if m["role"] == "tool"]
    assert "written by PowerShell" in outputs[0]
    assert "[exit 0," in outputs[0]
    assert "[exit 23," in outputs[1]
    assert "timeout" in outputs[2]


def test_only_one_headless_process_can_resume_a_session(workspace):
    entered, release = threading.Event(), threading.Event()

    def held_reply(_request):
        entered.set()
        release.wait(timeout=45)
        return {"content": "holder finished"}

    provider = FakeChat([{"content": "session created"}, held_reply, {"content": "resumed after release"}])
    try:
        seed = run_cli(workspace, *new_session_args(provider), "-p", "Create a session", "--json")
        assert seed.returncode == 0, seed.stderr
        session_id = Path(json.loads(seed.stdout.splitlines()[-1])["session"]).name
        with subprocess.Popen([*CLI, "--resume", session_id, "-p", "Hold the session"], cwd=workspace,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as holder:
            try:
                assert entered.wait(timeout=15), "the first resume did not reach the provider"
                contender = run_cli(workspace, "--resume", session_id, "-p", "Contend for the session")
                assert contender.returncode != 0
                assert len(provider.requests) == 2, "the second process reached the provider"
            finally:
                release.set()
                try:
                    stdout, stderr = holder.communicate(timeout=15)
                except subprocess.TimeoutExpired:
                    holder.kill()
                    holder.communicate()
                    raise
            assert holder.returncode == 0, stderr
            assert stdout.strip() == "holder finished"
        resumed = run_cli(workspace, "--resume", session_id, "-p", "Resume the released session")
        assert resumed.returncode == 0, resumed.stderr
        assert resumed.stdout.strip() == "resumed after release"
    finally:
        provider.close()


def test_headless_resume_hooks_use_the_saved_workdir(workspace):
    (workspace / "hook source.txt").write_text("saved workspace", encoding="utf-8")
    provider = FakeChat([{"content": "created"}, {"content": "resumed"}])
    try:
        seed = run_cli(workspace, *new_session_args(provider), "-p", "Create a session", "--json")
        assert seed.returncode == 0, seed.stderr
        session_id = Path(json.loads(seed.stdout.splitlines()[-1])["session"]).name
        session.save_setting("hooks", {
            "on_session_start": "Get-Content -LiteralPath 'hook source.txt' | Set-Content -LiteralPath 'hook copy.txt'",
        })
        resumed = run_cli(workspace.parent, "--resume", session_id, "-p", "Resume from another directory")
        assert resumed.returncode == 0, resumed.stderr
    finally:
        provider.close()
    assert (workspace / "hook copy.txt").read_text(encoding="utf-8").strip() == "saved workspace"
