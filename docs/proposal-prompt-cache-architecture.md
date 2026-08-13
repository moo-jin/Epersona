# 프롬프트 캐시 아키텍처 기획안

> 작성일: 2026-08-09 · 대상: `app/services/openai_client.py`, `app/core/comparator.py`,
> `app/core/controller.py`
> 목적: **시스템 프롬프트와 공유 컨텍스트를 캐시 프리픽스에 고정**하고, 버전이 바뀔 때만
> 의도적으로 무효화한다. 캐시를 새로 도입하는 게 아니라 **이미 자동으로 작동하는 캐시를
> 우리가 스스로 깨고 있는 것을 멈추는** 작업이다.
>
> 모든 수치는 `outputs/last_result.json`의 실제 실행을 재생해 o200k_base로 측정했고,
> 별도 검증 에이전트가 재측정해 교차 확인했다.

---

## 1. 배경 — 프리픽스 캐싱과 우리 페이로드

프롬프트 캐싱은 **프리픽스 매칭**이다. 요청 맨 앞부터 이전 요청과 처음 달라지는 바이트까지만
캐시되고, 그 뒤는 전부 새 입력으로 계산된다. OpenAI는 이걸 자동으로 해주므로 별도 API를
붙일 필요가 없다. 문제는 **우리 페이로드가 캐시 가능한 구간을 스스로 잘라먹고 있다**는 점이다.

라운드 에이전트 요청의 구조 (`openai_client.py:1120-1139`):

```
[JSON 스키마 592토큰] + [시스템 프롬프트 1,355토큰] + [유저 JSON]
                                                        ↑
                            두 번째 키 round_number에서 프리픽스가 끊긴다
```

현재 캐시되는 프리픽스는 **약 1,944토큰**이고, 유저 JSON 시작 38자 지점에서 죽는다.

---

## 2. 설계 원칙 — 공유 범위가 넓은 것부터

프리픽스 캐싱에서 필드 순서를 정하는 기준은 "고정이냐 변동이냐"가 아니라 **몇 개의 요청이
이 내용을 공유하느냐**다. 넓게 공유되는 것일수록 앞에 와야 한다.

라운드 에이전트 콜에는 네 개의 공유 계층이 있다 (6액터 × 3라운드 = 18콜 기준):

| 계층 | 내용 | 공유 범위 |
|---|---|---|
| 1 | 스키마, 시스템 프롬프트, `event`, `output_language`, `interaction_graph_nodes` | **18콜 전부** |
| 2 | `observable_history`, `round_number` | 같은 라운드 6콜 |
| 3 | `you_are`, `your_briefing` | 같은 액터 3콜 |
| 4 | `your_previous_moves`, 인박스 2종 | 해당 콜 1개 |

**핵심**: 지금 `you_are`(3계층)가 맨 앞에 있어서, 그 뒤의 1·2계층 내용이 전부 캐시 밖으로
밀려나 있다. 특히 `interaction_graph_nodes`는 **모든 액터의 모든 라운드에서 바이트 단위로
동일한데 페이로드 마지막 키**다.

---

## 3. 변경 항목

### 3-1. 페이로드 키를 공유 범위 순으로 재배치 ★ 최대 효과

정보량·필드·값은 그대로 두고 **삽입 순서만** 바꾼다.

```python
user_payload = {
    # 1계층 — 모든 액터·모든 라운드 공유
    "event": event,
    "output_language": self._language_instruction(language),
    "interaction_graph_nodes": graph_nodes,
    # 2계층 — 이 라운드의 모든 액터 공유
    "round_number": round_number,
    "observable_history": observable_history,
    # 3계층 — 이 액터의 모든 라운드 공유
    "you_are": actor,
    "your_briefing": actor_briefing,
    # 4계층 — 이 콜 전용
    "your_previous_moves": your_previous_moves or [],
    "messages_addressed_to_you": messages_addressed_to_you or [],
    "moves_that_targeted_you": moves_that_targeted_you or [],
}
```

**실측 효과** (6액터 × 3라운드, 총 97,845 프롬프트 토큰):

- 캐시 프리픽스: 1,362토큰 → 2,666토큰 (128토큰 반올림 후 **1,280 → 2,560**)
- 콜당 **+1,280토큰**이 정가에서 캐시가로 이동
- 라운드 단계 전체(에이전트 18콜 + 레퍼리 콜 = 109,371토큰) 기준 **14.0%**
- 실제 병렬 설정(`WORKERS=3`)에서 캐시 히트 총량 **35,712토큰 / 36.4%**

