"""Deployment-only config paths: host/port binding and the data-root override.

Both must default to today's local-dev behavior when their env vars are
unset, and both are one-line decisions that are easy to get subtly wrong
(bind the wrong interface, or point cache/outputs somewhere unintended).
"""
from __future__ import annotations

from app.utils import file_utils
from app.web_server import resolve_host_port


def test_host_port_defaults_to_local_dev_without_port_env():
    host, port = resolve_host_port({})
    assert (host, port) == ("127.0.0.1", 8765)


def test_host_port_binds_all_interfaces_when_paas_injects_port():
    host, port = resolve_host_port({"PORT": "3000"})
    assert (host, port) == ("0.0.0.0", 3000)


def test_host_port_explicit_override_wins_over_paas_default():
    host, port = resolve_host_port({"PORT": "3000", "EPERSONA_WEB_HOST": "127.0.0.1"})
    assert host == "127.0.0.1"


def test_data_root_defaults_to_project_root(monkeypatch):
    monkeypatch.delenv("EPERSONA_DATA_ROOT", raising=False)
    assert file_utils._data_root() == file_utils.PROJECT_ROOT


def test_data_root_honors_override(monkeypatch, tmp_path):
    monkeypatch.setenv("EPERSONA_DATA_ROOT", str(tmp_path))
    assert file_utils._data_root() == tmp_path


def test_demo_dir_stays_on_project_root_regardless_of_data_root():
    # DEMO_DIR ships with the code checkout, not the mounted volume — must
    # never move even if EPERSONA_DATA_ROOT points elsewhere.
    from app.core.demo_scenarios import DEMO_DIR

    assert DEMO_DIR == file_utils.PROJECT_ROOT / "demo_scenarios"
