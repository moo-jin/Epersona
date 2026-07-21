# Changelog

## 2026-07-15 ~ 2026-07-21 (`lhs_work`, 커밋 13개)

팀 토론(7월 중순)에서 나온 피드백 반영 + API 프로바이더 유연화 작업입니다.
테스트는 36개 → 63개로 늘었고 전부 통과 상태입니다. 궁금한 점은 이해성에게 문의.

### 한눈에 보기

| 분류 | 내용 | 커밋 |
| --- | --- | --- |
| 캐시/비용 | 의미 기반 캐시 재사용 (evidence/judgment 분리) | `57ece4b` |
| 캐시/비용 | 이벤트 텍스트 정규화 캐시 키 ("점 하나" 문제 해결) | `4b175a2` |
| 캐시/비용 | 웹 서치 계층 TTL 연장 (evidence 72h, macro 48h) | `a50fe30` |
| 캐시/비용 | multi-company evidence 웹 서치 N회 → 1회 배치 | `dea9a8e` |
| 캐시/비용 | 계층형 가치사슬(Base+Overlay) 파이프라인 연결 | `57ece4b`, `6bca5d5` |
| 결과 품질 | 라운드 수 고정 (기본 5, 설정 가능) | `fb92825` |
| 결과 품질 | 리포트 최상단 Executive Answer (직답형 결론) | `9549ef8` |
| UX | 이벤트 문장에서 관련 기업 자동 제안 | `40907d1` |
| UX | 모델 드롭다운을 서버 설정 기반으로 동적화 | `fd6bbdb` |
| 프로바이더 | OpenAI 호환 프로바이더 전환 (`OPENAI_BASE_URL`) | `6daa5d8` |
| 프로바이더 | 429/413 rate limit 분류 처리 | `d5726ff`, `b1e0e48` |
| 프로바이더 | chat 모드 스키마 프롬프트 주입 | `5131903` |
| 프로바이더 | multi-company compact payload + enum 자동 보정 | `b1e0e48` |

---

### 1. 의미 기반 캐시 재사용 (`57ece4b`)

이벤트 컨텍스트를 두 계층으로 분리했습니다.

- **EventEvidence** (사실): 이벤트 요약, 영향 세그먼트, 출처 있는 근거. 웹 서치로 생성.
- **EventJudgment** (판단): pressure points, 제약, unknowns. 웹 서치 없이 생성.

judgment 캐시 키에는 evidence 내용 hash가 포함되어, 근거가 바뀌면 판단이 자동 무효화됩니다.
기존 `cache/event_contexts` 파일은 exact match로 발견되면 AI 호출 없이 두 캐시로 자동 분해됩니다.

실행 요청은 `ScenarioSignature`(시나리오 타입, 개념, 엔티티, 방향, 시계, 기업)로 구조화되어
기존 활성 캐시와 비교됩니다. 유사도 ≥0.96 & 충돌 없음 → hard, ≥0.84 → warm, 그 외 miss.
방향 반전("악화"↔"완화")이나 시나리오 타입 변경은 점수와 무관하게 hard를 차단합니다.

적용 범위는 캐시 타입별로 계약되어 있습니다:

- `event_evidence`만 semantic **hard** 허용 → 같은 회사의 활성 evidence를 통째로 재사용해 **웹 서치 생략**
- warm은 이전 근거를 참고자료로만 쓰고 전부 재생성
- 전략 계층(simulation/comparison/graph/rounds/scenarios)은 semantic 재사용 전면 금지 (exact key만)

`SEMANTIC_CACHE_REUSE=false` 또는 Bypass cache로 비활성화. Cache 탭에서 판정 미리보기(Evaluate Request)와
실제 적용 내역(Applied this run) 확인 가능.

### 2. 캐시 키 정규화 (`4b175a2`)

