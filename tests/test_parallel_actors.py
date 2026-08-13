"""_run_actor_jobs: ordering, real parallelism, error and cancel semantics."""
from __future__ import annotations

import threading
import time

import pytest

from app.core.controller import AppController
from app.utils.errors import SimulationCancelledError


def make_controller() -> AppController:
    # _run_actor_jobs touches no controller state; skip heavyweight __init__.
    return AppController.__new__(AppController)


def noop(_message: str) -> None:
    return None


def test_results_keep_submission_order(monkeypatch):
    monkeypatch.setenv("EPERSONA_COMPANY_PARALLELISM", "4")
    controller = make_controller()

    def job(delay: float, value: str):
        def run(**_kwargs):
            time.sleep(delay)
            return value
        return run

    # Earlier jobs finish LAST; order must still be submission order.
    jobs = [("job: a", job(0.15, "a")), ("job: b", job(0.05, "b")), ("job: c", job(0.0, "c"))]
    results = controller._run_actor_jobs(
        jobs, status=noop, check_cancel=noop,
        status_callback=None, monitor_callback=None, stream_api_output=False,
    )
    assert results == ["a", "b", "c"]


def test_jobs_actually_overlap(monkeypatch):
    monkeypatch.setenv("EPERSONA_COMPANY_PARALLELISM", "4")
    controller = make_controller()

    def sleeper(**_kwargs):
        time.sleep(0.2)
        return "ok"

    jobs = [(f"job: {index}", sleeper) for index in range(4)]
    started = time.perf_counter()
    controller._run_actor_jobs(
        jobs, status=noop, check_cancel=noop,
        status_callback=None, monitor_callback=None, stream_api_output=False,
    )
    elapsed = time.perf_counter() - started
    assert elapsed < 0.6, f"4x0.2s jobs took {elapsed:.2f}s; they did not run in parallel"


def test_sequential_path_passes_callbacks_through(monkeypatch):
    monkeypatch.setenv("EPERSONA_COMPANY_PARALLELISM", "1")
    controller = make_controller()
    seen: list[dict] = []

    def job(**kwargs):
        seen.append(kwargs)
        return "ok"

    def my_status(_message: str) -> None:
        return None

    controller._run_actor_jobs(
        [("job: solo", job)], status=noop, check_cancel=noop,
        status_callback=my_status, monitor_callback=my_status, stream_api_output=True,
    )
    assert seen[0]["status_callback"] is my_status
    assert seen[0]["stream_api_output"] is True


def test_parallel_path_silences_per_job_streams(monkeypatch):
    monkeypatch.setenv("EPERSONA_COMPANY_PARALLELISM", "3")
    controller = make_controller()
    seen: list[dict] = []
    lock = threading.Lock()

    def job(**kwargs):
        with lock:
            seen.append(kwargs)
        return "ok"

    controller._run_actor_jobs(
        [("job: a", job), ("job: b", job)], status=noop, check_cancel=noop,
        status_callback=noop, monitor_callback=noop, stream_api_output=True,
    )
    assert all(entry["status_callback"] is None for entry in seen)
    assert all(entry["stream_api_output"] is False for entry in seen)


def test_first_real_error_wins_over_cancellations(monkeypatch):
    monkeypatch.setenv("EPERSONA_COMPANY_PARALLELISM", "4")
    controller = make_controller()

    def cancelled(**_kwargs):
        raise SimulationCancelledError("stopped")

    def broken(**_kwargs):
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        controller._run_actor_jobs(
            [("job: a", cancelled), ("job: b", broken)], status=noop, check_cancel=noop,
            status_callback=None, monitor_callback=None, stream_api_output=False,
        )


def test_pure_cancellation_reraises_cancel(monkeypatch):
    monkeypatch.setenv("EPERSONA_COMPANY_PARALLELISM", "4")
    controller = make_controller()

    def cancelled(**_kwargs):
        raise SimulationCancelledError("stopped")

    with pytest.raises(SimulationCancelledError):
        controller._run_actor_jobs(
            [("job: a", cancelled), ("job: b", cancelled)], status=noop, check_cancel=noop,
            status_callback=None, monitor_callback=None, stream_api_output=False,
        )
