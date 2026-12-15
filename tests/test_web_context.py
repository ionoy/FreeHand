"""Context samples are read by time, with the window that applied at each step."""
from __future__ import annotations

import test_web_e2e as e2e
import test_workbench as wb
from test_web_workbench import start

chrome_page = e2e.chrome_page
client = wb.client


def test_read_context_by_time_and_step_through_live_samples(client, chrome_page):
    sid = wb.create(client)
    ctl = client.hub.controller(sid)
    agent = ctl.agent
    agent.cfg["context_window"] = 100000
    agent.journal("model_call", ts=100, input_tokens=50000)
    agent.journal("model_call", ts=110, input_tokens=80000)
    agent.journal("model_call", ts=115, input_tokens=60000, purpose="compaction")
    agent.journal("compaction_failed", ts=120, error="cancelled")
    agent.journal("compaction", ts=125, tokens_before=80000, estimated_tokens_after=20000)
    agent.cfg["context_window"] = 200000
    agent.journal("model_call", ts=200, input_tokens=30000)
    ctl.mine()
    page = chrome_page
    start(page, client, sid)
    page.wait_for("view.stream?.readyState === EventSource.OPEN")
    graph = "$('context-graph')"
    value = f"{graph}.getAttribute('aria-valuetext')"

    def read(fraction):
        x, y = page.eval(f"(() => {{ const r = {graph}.getBoundingClientRect(); "
                         f"return [r.left + r.width * {fraction}, r.top + r.height / 2]; }})()")
        page.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        return page.eval(value)

    assert "50%" in read(0)
    assert "80%" in read(0.20)
    assert "20%" in read(0.50)
    assert "15%" in read(0.99)
    agent.journal("model_call", ts=300, input_tokens=50000)
    ctl.mine()
    page.wait_for(f"{graph}.getAttribute('aria-valuemax') === '4'")
    assert "25%" in read(0.98)
    page.eval(f"{graph}.focus()")
    page.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "ArrowLeft"})
    assert "15%" in page.eval(value)
    assert not page.exceptions
