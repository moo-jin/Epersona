import json

from app.core.result_digest import build_result_digest, describe_focus


def sample_payload():
    return {
        "result_type": "multi_company_comparison",
        "comparison": {
            "event_summary": "HBM 공급 부족이 심해졌다.",
            "executive_answer": "메모리 공급사가 유리하다.",
            "companies": [
                {
                    "company": "SK hynix",
                    "main_advantage": "HBM 기술 리더십",
                    "main_vulnerability": "증설 리드타임",
                    "bargaining_power": "high",
                }
            ],
            "likely_tensions": ["가격 협상 결렬 가능성"],
            "potential_coalitions": ["NVIDIA-SK hynix 장기계약"],
            "unknowns": ["증설 속도"],
        },
        "round_simulation": {
            "event_summary": "HBM 공급 부족이 심해졌다.",
            "headline": "공급을 잠근 쪽이 이겼다.",
            "final_market_state": "공급자 우위로 마무리.",
            "winners": ["SK hynix"],
            "losers_or_pressured_parties": ["AMD"],
            "unknowns": ["HBM4 전환 속도"],
            "actor_outlooks": [
                {
                    "actor": "SK hynix",
                    "direction": "strong_up",
                    "conviction": "high",
                    "horizon": "3-6 months",
                    "rationale": "예약 물량을 먼저 잠갔다.",
                }
            ],
            "rounds": [
                {
                    "round_number": 1,
                    "title": "첫 충격",
                    "actions": [
                        {
                            "actor": "SK hynix",
                            "action": "HBM 물량을 장기계약으로 고정한다.",
                            "rationale": "비공개 근거",
                            "public_messages": [{"to": "NVIDIA", "message": "예약금이 필요합니다."}],
                        }
                    ],
                    "market_effects": [{"description": "현물가가 올랐다."}],
                    "updated_bottlenecks": ["HBM 캐파"],
                }
            ],
        },
        "interaction_graph": {
            "nodes": [
                {"id": "sk", "label": "SK hynix", "node_type": "company"},
                {"id": "hbm", "label": "HBM 캐파", "node_type": "resource"},
            ],
            "bottleneck_nodes": ["HBM 캐파"],
            "leverage_shifts": ["협상력이 메모리 공급사로 이동"],
        },
        "scenario_branches": {
            "base_case": {
                "name": "기준",
                "headline": "공급 부족이 이어진다.",
                "probability": "high",
                "trigger_conditions": ["증설 지연"],
            },
            "key_signposts": ["월별 현물가"],
        },
    }


def test_digest_carries_the_narrative_not_the_raw_bundle():
    digest = build_result_digest(sample_payload())
    # The story the user asks about must be present...
    for expected in [
        "HBM 공급 부족",
        "SK hynix",
        "강한 상승",
        "라운드 1",
        "HBM 물량을 장기계약으로 고정",
        "NVIDIA",
        "협상력이 메모리 공급사로 이동",
        "기준 경로",
        "월별 현물가",
    ]:
        assert expected in digest, expected
    # ...while private reasoning stays out of it.
    assert "비공개 근거" not in digest


def test_digest_stays_a_small_fraction_of_the_payload():
    payload = sample_payload()
    # Simulate the heavy research bundles a real run carries.
    payload["company_results"] = [
        {"context_bundle": {"evidence": ["x" * 400] * 20}, "markdown_report": "y" * 8000}
        for _ in range(4)
    ]
    digest = build_result_digest(payload)
    full = json.dumps(payload, ensure_ascii=False)
    assert len(digest) < len(full) * 0.25
    assert "context_bundle" not in digest


def test_digest_survives_partial_and_empty_results():
    assert build_result_digest({}) == ""
    assert build_result_digest(None) == ""
    single = {"simulation": {"event_summary": "단일 기업 실행", "executive_answer": "요약"}}
    digest = build_result_digest(single)
    assert "단일 기업 실행" in digest
    # A result with no rounds must not raise or emit empty section headers.
    assert "## 라운드 전개" not in digest


def test_focus_note_mentions_only_what_is_set():
    note = describe_focus({"selected_node": "SK hynix", "round_number": 3, "tab": "interactions"})
    assert "SK hynix" in note and "라운드 3" in note and "가치사슬" in note
    assert describe_focus({}) == ""
    assert describe_focus(None) == ""
    assert "노드" not in describe_focus({"tab": "overview"})


class _FakeClient:
    def __init__(self):
        self.seen = {}

    def answer_question(self, question, digest, history=None, focus_note="", language="default", **kwargs):
        from app.core.schemas import AnalystAnswer

        self.seen = {
            "question": question,
            "digest": digest,
            "history": history,
            "focus_note": focus_note,
        }
        return AnalystAnswer(answer="근거에 따르면 그렇습니다.", citations=["라운드 1 · SK hynix"])


def test_chat_endpoint_assembles_digest_focus_and_history(monkeypatch, tmp_path):
    import app.web_server as web_server

    fake = _FakeClient()
    monkeypatch.setattr(
        web_server, "AppController", lambda *a, **k: type("C", (), {"openai_client": fake})()
    )
    monkeypatch.setattr(
        web_server, "load_last_result", lambda: {"payload": sample_payload()}
    )

    result = web_server.answer_about_last_result(
        {
            "question": "왜 강한 상승인가요?",
            "focus": {"selected_node": "SK hynix", "round_number": 1},
            "history": [{"role": "user", "content": "이전 질문"}, "not-a-dict"],
        }
    )

    assert result["answer"] == "근거에 따르면 그렇습니다."
    assert result["digest_chars"] > 0
    # The model gets the narrative, the user's focus, and only well-formed history.
    assert "SK hynix" in fake.seen["digest"] and "라운드 1" in fake.seen["digest"]
    assert "SK hynix" in fake.seen["focus_note"]
    assert fake.seen["history"] == [{"role": "user", "content": "이전 질문"}]


def test_chat_endpoint_rejects_empty_question_and_missing_result(monkeypatch):
    import pytest

    import app.web_server as web_server

    monkeypatch.setattr(web_server, "load_last_result", lambda: None)
    with pytest.raises(ValueError):
        web_server.answer_about_last_result({"question": "  "})
    with pytest.raises(ValueError):
        web_server.answer_about_last_result({"question": "무엇이든"})
