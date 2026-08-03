# 장애 보고서 — 시뮬레이션 응답 스키마 검증 실패

> 작성일: 2026-08-04 · 브랜치: `lhs_integration` (`e9c7c8d`) · 심각도: **중간**
> (실행 1회 중단, 데이터 손상 없음, 재실행으로 회복 가능)

---

## 1. 요약

실제 분석 실행 중 시뮬레이션 응답 생성 단계에서 실행이 중단되었다.
모델(`gpt-5.4-mini`)이 전략 항목 9개 전부에서 필수 필드 `confidence`를 누락했고,
Pydantic 스키마 검증이 이를 거부했으며, 1회 자동 재시도에서도 같은 누락이
반복되어 최종 실패로 올라왔다.

**버그가 아니라 설계상 알려진 약점이 확률적으로 발현된 것이다.**
스키마 강제를 OpenAI 서버가 아닌 "프롬프트 요청 + 사후 검증 + 재시도 1회"에
맡기고 있는데, 이 방어선이 소형 모델의 반복 실수에 뚫렸다.

---

## 2. 증상

```
Failed: OpenAI response failed validation: 9 validation errors for SimulationResponse
immediate_response.0.confidence   Field required [type=missing, ...]
immediate_response.1.confidence   Field required
immediate_response.2.confidence   Field required
medium_term_strategy.0.confidence Field required
medium_term_strategy.1.confidence Field required
medium_term_strategy.2.confidence Field required
long_term_strategy.0.confidence   Field required
long_term_strategy.1.confidence   Field required
long_term_strategy.2.confidence   Field required
```

- 누락된 것은 `confidence` **하나뿐** — `action`, `rationale`, `expected_effect`,
  `risk`는 9개 항목 모두 정상 생성됨 (에러의 `input_value`로 확인).
- 응답 내용상 HBM 배분/AMD 관련 시나리오의 시뮬레이션 단계였다.

---

## 3. 발생 지점

| 구성 요소 | 위치 | 역할 |
|---|---|---|
| 스키마 | `app/core/schemas.py:243` `StrategicAction` | `confidence: float = Field(..., ge=0.0, le=1.0)` — **필수** |
| 요청 | `app/services/openai_client.py:1561` `_structured_response` | Responses API에 JSON 스키마 첨부 |
| 검증 | `app/services/openai_client.py:1586-1588` | `normalize_schema_keys` → `coerce_enum_values` → `model_validate` |
| 재시도 | `app/services/openai_client.py:1593-1601` | 검증 실패 시 **1회만** 재시도 |
| 최종 실패 | `app/services/openai_client.py:1656` | `OpenAIServiceError` 발생 → 실행 중단 |

---

## 4. 근본 원인

### 4-1. 스키마가 서버에서 강제되지 않는다 (`strict: False`)

`app/services/openai_client.py:1564-1571`:

```python
"text": {
    "format": {
        "type": "json_schema",
        "name": schema_name,
        "schema": schema_model.model_json_schema(),
        "strict": False,   # ← 스키마가 '참고사항'이 됨
    }
},
```

`strict: True`였다면 OpenAI 서버가 필수 필드 존재를 **보장**하므로 이 실패는
원천적으로 불가능하다. 그러나 strict 모드는 "모든 필드가 required여야 한다"는
제약이 있는데, 이 프로젝트의 스키마는 기본값 있는 선택 필드(예:
`agreement_level`, `dissenting_views`, `market_position` 등)가 많아 strict
호환이 아니다. 그래서 `strict: False`로 두고 사후 검증에 의존하는 구조를 택했다.

### 4-2. 방어선에 '필드 누락' 보정이 없다

현재 raw 출력 보정 단계는 다음 두 가지뿐이다:

- `normalize_schema_keys` — 키 표기 정규화
- `coerce_enum_values` — enum 근사치 교정 (예: `"High"` → `"high"`)

**누락된 필수 필드를 채우거나 지적하는 보정은 없다.** enum 실수는 잡아도
"필드를 아예 안 씀"은 통과시켜 Pydantic까지 도달한다.

### 4-3. 재시도가 동일 조건 반복이다

검증 실패 시 재시도는 1회이며(`validation_retries`), **같은 프롬프트를 그대로
다시 보낸다.** 이전 응답에서 무엇이 잘못됐는지(confidence 누락)를 알려주지
않으므로, 모델이 같은 실수를 반복할 확률이 높다. 실제로 이번 건은 2회 연속
동일하게 누락했다.

### 4-4. 촉발 요인: 소형 모델

`DEFAULT_MODEL=gpt-5.4-mini`. 소형 모델은 긴 스키마(SimulationResponse는
필드 14개 + 중첩 3계층)에서 후반부 필드를 빠뜨리는 빈도가 높다.
`HIGH_QUALITY_MODEL=gpt-5.5`에서는 같은 실패가 드물다.