마침표·대소문자·공백만 다른 이벤트가 완전히 새 질문으로 취급되어 전 계층이 재생성되던 문제를 수정.
exact 캐시 키와 내용 hash가 정규화된 이벤트 텍스트를 사용합니다 (소수점 "5.5", "3.2nm"은 보존).
프롬프트에는 원문이 그대로 전달됩니다.

> **주의**: 키 체계가 바뀌어 기존 이벤트 관련 캐시는 첫 실행에서 miss가 나고 재생성됩니다 (1회성).

### 3. TTL 연장 (`a50fe30`)

웹 서치가 발생하는 사실 계층만 연장: `EVENT_EVIDENCE_TTL_HOURS` 24→72, `MACRO_CONTEXT_TTL_HOURS` 24→48.
판단 계층은 24h 유지 (웹 서치 없이 재생성되므로 신선도 손실 없음).

### 4. Evidence 배치 조사 (`dea9a8e`)

multi-company 실행 시 기업 루프 전에 재사용 가능한 evidence가 없는 기업들을 모아
**웹 서치 1회짜리 배치 호출**로 기업별 evidence를 한꺼번에 생성합니다 (기존: 기업당 1회).
배치 실패나 누락 기업은 기존 기업별 조사로 자동 폴백. 단일 기업 흐름은 변경 없음.

### 5. 계층형 가치사슬 그래프 (`57ece4b` 스키마, `6bca5d5` 연결)

interaction graph를 두 계층으로 생성합니다.

- **BaseValueChainGraph**: 이벤트 무관 구조 (노드/엣지 id, 구조적 병목). 기업 집합+프로필 hash로 캐시, TTL 168h.
  → **같은 기업 조합이면 이벤트가 달라도 재사용** (Overlay 호출만 발생)
- **EventShockOverlay**: 이벤트가 가하는 변화만 기술 (노드 영향, 엣지 강도 변화 ±2, 임시 노드/엣지, 충격 병목, leverage shift)
- `resolve_layered_graph`: AI 없이 결정론적 병합 → 기존 `InteractionGraph` 생성. 캔버스/라운드 등 하위 소비자는 변경 없음.

병합 전 계약 검증(base hash, 기업 집합, id 참조 무결성)에 실패하면 결과를 만들지 않고
기존 단일 호출 방식으로 자동 폴백합니다. base hash와 기업 집합은 모델 출력을 믿지 않고 코드가 고정합니다.
`LAYERED_VALUE_CHAIN=false`로 비활성화 가능.

### 6. 라운드 수 고정 (`fb92825`)

라운드 수가 모델 재량이라 실행마다 3~5개로 달라지던 것을 `ROUND_SIMULATION_ROUND_COUNT`(기본 5, 라운드 0 포함)로 고정.
값이 라운드 캐시 hash에 포함되어 변경 시 라운드만 재생성됩니다.

### 7. Executive Answer (`9549ef8`)

시뮬레이션과 비교 결과에 3~5문장 직답형 결론 필드를 추가하고 마크다운 리포트 최상단에 렌더링.
스키마상 분석 필드들 뒤에 배치해 모델이 분석을 마친 뒤 결론을 쓰도록 유도.
기본값이 빈 문자열이라 기존 캐시는 깨지지 않습니다 (그 경우 섹션 미표시).

### 8. 기업 자동 제안 (`40907d1`)

이벤트 문장에 언급된 기업을 감지해 입력창 아래 원클릭 추가 칩으로 표시 (`POST /api/suggest-companies`).
AI 호출 없는 텍스트 매칭: 프리셋 7개 + company profile 캐시에 쌓인 기업 대상,
한글 별칭은 조사 붙은 형태 인식("엔비디아가"), 영문은 word boundary 매칭("pineapple"에서 Apple 미발동).

### 9. OpenAI 호환 프로바이더 전환 (`6daa5d8`, `fd6bbdb`, `5131903`, `d5726ff`, `b1e0e48`)

