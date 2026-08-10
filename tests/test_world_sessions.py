import pytest

from app.utils import world_sessions


@pytest.fixture
def sessions_dir(tmp_path, monkeypatch):
    directory = tmp_path / "sessions"
    monkeypatch.setattr(world_sessions, "SESSIONS_DIR", directory)
    return directory


def test_delete_session_removes_world_and_timesteps(sessions_dir):
    meta = world_sessions.create_session("사라질 세계")
    world_sessions.add_timestep(
        session_id=meta["id"],
        event="HBM 공급 부족",
        summary="요약",
        world_state="상태",
        result_payload={"result_type": "multi_company_comparison"},
        parent_index=None,
    )
    assert (sessions_dir / meta["id"]).is_dir()
    assert world_sessions.get_timestep_payload(meta["id"], 0) is not None

    assert world_sessions.delete_session(meta["id"]) is True
    assert not (sessions_dir / meta["id"]).exists()
    assert all(item["id"] != meta["id"] for item in world_sessions.list_sessions())


def test_delete_session_is_idempotent_and_scoped(sessions_dir):
    meta = world_sessions.create_session("한 세계")
    assert world_sessions.delete_session(meta["id"]) is True
    # Deleting again is a miss, not a crash.
    assert world_sessions.delete_session(meta["id"]) is False
    assert world_sessions.delete_session("never-existed") is False
    # A crafted id must not reach outside the sessions directory.
    with pytest.raises(ValueError):
        world_sessions.delete_session("../../secrets")


def test_delete_leaves_other_worlds_intact(sessions_dir):
    keep = world_sessions.create_session("남을 세계")
    drop = world_sessions.create_session("지울 세계")
    world_sessions.add_timestep(
        session_id=keep["id"],
        event="이벤트",
        summary="요약",
        world_state="상태",
        result_payload={"result_type": "x"},
        parent_index=None,
    )

    world_sessions.delete_session(drop["id"])

    remaining = {item["id"] for item in world_sessions.list_sessions()}
    assert remaining == {keep["id"]}
    assert world_sessions.get_timestep_payload(keep["id"], 0) is not None
