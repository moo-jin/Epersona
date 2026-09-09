"""Access control for the exhibition deployment:

- run_password_error() is unset by default (local dev) — no gate.
- When EPERSONA_RUN_PASSWORD is set, /api/run and /api/run-stream must
  reject a missing/wrong access_password with 401 and never start a
  (billed) simulation; a correct password is not rejected by the gate.
- Every response carries an explicit frame-ancestors CSP so the exhibition
  site's iframe embed is allowed regardless of host/proxy defaults.
"""
from __future__ import annotations

import http.client
import json
import threading

import pytest

from app.web_server import ExclusiveThreadingHTTPServer, Handler, run_password_error


def test_password_gate_disabled_when_env_unset(monkeypatch):
    monkeypatch.delenv("EPERSONA_RUN_PASSWORD", raising=False)
    assert run_password_error({}) is None
    assert run_password_error({"access_password": "anything"}) is None


def test_password_gate_rejects_missing_or_wrong_password(monkeypatch):
    monkeypatch.setenv("EPERSONA_RUN_PASSWORD", "letmein")
    assert run_password_error({}) == "Incorrect access password."
    assert run_password_error({"access_password": "wrong"}) == "Incorrect access password."


def test_password_gate_accepts_correct_password(monkeypatch):
    monkeypatch.setenv("EPERSONA_RUN_PASSWORD", "letmein")
    assert run_password_error({"access_password": "letmein"}) is None


@pytest.fixture()
def live_server(monkeypatch):
    monkeypatch.setenv("EPERSONA_RUN_PASSWORD", "letmein")
    server = ExclusiveThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_run_stream_rejects_bad_password_without_starting_a_run(live_server):
    host, port = live_server
    conn = http.client.HTTPConnection(host, port, timeout=5)
    body = json.dumps({"event": "test event", "company_names": ["NVIDIA"], "access_password": "wrong"})
    conn.request("POST", "/api/run-stream", body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    resp.read()
    assert resp.status == 401
    conn.close()


def test_run_stream_rejects_example_api_key_before_starting_worker(live_server, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "your_api_key_here")
    host, port = live_server
    conn = http.client.HTTPConnection(host, port, timeout=5)
    body = json.dumps(
        {
            "event": "HBM shortage",
            "company_names": ["NVIDIA"],
            "access_password": "letmein",
        }
    )
    conn.request("POST", "/api/run-stream", body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    response_body = resp.read().decode("utf-8")

    assert resp.status == 503
    assert "your_api_key_here" not in response_body
    conn.close()


def test_run_rejects_missing_password(live_server):
    host, port = live_server
    conn = http.client.HTTPConnection(host, port, timeout=5)
    body = json.dumps({"event": "test event", "company_names": ["NVIDIA"]})
    conn.request("POST", "/api/run", body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    resp.read()
    assert resp.status == 401
    conn.close()


def test_chat_rejects_missing_password(live_server):
    # Q&A also calls the LLM, so it must be gated exactly like the run
    # endpoints — a public visitor asking free-form questions is the same
    # cost risk as a public visitor starting a run.
    host, port = live_server
    conn = http.client.HTTPConnection(host, port, timeout=5)
    body = json.dumps({"question": "why did SK hynix go up?"})
    conn.request("POST", "/api/chat", body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    resp.read()
    assert resp.status == 401
    conn.close()


def test_chat_password_check_runs_before_any_lookup(live_server):
    # A wrong password on /api/chat must 401 even with no prior result on
    # disk (no session, no last_result) — proves the gate runs first, not
    # after a "nothing to answer" failure that would coincidentally also
    # error out.
    host, port = live_server
    conn = http.client.HTTPConnection(host, port, timeout=5)
    body = json.dumps({"question": "why did SK hynix go up?", "access_password": "wrong"})
    conn.request("POST", "/api/chat", body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    resp.read()
    assert resp.status == 401
    conn.close()


def test_runtime_restore_rejects_missing_password(live_server):
    host, port = live_server
    conn = http.client.HTTPConnection(host, port, timeout=5)
    body = json.dumps({"cache_entries": [{"not": "trusted"}]})
    conn.request(
        "POST",
        "/api/admin/restore-runtime",
        body=body,
        headers={"Content-Type": "application/json"},
    )
    resp = conn.getresponse()
    resp.read()
    assert resp.status == 401
    conn.close()


def test_responses_allow_iframe_embedding(live_server):
    host, port = live_server
    conn = http.client.HTTPConnection(host, port, timeout=5)
    conn.request("GET", "/api/demos")
    resp = conn.getresponse()
    resp.read()
    assert resp.getheader("Content-Security-Policy") == "frame-ancestors *"
    conn.close()
