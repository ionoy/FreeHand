import base64
import subprocess
import sys

import pytest

from freehand import hooks, session


pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows")


def test_powershell_hook_reads_utf8_event_and_prefers_stderr(tmp_path):
    session.save_setting("hooks", {"pre_bash": [
        "using namespace System.Text\n"
        "$event = [Console]::In.ReadToEnd() | ConvertFrom-Json; "
        "if ([Encoding]::UTF8.WebName -eq 'utf-8' -and $event.event -eq 'pre_bash' "
        "-and $event.extra.Length -eq 100000) { "
        "Write-Output 'stdout'; [Console]::Error.WriteLine($event.command); exit 7 }; exit 9",
    ]})

    command = "Écrire un café"
    reason = hooks.run_event("pre_bash", {"command": command, "extra": "x" * 100000}, cwd=tmp_path, blocking=True)

    assert reason == command


def test_powershell_hook_timeout_stops_a_child_with_inherited_output(tmp_path):
    child_script = (
        "$PID | Set-Content -LiteralPath 'child-pid.txt'; "
        "Start-Sleep -Seconds 10; Set-Content -LiteralPath 'finished.txt' -Value finished"
    )
    payload = base64.b64encode(child_script.encode("utf-16-le")).decode("ascii")
    session.save_setting("hooks", {"pre_bash": [{
        "command": f"& (Get-Process -Id $PID).Path -NoProfile -EncodedCommand '{payload}'",
        "timeout_s": 4,
    }]})
    pid_file = tmp_path / "child-pid.txt"

    try:
        reason = hooks.run_event("pre_bash", {"command": "ignored"}, cwd=tmp_path, blocking=True)
        assert reason == "hook timed out after 4s"
        assert pid_file.exists()
        assert not (tmp_path / "finished.txt").exists()
    finally:
        if pid_file.exists():
            pid = int(pid_file.read_text(encoding="ascii").strip())
            remaining_child = subprocess.run(
                ["pwsh", "-NoProfile", "-Command",
                 f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) "
                 f"{{ Stop-Process -Id {pid} -Force; exit 1 }}"],
                capture_output=True, timeout=10,
            )
            assert remaining_child.returncode == 0