> `observable_history`를 `you_are` 앞에 두는 것이 이 배치의 요점이다. 이 필드는 라운드마다
> 바뀌지만 **한 라운드 안에서는 6명 전원에게 바이트 동일**하고, 3라운드 기준 4,207토큰으로
> briefing보다 크다. 뒤로 밀면 같은 텍스트를 6번 정가로 낸다(라운드 3에서 25,242토큰).

**부수 효과 — 신뢰성 확보**: OpenAI 문서상 gpt-5.5 이하 모델의 최소 캐시 길이는
**1,024~2,048토큰으로 모델마다 다르다.** 현재 프리픽스 1,944토큰은 이 불확실 구간 안에 있어
캐시가 일관되게 걸린다는 보장이 없다. 재배치하면 프리픽스가 2,560토큰 이상으로 올라가
구간을 확실히 벗어난다. **이것만으로도 재배치를 할 이유가 된다.**

### 3-2. 시스템 프롬프트에서 액터 이름 제거 — 효과는 작다

`AGENT_ROUND_SYSTEM_INSTRUCTION_TEMPLATE`(6,199자 / 1,355토큰)의 `{actor}`가 **문자 인덱스
8**에 있어(`openai_client.py:239`, `:1138`), 액터 간 공유 프리픽스가 8자(2토큰)뿐이다.

다만 **처음 생각한 것보다 효과가 훨씬 작다.** 이 시스템 메시지는 `actor`에만 의존하고 라운드에는
의존하지 않으므로, **같은 액터의 2라운드 이후는 이미 오늘도 캐시에 걸린다.** 진짜 낭비는
라운드 1의 N개 콜(액터 수만큼)뿐이다.

```
현재:  액터별 프리픽스 N개 × 각 R회 재사용
수정:  공유 프리픽스 1개 × N×R회 재사용
차이:  (N-1) × 1,944토큰 ≈ 17,496토큰/실행
       gpt-5.4-mini 기준 절감 ≈ 실행당 $0.012
```

**실행당 1센트 수준이다.** 해두면 좋지만 3-1의 1/6 규모이고, 프롬프트 계약 변경이라 기존
라운드 캐시를 한 번 무효화하는 비용이 따른다. **3-1 이후에, 별도 판단으로 진행한다.**

### 3-3. `prompt_cache_key` + `prompt_cache_retention` 켜기

지금 코드는 캐시 관련 파라미터를 **하나도 설정하지 않는다** (`prompt_cache_key`,
`prompt_cache_retention`, `store`, `previous_response_id` 전부 0회 등장).

```python
request_payload = {
    "model": model,
    "input": messages,
    "text": {...},
    "prompt_cache_key": f"epersona:{schema_name}:{prompt_version}",
    "prompt_cache_retention": "24h",
}
```

- **`prompt_cache_retention="24h"`**: 기본 보존 기간(수 분)을 24시간으로. 캐시 쓰기가
  무료이므로 켜지 않을 이유가 없다. 모델별 지원이 다르므로 400 발생 시 파라미터를 빼고
  재시도하는 폴백을 둔다.
- **`prompt_cache_key`**: 라우팅 힌트. 다만 우리 경우 프리픽스 맨 앞이 **JSON 스키마
  592토큰**이고 이게 모든 액터·라운드에 동일하므로, 라우팅 해시는 이미 같은 곳을 가리킨다.
  **효과는 제한적이고, 버전 문자열을 키에 넣어 의도적 무효화를 명시하는 용도가 더 크다.**

### 3-4. 프롬프트 버전 고정 — "업데이트될 때만 깨진다"를 보장

- 시스템 프롬프트 상수 옆에 `AGENT_ROUND_PROMPT_VERSION = "v10"`을 두고 본문 수정 시 함께 올린다.
- 이 버전 문자열은 **디스크 캐시 키와 `prompt_cache_key`에만 넣고 프롬프트 본문에는 넣지 않는다.**
  본문에 넣으면 버전 문자열이 프리픽스를 바꾼다.
- 시스템 프롬프트에 날짜·UUID·실행 ID를 **절대 넣지 않는다.** 현재는 깨끗하다 — 20개 프롬프트
  상수 중 보간이 있는 것은 `{actor}` 하나뿐. 이 상태를 회귀 테스트로 잠근다.

```python
# tests/test_prompt_cache_stability.py (신규)
def test_system_prompts_have_no_per_call_interpolation():
    for name, text in iter_system_prompt_constants():
        assert not re.search(r"\{[a-z_]+\}", text), f"{name}에 보간 자리표시자"

def test_agent_round_payload_shares_widest_first():
    keys = list(build_agent_round_payload(...).keys())
    assert keys.index("interaction_graph_nodes") < keys.index("observable_history")
    assert keys.index("observable_history") < keys.index("you_are")
    assert keys.index("you_are") < keys.index("your_previous_moves")
```

