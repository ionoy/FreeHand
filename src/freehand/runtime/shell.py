"""Launch the platform's command tool and stop its process tree."""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import BinaryIO, Callable, Iterator, NamedTuple

if os.name == "nt":
    if __package__:
        from . import winjob
    else:
        import winjob


TOOL_NAME = "powershell" if os.name == "nt" else "bash"


class CommandProcess(NamedTuple):
    process: subprocess.Popen
    stop: Callable[[], None]


def find_shell() -> str | None:
    if os.name == "nt":
        return shutil.which("pwsh")
    return shutil.which("bash") or shutil.which("sh")


def _powershell(bootstrap: str) -> list[str]:
    shell = shutil.which("pwsh")
    if shell is None:
        raise FileNotFoundError("PowerShell 7 (pwsh) was not found on PATH")
    return [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", bootstrap]


@contextlib.contextmanager
def command_process(command: str, *, cwd: str | None, stdout: BinaryIO, env: dict[str, str] | None = None,
                    stdin: BinaryIO | int = subprocess.DEVNULL,
                    stderr: BinaryIO | int = subprocess.STDOUT) -> Iterator[CommandProcess]:
    if os.name == "nt":
        with _windows_process(command, cwd=cwd, stdout=stdout, env=env, stdin=stdin, stderr=stderr) as process:
            yield process
        return

    p = subprocess.Popen([find_shell() or "bash", "-lc", command], cwd=cwd, stdout=stdout,
                         stderr=stderr, stdin=stdin, start_new_session=True, env=env)

    def stop() -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(p.pid, signal.SIGKILL)

    yield CommandProcess(p, stop)


@contextlib.contextmanager
def _windows_process(command: str, *, cwd: str | None, stdout: BinaryIO, env: dict[str, str] | None,
                     stdin: BinaryIO | int, stderr: BinaryIO | int) -> Iterator[CommandProcess]:
    with (tempfile.TemporaryDirectory(prefix="freehand-command-") as directory,
          winjob.job() as job, winjob.launch_gate() as (gate_name, release_gate)):
        script = Path(directory) / "command.ps1"
        script.write_text(
            command + "\nif ($?) { exit 0 }; if ($global:LASTEXITCODE) { exit $global:LASTEXITCODE }; exit 1\n",
            encoding="utf-8",
        )
        # Wait for job assignment before running user code, so even its first child is tracked.
        path = str(script).replace("'", "''")
        argv = _powershell(
            "try { "
            f"$gate = [Threading.Mutex]::OpenExisting('{gate_name}'); "
            "try { $null = $gate.WaitOne(); $gate.ReleaseMutex() } finally { $gate.Dispose() } "
            "} catch { exit 1 }; "
            "[Console]::InputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
            "$OutputEncoding = [Console]::OutputEncoding; $global:LASTEXITCODE = 0; "
            f"& ([ScriptBlock]::Create([IO.File]::ReadAllText('{path}')))"
        )
        p = subprocess.Popen(argv, cwd=cwd, stdout=stdout, stderr=stderr, stdin=stdin, env=env,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            try:
                winjob.assign(job, p)
            except OSError:
                if p.poll() is None:
                    raise
            else:
                release_gate()
            yield CommandProcess(p, lambda: winjob.terminate(job))
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