OpenAI 크레딧 소진을 계기로 만든 기능. `.env`의 `OPENAI_BASE_URL` 설정만으로
Gemini/Groq 등 OpenAI 호환 API로 전환됩니다.

- **동작 모드**: base URL이 있으면 chat.completions 호환 모드, 없으면 기존 Responses API.
  `OPENAI_API_STYLE=responses|chat`으로 강제 지정 가능. Runtime 줄에 현재 프로바이더 표시.
- **호환 모드 제약**: OpenAI 내장 web search 없음(자동 비활성), 무료 티어는 분당/일일 한도 있음.
- **스키마 프롬프트 주입** (`5131903`): `response_format`을 강제하지 않는 프로바이더(Groq llama-3.3 등)를 위해
  JSON 스키마를 시스템 메시지로도 전달. 거부 시 프롬프트 기반 JSON으로 자동 재시도.
- **rate limit 처리** (`d5726ff`, `b1e0e48`): 분당 한도(429)는 안내된 시간만큼 대기 후 최대 3회 재시도(중단 가능),
  일일 한도는 모델 전환 안내와 함께 즉시 명확한 에러, 요청 크기 초과(413)는 재시도 없이 즉시 안내.
- **compact payload** (`b1e0e48`): multi-company 프롬프트에서 기업마다 중복되던 macro/behavior 컨텍스트와
  evidence URL을 제거한 요약 payload 사용. Groq의 요청당 12k 토큰 한도 해결이 계기지만
  **OpenAI에서도 토큰 비용이 감소**합니다. 캐시 hash는 기존 full payload 유지 (무효화 로직 불변).
- **enum 자동 보정** (`b1e0e48`): 약한 모델의 근사값(`market`→`market_segment`, `depends on`→`depends_on`)을
  스키마 기반으로 자동 교정. 매칭 실패 시 enum에 `other`가 있으면 `other`.
- 모델 드롭다운(Web UI/GUI)은 서버 `.env` 설정을 읽어 자동 구성·선택 (`fd6bbdb`).

### 신규/변경 환경변수

```env
MACRO_CONTEXT_TTL_HOURS=48        # 기존 24
EVENT_EVIDENCE_TTL_HOURS=72       # 신규 (evidence/judgment 분리)
EVENT_JUDGMENT_TTL_HOURS=24       # 신규
SEMANTIC_CACHE_REUSE=true         # 신규
LAYERED_VALUE_CHAIN=true          # 신규
BASE_VALUE_CHAIN_TTL_HOURS=168    # 신규
EVENT_GRAPH_OVERLAY_TTL_HOURS=24  # 신규
ROUND_SIMULATION_ROUND_COUNT=5    # 신규
OPENAI_BASE_URL=                  # 신규 (비우면 OpenAI)
OPENAI_API_STYLE=                 # 신규 (responses|chat, 비우면 자동)
```

### 검증 내역

- **Gemini 무료 티어** (7/19): 단일 + 2기업 분석 end-to-end 완주. layered graph 폴백 없이 통과,
  배치 evidence·executive answer·라운드 5개 확인.
- **Groq 무료 티어** (7/20~21): 413/enum 문제를 실제 재현 후 수정, 2기업 분석 완주.
  llama-3.3에서는 layered graph가 종종 레거시로 폴백됨(정상 동작, 그래프가 단순해짐).
- **OpenAI 복귀** (7/21): 원본 세팅에서 웹 서치 포함 단일 기업 분석 28.5초 완주, evidence 5건 수집.

### 팀원 참고

- `git pull` 후 `pip install -r requirements.txt` 불필요 (의존성 변경 없음), `.env`는 `.env.example` 참고해 갱신 권장.
- 캐시 키 체계 변경으로 기존 이벤트 캐시는 첫 실행에서 재생성됩니다.
- `main`은 6/26에 멈춰 있습니다. 이 변경들을 받으려면 `lhs_work` 기준으로 작업하거나 머지가 필요합니다.