---

## 5. 영향 범위

- **직접 피해**: 해당 실행 1회 중단. 이미 생성된 컨텍스트(거시·행동·프로필·
  이벤트 조사)는 캐시에 남아 있어 재실행 시 재사용된다 — 낭비된 호출은
  시뮬레이션 단계 2회(원시도 + 재시도)뿐.
- **잠재 범위**: `_structured_response`를 쓰는 **모든 구조화 응답 경로**가 같은
  약점을 공유한다 — 컨텍스트 4종, 시뮬레이션, 비교, 그래프, 라운드(액터별 호출),
  시나리오 분기, 콘센서스 등. 특히 라운드 시뮬레이션은 호출 수가 많아
  (3기업 표준 깊이 기준 35회) 확률적 실패에 가장 많이 노출된다.
- **데이터 손상**: 없음. 검증 실패한 응답은 캐시에 기록되지 않는다.

---

## 6. 재발 조건

다음 조건이 겹칠수록 재발 확률이 올라간다:

1. `gpt-5.4-mini` 등 소형/저가 모델 사용 (Groq 등 호환 프로바이더 포함 —
   chat 스타일 경로는 `response_format` 자체를 거부당하면 프롬프트에만 의존)
2. 필드 수가 많고 중첩이 깊은 스키마 (SimulationResponse, RoundSimulation)
3. 긴 컨텍스트 (멀티 기업, 높은 실행 깊이)

---

## 7. 대응 방안

### 즉시 (운영 회피책)

| 방안 | 방법 | 비고 |
|---|---|---|
| 재실행 | 같은 입력으로 다시 실행 | 확률적 실패라 통과 가능. 컨텍스트는 캐시 히트 |
| 모델 상향 | High-quality 모드 또는 `.env`의 `DEFAULT_MODEL` 상향 | 비용 증가와 트레이드오프 |

### 단기 (코드 수정 — 선택 필요)

**옵션 A — 누락 지적 재시도** (권장)

재시도 시 이전 응답의 검증 에러를 프롬프트에 첨부한다:
"이전 응답에서 `confidence` 필드가 누락되었다. 모든 전략 항목에 0.0~1.0의
confidence를 포함해 다시 출력하라."

- 장점: 모델이 직접 값을 산정 — "스키마 강제" 원칙 유지, 지어낸 값 없음
- 단점: 구현이 옵션 B보다 조금 큼 (재시도 경로에 에러 컨텍스트 전달)

**옵션 B — 기본값 백필**

`coerce_enum_values` 옆에 "누락된 `confidence`를 0.5로 채움" 보정 추가.

- 장점: 구현 몇 줄, 이 계열 실패 즉시 소멸
- 단점: 모델이 산정하지 않은 확신도를 시스템이 지어냄 — UI의 "확신도" 표시가
  허수가 될 수 있음. 팀 원칙 4번("AI 출력은 스키마로 강제")과 긴장 관계

**옵션 C — 재시도 횟수 상향** (보조)

검증 재시도 1회 → 2회. 단독으로는 동일 실수 반복 문제를 해결하지 못하므로
옵션 A와 결합할 때 의미가 있다.

### 중기 (구조 개선 — 논의 대상)

- **strict 호환 스키마 분리**: 응답 스키마에서 선택 필드를 제거한 strict 전용
  변형을 만들어 `strict: True`로 전환하면 이 계열 실패가 원천 차단된다.
  선택 필드(콘센서스 전용 등)는 후처리로 이동. 공수가 크고 스키마 이원화
  부담이 있어 팀 논의 필요.
- **검증 실패 텔레메트리**: 어떤 스키마·모델에서 어떤 필드가 자주 누락되는지
  모니터 로그에 집계하면 모델 선택과 프롬프트 개선의 근거가 된다.

---

## 8. 타임라인

| 시각 (KST) | 사건 |
|---|---|
| 2026-08-04 | 사용자가 터미널에서 `python -m app.web_server` 실행, 실제 분석 시작 |
| 〃 | 시뮬레이션 단계에서 모델이 confidence 누락 응답 (1차) |
| 〃 | 자동 재시도 1회 — 동일 누락 (2차) |
| 〃 | `OpenAIServiceError`로 실행 중단, UI에 에러 표시 |
| 〃 | 원인 분석: `strict: False` + 누락 보정 부재 + 동일 조건 재시도 확인 |

---

*관련 파일: `app/services/openai_client.py` (`_structured_response`),
`app/core/schemas.py` (`StrategicAction`, `SimulationResponse`),
`app/utils/schema_normalizer.py` (`coerce_enum_values`)*
