"""Context samples are read by request, with the window that applied at each step."""
from __future__ import annotations

import test_web_e2e as e2e
import test_workbench as wb
from test_web_workbench import start

chrome_page = e2e.chrome_page
client = wb.client


def test_read_context_by_request_and_step_through_live_samples(client, chrome_page):
    sid = wb.create(client)
    ctl = client.hub.controller(sid)
    agent = ctl.agent
    agent.cfg["context_window"] = 100000
    agent.journal("model_call", ts=100, input_tokens=50000)
    agent.journal("model_call", ts=105, input_tokens=50000)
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

    def read(from_right):
        x, y = page.eval(f"(() => {{ const r = {graph}.getBoundingClientRect(); "
                         f"return [r.right - {from_right} - 0.5, r.top + r.height / 2]; }})()")
        page.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        return page.eval(value)

    assert "50%" in read(3)
    assert "80%" in read(2)
    assert "20%" in read(1)
    assert "15%" in read(0)
    agent.journal("model_call", ts=300, input_tokens=50000)
    ctl.mine()
    page.wait_for(f"{graph}.getAttribute('aria-valuemax') === '5'")
    assert "15%" in read(1)
    assert "25%" in read(0)
    page.eval(f"{graph}.focus()")
    page.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "ArrowLeft"})
    assert "15%" in page.eval(value)
    assert not page.exceptions


def test_context_keeps_recent_changes_and_continues_numbering(client, chrome_page):
    sid = wb.create(client)
    ctl = client.hub.controller(sid)
    ctl.agent.cfg["context_window"] = 100000
    for i in range(1, 456):
        ctl.agent.journal("model_call", ts=100, input_tokens=i * 100)
    ctl.mine()
    page = chrome_page
    start(page, client, sid)
    page.wait_for("view.stream?.readyState === EventSource.OPEN")
    graph = "$('context-graph')"
    page.eval(f"{graph}.focus()")

    def select(key):
        page.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": key})
        return page.eval(f"Number({graph}.getAttribute('aria-valuenow'))")

    assert select("Home") == 6
    assert select("ArrowLeft") == 6
    assert select("End") == 455
    ctl.agent.journal("model_call", ts=101, input_tokens=45500)
    ctl.agent.journal("model_call", ts=102, input_tokens=45600)
    ctl.mine()
    page.wait_for(f"{graph}.getAttribute('aria-valuemax') === '456'")
    assert select("ArrowRight") == 456
    assert select("Home") == 7
    assert select("End") == 456
    page.set_viewport(500, 760)
    page.wait_for(f"Number({graph}.getAttribute('aria-valuemin')) > 7")
    assert 7 < select("Home") < 456
    assert select("End") == 456
    page.set_viewport(1280, 860)
    page.wait_for(f"Number({graph}.getAttribute('aria-valuemin')) === 7")
    assert select("Home") == 7
    assert not page.exceptions