### 3-5. 캐시 계측 — 추측 대신 측정

**코드베이스 어디에도 토큰 사용량 계측이 없다** (`cached_tokens` 0회 등장). 위 변경들의 효과를
확인할 방법이 지금은 존재하지 않는다.

```
[API] agent_round_move  cached=2,560 / fresh=4,038 tok  (hit 38.8%)
```

누적치를 실행 요약에 표시한다. **히트율이 0으로 떨어지면 어딘가에서 프리픽스가 깨졌다는
뜻이므로, 이 계측 자체가 회귀 감지기다.**

---

## 4. 함께 발견된 별건 — TTL 설정 4개가 실행 경로에서 무시되고 있다

이번 조사 중 발견한 **실제 결함**이다. 프롬프트 캐시와는 별개지만 같은 영역이라 함께 적는다.

`_cache_sections()`(`app/utils/file_utils.py:148`)는 네 개의 전용 TTL을 매핑한다:

```python
"multi_company_comparison": (..., "COMPARISON_TTL_HOURS", 24),
"interaction_graph":        (..., "INTERACTION_GRAPH_TTL_HOURS", 24),
"round_simulation":         (..., "ROUND_SIMULATION_TTL_HOURS", 24),
"scenario_branches":        (..., "SCENARIO_BRANCH_TTL_HOURS", 24),
```

그런데 이 값을 읽는 `cache_ttl_hours()`(`file_utils.py:165`)의 호출처는 **`cache_probe.py:52`와
`file_utils.py:223` 두 곳, 즉 조회·리포트 경로뿐**이다. 실제 실행 경로는 전부
`self.cache_ttl_hours`(= `CACHE_TTL_HOURS`)를 쓴다:

```python
controller.py:991   read_cache(comparison_cache_path,  ..., self.cache_ttl_hours)
controller.py:1023  read_cache(interaction_cache_path, ..., self.cache_ttl_hours)
controller.py:1079  read_cache(round_cache_path,       ..., self.cache_ttl_hours)
controller.py:1112  read_cache(scenario_cache_path,    ..., self.cache_ttl_hours)
```

**결과**: `.env`에 `ROUND_SIMULATION_TTL_HOURS=168`을 넣으면 **Cache 탭은 "168시간 후 만료"로
표시하는데 실행 경로는 24시간 만에 만료로 판정**해 라운드 콜 수십 개를 다시 발사한다. README
10장이 이 네 값을 동작하는 것처럼 문서화하고 있어서 더 나쁘다.

수정은 `controller.py`의 네 줄을 `cache_ttl_hours("round_simulation")` 식으로 바꾸는 것이다.
**이 수정 하나가 프롬프트 캐시 작업 전체보다 비용 절감 효과가 클 수 있다** — 라운드 캐시
TTL을 늘리면 콜이 아예 안 나가기 때문이다.

---

## 5. 이 작업의 수혜 범위 — 정직하게

**웜 실행에서는 효과가 0이다.** `controller.py:1077-1097`이 멀티 에이전트 라운드 단계
전체(표준 프리셋 35콜)를 `round_simulation` 캐시 항목 **하나**로 감싼다. 캐시가 살아 있으면
라운드 콜은 애초에 일어나지 않는다.

수혜자는 셋이다:

1. **콜드 실행** — 처음 보는 이벤트·기업 조합
2. **`Bypass cache` 실행** — 사용자가 새 결과를 강제할 때
3. **TTL 만료 후 첫 실행** — 24시간마다 반드시 발생

> 초기 가설이었던 "매크로 컨텍스트 만료가 해시 체인을 타고 하류를 무효화한다"는 **틀렸다.**
> 라운드 캐시는 `controller.py:1079`에서 `CACHE_TTL_HOURS`로 **직접 만료**한다. 캐스케이드가
> 아니라 그냥 자기 TTL이 끝나는 것이고, 둘 다 24시간이라 관측상 구별되지 않았다. 4장의
> TTL 배선 수정이 이 지점을 직접 건드린다.

그리고 **역검증 하네스는 정의상 전부 콜드 실행**이므로 효과가 100% 나온다.

---

## 6. 병렬 실행과의 상호작용

캐시 항목은 첫 응답이 나오기 시작해야 읽을 수 있다. `ROUND_SIM_PARALLEL_WORKERS=3`으로 액터
호출이 동시에 나가므로, 한 배치 안의 3개는 서로의 캐시를 못 읽는다.

실측 반영 결과: 직렬이면 39,040토큰(39.8%), **실제 3워커 병렬에서는 35,712토큰(36.4%)**.
차이는 3.4%p로, 워밍업 로직을 넣을 만큼 크지 않다. **감수한다.**

---

## 7. 실행 순서

| 단계 | 작업 | 규모 | 근거 |
|---|---|---|---|
| 1 | 캐시 계측 (3-5) | 반나절 | 계측이 없으면 나머지 효과를 확인할 수 없다 |
| 2 | TTL 배선 수정 (4장) | 1시간 | 실제 결함. 효과가 가장 클 수 있다 |
| 3 | `retention="24h"` + `prompt_cache_key` (3-3) | 30분 | 위험 없음, 쓰기 비용 없음 |
| 4 | 페이로드 키 재배치 (3-1) | 반나절 | 프롬프트 캐시 작업의 본체 (+14%p) |
| 5 | 버전 고정 + 회귀 테스트 (3-4) | 반나절 | 4를 잠근다 |
| 6 | 시스템 프롬프트 `{actor}` 제거 (3-2) | 반나절 | 실행당 1센트. 별도 판단 |
| — | 프로바이더 전환 | **불필요** | 8장 |

---

## 8. 프로바이더 비교 — 옮길 이유가 없다

| | OpenAI (현재) | Anthropic |
|---|---|---|
| 캐시 읽기 단가 | 기본 입력의 **0.1배 (90% 할인)** | 약 0.1배 |
| 캐시 쓰기 단가 | **무료** | 1.25배(5분) / 2배(1시간) |
| 손익분기 | **없음 — 2회째부터 순이득** | 5분 TTL 2회, 1시간 TTL 3회 |
| 보존 기간 | **`prompt_cache_retention="24h"`** | 5분 기본 / 1시간 옵션 |
| 최소 캐시 길이 | 1,024~2,048 (모델별로 다름) | 512~4,096 (모델별) |

```
gpt-5.4-mini   입력 $0.75  /  캐시 입력 $0.075  /  출력 $4.50   (per 1M)
gpt-5.5        입력 $5.00  /  캐시 입력 $0.50   /  출력 $30.00
```

OpenAI 쪽이 **쓰기 무료 + 24시간 보존**으로 이 워크로드에 더 유리하다. Anthropic의 1시간
TTL이 이점이라고 본 초기 판단은 틀렸다.

> 참고: `prompt_cache_breakpoint`, `prompt_cache_options.ttl` 같은 명시적 제어는 **gpt-5.6
> 이상 전용**이다. 우리 모델(5.4-mini / 5.5)에서 쓸 수 있는 레버는 자동 프리픽스 캐싱 +
> `prompt_cache_key` + `prompt_cache_retention` 세 가지다.

**단, 역검증 하네스는 예외 검토 대상.** 과거 사건을 오프라인으로 돌리는 작업은 지연 시간
요구가 없으므로 **Batch API(50% 할인)** 가 맞는다. 대화형 실행과 평가 실행의 경로를 분리하는
것은 합리적이다.

---

## 9. 검증

- **정합성**: 키 순서만 바꾸므로 모델 입력 정보는 동일. `payload_hash`는 `sort_keys=True`이고
  `user_payload`는 애초에 해시되지 않으므로 **기존 디스크 캐시는 무효화되지 않는다.**
  (3-2만 예외 — 프롬프트 계약 변경이므로 라운드 캐시 1회 무효화)
- **효과**: 동일 이벤트를 `Bypass cache`로 2회 연속 실행 → 계측 로그의 캐시 히트율 비교.
- **회귀**: `test_prompt_cache_stability.py`가 보간과 키 순서를 잠근다.

---

## 10. 리스크

| 리스크 | 완화 |
|---|---|
| 토큰 경계가 모델 토크나이저에 따라 달라짐 | 재배치 후 프리픽스가 2,560토큰 근처인 액터가 3명 있어 ±2% 편차로 128토큰 구간이 흔들릴 수 있다. 문자 단위 측정은 정확하나 토큰 바닥은 실측 필요 — 3-5 계측으로 확인 |
| `prompt_cache_retention` 모델별 미지원 | 400 시 파라미터 제거 후 재시도 폴백 |
| 웜 실행에서 효과 0 | 5장에 범위를 명시. TTL 배선 수정(4장)이 이 구간을 직접 개선 |
| `{actor}` 제거로 액터 자각이 흐려짐 | `you_are`가 3계층 첫 키로 유지됨. 라운드 행동 품질(지목률·Jaccard) A/B로 확인 |

---

## 11. 한 줄 요약

**페이로드를 "많이 공유되는 것부터" 순서로 바꾸고, 24시간 보존을 켜고, 죽어 있는 TTL 배선을
고친다. 그리고 캐시가 실제로 먹었는지 로그로 본다.**

별도 캐시 API를 붙이는 작업도, 프로바이더를 옮기는 작업도 아니다.
