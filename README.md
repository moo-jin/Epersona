# Corporate Persona Simulator v0.1

기업 이름과 시장 이벤트를 입력하면, OpenAI API를 사용해 기업 페르소나 기반 대응 시뮬레이션을 생성하는 프로젝트입니다.

이 저장소는 팀원이 GitHub에서 clone한 뒤 바로 실행하고 수정할 수 있도록 구성되어 있습니다.

최근 변경 사항은 [CHANGELOG.md](CHANGELOG.md)에 커밋 단위로 정리되어 있습니다.

## 주요 기능

- 이벤트 문장에서 언급된 기업 자동 제안 (Web UI, AI 호출 없음)
- 기업 프리셋 선택 버튼
  - NVIDIA
  - SK hynix
  - Samsung Electronics
  - TSMC
  - Google
  - Microsoft
  - Apple
- 이벤트/시나리오 입력
- Web UI에서 여러 기업을 선택하면 multi-company scenario comparison 생성
- 여러 기업 선택 시 interaction graph, round-based simulation, scenario branches 생성
- Fast / High-quality 실행 모드
- 모델, timeout, web search, streaming 옵션 선택
- 실행 중 Monitor 탭에서 단계별 로그와 API 스트림 확인
- Stop 버튼으로 실행 중단 요청
- 결과 탭
  - Report
  - Comparison
  - Value Chain
  - Rounds
  - Scenarios
  - Quality
  - Context
  - JSON
  - Evidence
  - Monitor
  - Cache
  - History
- Markdown, Context, JSON 저장
- 로컬 캐시 사용 및 캐시 우회 실행
- Windows GUI 앱과 브라우저용 Web UI 지원

## 프로젝트 구조

```text
Epersona/
├─ app/
│  ├─ core/              # 프롬프트 빌딩, 시뮬레이션, 결과 포맷팅
│  ├─ gui/               # PySide6 데스크톱 GUI
│  ├─ services/          # OpenAI API 클라이언트
│  ├─ utils/             # 파일/에러 유틸
│  ├─ web/               # 브라우저 UI HTML
│  ├─ main.py            # 데스크톱 GUI 실행 진입점
│  └─ web_server.py      # 로컬 Web UI 서버
├─ tests/                # pytest 테스트
├─ cache/                # 실행 캐시, JSON 결과는 git 제외
├─ outputs/              # 저장 결과, git 제외
├─ .env.example          # 환경변수 예시
├─ requirements.txt      # Python 의존성
├─ build_exe.bat         # exe 빌드 스크립트
└─ run_web.bat           # Web UI 실행 스크립트
```

## 1. 처음 clone하기

```powershell
git clone https://github.com/moo-jin/Epersona.git
cd Epersona
```

Python 3.12 기준으로 개발했습니다. 3.11 이상이면 대부분 동작하지만, 팀에서는 가능하면 3.12 사용을 권장합니다.

## 2. 가상환경 만들기

프로젝트 루트에서 실행합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

PowerShell에서 가상환경 실행이 막히면 아래 명령을 한 번 실행한 뒤 다시 activate 합니다.

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## 3. OpenAI API 키 설정

`.env.example`을 복사해서 `.env`를 만듭니다.

```powershell
Copy-Item .env.example .env
```

`.env` 파일을 열어 API 키를 입력합니다.

```env
OPENAI_API_KEY=your_api_key_here
DEFAULT_MODEL=gpt-5.4-mini
HIGH_QUALITY_MODEL=gpt-5.5
CACHE_TTL_HOURS=24
MACRO_CONTEXT_TTL_HOURS=48
BEHAVIOR_FRAMEWORK_TTL_HOURS=720
COMPANY_PROFILE_TTL_HOURS=168
EVENT_CONTEXT_TTL_HOURS=24
EVENT_EVIDENCE_TTL_HOURS=72
EVENT_JUDGMENT_TTL_HOURS=24
SEMANTIC_CACHE_REUSE=true
LAYERED_VALUE_CHAIN=true
COMPARISON_TTL_HOURS=24
INTERACTION_GRAPH_TTL_HOURS=24
ROUND_SIMULATION_TTL_HOURS=24
ROUND_SIMULATION_ROUND_COUNT=5
SCENARIO_BRANCH_TTL_HOURS=24
OPENAI_WEB_SEARCH_TOOL=web_search_preview
OPENAI_TIMEOUT_SECONDS=120
```

중요: `.env`는 GitHub에 올리면 안 됩니다. 이미 `.gitignore`에 포함되어 있습니다.

### OpenAI 호환 프로바이더 (무료 API 임시 사용)

OpenAI 크레딧이 없을 때 OpenAI 호환 API를 제공하는 다른 프로바이더로 임시 전환할 수 있습니다. `.env`에서 `OPENAI_BASE_URL`을 설정하면 chat.completions 호환 모드로 동작합니다.

```env
# 예: Google Gemini 무료 티어 (https://aistudio.google.com 에서 키 발급)
OPENAI_API_KEY=your_gemini_key
OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
DEFAULT_MODEL=gemini-2.5-flash
HIGH_QUALITY_MODEL=gemini-2.5-pro
```

호환 모드 제약:

- OpenAI 내장 web search 툴이 없으므로 웹 조사 없이 모델 지식만으로 evidence를 생성합니다. 최신 사건 분석 품질이 떨어질 수 있습니다.
- structured output(`response_format`)을 프로바이더가 거부하면 프롬프트 기반 JSON 생성으로 자동 재시도합니다.
- 무료 티어는 분당/일일 요청 제한이 있어 multi-company 분석에서 rate limit에 걸릴 수 있습니다.
- `OPENAI_BASE_URL`을 비우면 기존 OpenAI Responses API 모드로 돌아갑니다. `OPENAI_API_STYLE=responses|chat`로 강제 지정도 가능합니다.

현재 서버가 어떤 프로바이더/모드로 동작 중인지는 Web UI 입력 영역의 `Runtime` 줄에서 확인할 수 있습니다.

## 4. 데스크톱 GUI 실행

```powershell
.\.venv\Scripts\python.exe -m app.main
```

실행 후 사용 순서:

1. `Company presets`에서 기업을 선택합니다.
2. `Event or scenario`에 분석할 사건이나 시장 상황을 입력합니다.
3. `Fast / Low-cost` 또는 `High-quality`를 선택합니다.
4. 필요하면 API 옵션을 조정합니다.
5. `Run Analysis`를 누릅니다.
6. `Monitor` 탭에서 현재 단계와 API 출력을 확인합니다.
7. 실행이 너무 오래 걸리면 `Stop`을 누릅니다.

## 5. 브라우저 Web UI 실행

로컬 서버 방식입니다. API 키는 브라우저 JavaScript에 노출되지 않고 Python 서버의 `.env`에서만 읽습니다.

```powershell
.\.venv\Scripts\python.exe -m app.web_server
```

또는:

```powershell
.\run_web.bat
```

브라우저에서 아래 주소를 엽니다.

```text
http://127.0.0.1:8765
```

Web UI도 데스크톱 GUI와 같은 `AppController` 파이프라인을 사용합니다. 실행하면 Monitor에 `thread`, `worker`, `macro`, `behavior`, `company`, `event`, `API`, `simulator`, `comparison` 단계가 실시간으로 표시됩니다.

입력 영역의 `Runtime` 줄에서 현재 서버가 사용하는 Python, `openai` 패키지 설치 여부, API 키 설정 여부를 확인할 수 있습니다. conda `base`와 `.venv`가 동시에 표시되는 환경에서는 `python` 명령이 다른 Python을 가리킬 수 있으므로 위처럼 `.\.venv\Scripts\python.exe`를 직접 실행하는 방식을 권장합니다.

Web UI에서는 기업 프리셋을 여러 개 선택할 수 있습니다. 두 개 이상 선택한 상태로 실행하면 각 기업의 단독 대응을 먼저 생성한 뒤 `Comparison` 탭에 기업 간 상대적 포지션, 장점, 취약점, 예상 첫 행동, 협상력, 공통 병목을 비교합니다. 이후 `Value Chain` 탭에는 기업/공급사/고객/병목/시장/규제 노드와 관계선이 캔버스로 표시되고, `Rounds` 탭에는 라운드별 시장 상호작용, `Scenarios` 탭에는 base/upside/downside/shock 시나리오 분기가 표시됩니다. `Quality` 탭은 evidence 수, relevance, missing URL, unknowns, 중복 출처를 바탕으로 로컬 데이터 품질 점수를 보여줍니다. `History` 탭은 로컬 실행 기록의 생성 시각, 기업, 이벤트, 결과 종류, 품질 점수, 캐시 hit 여부를 보여줍니다.

## 6. Value Chain 시각화

`Value Chain` 탭은 여러 기업을 선택했을 때만 생성됩니다. 단일 기업 분석에서는 기업 간 관계 그래프가 없기 때문에 이 탭에 `Select two or more companies...` 안내가 표시됩니다.

Value Chain은 고정 HTML 데모가 아니라, 실행 결과로 생성된 구조화 JSON을 브라우저 캔버스가 렌더링하는 방식입니다.

```text
기업 + 이벤트 입력
  ↓
기업별 context bundle 생성
  - macro_context
  - behavior_framework
  - company_profile
  - event_evidence
  - event_judgment
  - event_context (두 캐시를 결합한 호환 출력)
  ↓
기업별 simulation_response 생성
  ↓
multi_company_comparison 생성
  ↓
interaction_graph 생성
  ↓
round_simulation 생성
  ↓
scenario_branches 생성
  ↓
value_chain_adapter.js가 캔버스용 데이터로 변환
  ↓
value_chain_canvas.js가 노드, 엣지, 라운드 애니메이션을 렌더링
```

핵심 데이터는 `interaction_graph`입니다.

```text
nodes:
  id, label, node_type, value_chain_stage, importance, summary

edges:
  source, target, relationship, strength, value_flow, rationale

metadata:
  bottleneck_nodes, leverage_shifts, unknowns, confidence
```

`value_chain_stage`는 노드가 가치사슬에서 어디에 놓이는지를 의미합니다.

```text
upstream    공급사, 생산/패키징/테스트 생태계
core        선택된 분석 대상 기업
downstream  고객, 수요처
external    규제, 정책, 거시 환경
market      시장 세그먼트
resource    병목 자원 또는 핵심 capacity
other       위 범주로 분류하기 어려운 노드
```

`value_flow`는 엣지가 어떤 흐름을 나타내는지를 의미합니다.

```text
materials    물리적 제품/부품/소재 흐름
capacity     생산, 패키징, 테스트, 출하 capacity
demand       고객 수요 또는 수요 압박
capital      투자, CAPEX, 계약 자금 흐름
policy       규제, 수출통제, 정책 영향
information  로드맵, 인증, 협상 정보
constraint   병목 또는 제약
other        기타 관계
```

엣지 방향은 다음 의미로 생성되도록 프롬프트에 고정되어 있습니다.

```text
depends_on   source가 target에 의존
supplies_to  source가 target에 공급
pressures    source가 target에 압박
constrains   source가 target을 제약
regulates    source가 target을 규제
enables      source가 target을 가능하게 함
```

### 계층형 그래프 기반 기능

여러 기업 분석에서 interaction graph는 기본적으로 두 계층으로 생성됩니다 (`LAYERED_VALUE_CHAIN=true`). Base는 이벤트와 무관하게 기업 집합과 profile hash에 종속되어 168시간 재사용되므로, 같은 기업 조합으로 다른 이벤트를 분석하면 Overlay 호출만 새로 발생합니다. 생성이나 계약 검증에 실패하면 기존 단일 호출 interaction graph 방식으로 자동 폴백합니다.

```text
BaseValueChainGraph
  이벤트와 무관한 기업, 공급자, 고객, 자원, 구조적 관계와 병목

EventShockOverlay
  특정 이벤트의 노드 영향, 엣지 강도 변화, 임시 노드/엣지, 충격 병목과 협상력 변화

resolve_layered_graph(Base, Overlay)
  두 계층을 결정론적으로 합쳐 기존 InteractionGraph를 생성
```

병합 시 Base는 변경하지 않습니다. Overlay가 참조하는 Base hash, 기업 집합, 노드/엣지 ID를 검증하고, 중복 ID나 존재하지 않는 참조가 있으면 결과를 만들지 않습니다. 이 구조를 사용하면 향후 기존 UI와 Round 시뮬레이션에는 호환 `InteractionGraph`를 계속 제공하면서 Base와 이벤트 충격을 독립적으로 생성할 수 있습니다.

오른쪽 패널은 네 개의 내부 탭으로 나뉩니다.

```text
Overview   병목, leverage shift, unknowns, legend
Scenario   Base/Upside/Downside/Shock 시나리오 상세
Round      현재 라운드 액션 로그
Node       클릭한 노드의 stage, importance, 관련 엣지
```

`Play Round`는 `round_simulation`의 다음 라운드를 재생합니다. 라운드는 기업과 시장 참여자가 서로 영향을 주고받는 순서를 표현합니다. 현재 기본 흐름은 대략 `초기 충격 → 기업 1차 대응 → 상대방 반응 → 병목/협상력 변화 → 안정화 또는 재편`입니다. 라운드 수는 `ROUND_SIMULATION_ROUND_COUNT`(기본 5, 초기 충격 라운드 0 포함)로 고정 요청되며, 값을 바꾸면 라운드 캐시도 새로 생성됩니다.

시나리오 버튼은 다음 의미입니다.

```text
Base      기준 경로
Upside    긍정적 전개
Downside  부정적 전개
Shock     정책, 공급망, 지정학 등 외부 충격 경로
```

주의: 여러 기업을 선택한 전체 분석은 API 호출이 많을 수 있습니다. 비용을 줄이려면 같은 입력을 다시 확인할 때 `Bypass cache`를 끄고 실행합니다. 캐시가 있으면 기업별 context, simulation, comparison, graph, round, scenario 결과를 재사용할 수 있습니다.

## 7. exe 빌드

Windows 배포용 exe는 아래 명령으로 빌드합니다.

```powershell
.\build_exe.bat
```

직접 PyInstaller를 실행하려면:

```powershell
pyinstaller --onefile --windowed app/main.py --name CorporatePersonaSimulator
```

빌드 결과:

```text
dist\CorporatePersonaSimulator.exe
```

`dist/`와 `build/`는 빌드 산출물이므로 GitHub에는 올리지 않습니다. 팀원은 각자 clone 후 위 명령으로 빌드하면 됩니다.

## 8. 테스트

수정 후에는 최소한 아래 테스트를 실행합니다.

```powershell
python -m pytest -q
```

문법 확인까지 하고 싶으면:

```powershell
python -m compileall app tests
```

## 9. 캐시와 결과 파일

캐시 위치:

```text
cache\prompt_bundles
cache\macro_contexts
cache\behavior_frameworks
cache\company_profiles
cache\event_contexts
cache\event_evidence
cache\event_judgments
cache\simulations
cache\comparisons
cache\interaction_graphs
cache\base_value_chains
cache\event_graph_overlays
cache\round_simulations
cache\scenario_branches
```

저장 결과 위치:

```text
outputs
```

캐시 JSON, 저장 결과, 로컬 실행 기록, 빌드 파일은 GitHub에 올리지 않습니다. 같은 입력을 다시 분석할 때 캐시가 사용될 수 있으며, 새 API 호출을 강제로 하고 싶으면 GUI에서 `Bypass cache and analyze again`을 선택합니다.

Web UI의 `Cache` 탭에서는 현재 저장된 캐시 목록, 생성 시각, 만료 시각, TTL과 재사용 상태를 확인할 수 있습니다. `Active`는 요청 키가 일치하면 재사용할 수 있는 캐시이고, `Archived`는 TTL이 지나 실행에서는 사용하지 않지만 검토를 위해 디스크에 남아 있는 캐시입니다. `View`로 캐시 JSON을 확인하고, `Delete`로 특정 캐시 파일만 삭제할 수 있습니다.

캐시는 임시 파일을 완전히 기록한 뒤 원본 경로로 교체하는 방식으로 저장됩니다. 중단된 쓰기나 잘못된 JSON, 스키마 불일치 파일은 실행에서 자동으로 `miss` 처리되며 Cache 탭에서는 `Invalid`로 확인할 수 있습니다.

`Semantic Reuse Policy`는 현재 질문을 구조화한 `ScenarioSignature`를 기존 활성 캐시와 비교해 캐시별 예상 결정과 실제 적용 결과를 표시합니다.

```text
hard  해당 캐시 계층의 결과를 그대로 재사용할 수 있는 후보
warm  기존 사실과 근거만 참고하고 전략 판단은 다시 생성해야 하는 후보
miss  안전하게 재사용할 후보가 없음
```

Cache 탭을 열거나 `Evaluate Request`를 누르면 AI 호출 없이 판정 미리보기를 만들고, 유사도와 매칭 파일, 적용 계획, 재계산 사유를 함께 표시합니다. 실제 실행 후에는 `Applied this run`에서 이번 요청에 적용된 semantic hard 또는 warm reference를 확인할 수 있습니다.

의미 기반 재사용은 현재 이벤트의 자료 계층인 `event_evidence`에만 적용됩니다. 외부 API와 최종 시뮬레이션은 기존 `event_context` 모양을 계속 사용하지만, 내부 저장은 자료와 판단으로 분리됩니다.

```text
event_evidence hard
  같은 기업의 활성 Evidence를 스키마 검증한 뒤 전체 재사용하여 웹 조사를 생략
  새 이벤트에 정확히 대응하는 event_judgment가 없으면 판단만 별도 생성

event_evidence warm
  affected_segments와 evidence_summary만 이전 캐시에서 참고
  event_summary와 새로운 Evidence, pressure_points, likely_constraints, unknowns는 AI가 다시 생성

event_judgment
  pressure_points, likely_constraints, unknowns를 저장
  회사, 이벤트, 언어, Evidence 내용 hash가 모두 같을 때만 정확 재사용

final_simulation 이후
  기존 exact cache key와 dependency hash가 일치할 때만 전체 재사용
  의미가 비슷하다는 이유로 전략 판단, 그래프, 라운드, 시나리오 결과를 복사하지 않음
```

`SEMANTIC_CACHE_REUSE=false`로 설정하면 의미 기반 Hard/Warm 적용을 즉시 끌 수 있습니다. GUI에서 `Bypass cache`를 선택한 실행에서도 의미 기반 재사용은 적용되지 않습니다. 새로 생성되는 캐시에는 요청 서명과 기업 집합, 실행 모드, 출력 언어가 metadata로 저장됩니다. 기존 캐시는 가능한 경우 payload에서 사건과 기업을 추론하므로, metadata가 없는 오래된 캐시는 보수적으로 `miss`가 될 수 있습니다.

컨텍스트 캐시는 자료 성격별로 TTL을 다르게 둡니다.

```text
macro_context        기본 48시간
behavior_framework   기본 720시간
company_profile      기본 168시간
event_evidence       기본 72시간
event_judgment       기본 24시간
event_context        기본 24시간 (기존 파일 호환용)
final_simulation     기본 24시간
multi_company_comparison 기본 24시간
interaction_graph    기본 24시간
base_value_chain     기본 168시간
event_graph_overlay  기본 24시간
round_simulation     기본 24시간
scenario_branches    기본 24시간
```

최종 시뮬레이션 캐시는 context bundle hash를 포함하므로, 중간 컨텍스트가 바뀌면 이전 최종 판단을 재사용하지 않습니다. Multi-company comparison 캐시는 기업별 context와 simulation hash를 포함하므로, 개별 기업 분석 결과가 바뀌면 비교 결과도 새로 생성됩니다.

완전히 새로운 이벤트는 기존처럼 한 번의 종합 이벤트 호출로 Evidence와 초기 Judgment를 만든 뒤 각각 저장합니다. Evidence만 남아 있고 Judgment가 만료되거나 삭제된 경우에는 웹 조사 없이 Judgment만 다시 생성합니다. 기존 `cache\event_contexts` 파일은 정확히 일치하는 요청에서 발견되면 AI를 호출하지 않고 두 신규 캐시로 자동 분해됩니다.

Value Chain 관련 캐시는 프롬프트/스키마 계약 버전을 hash에 포함합니다. `interaction_graph`, `base_value_chain`, `event_graph_overlay`, `round_simulation`, `scenario_branches`의 생성 규칙이 바뀌면 이전 캐시와 섞이지 않도록 새 캐시 키가 만들어집니다. Base 캐시는 기업 집합, 언어, company profile hash에 종속되고 Overlay 캐시는 Base hash, Event Evidence/Judgment hash, 기업별 simulation과 comparison hash에 종속됩니다.

## 10. Git 작업 규칙

팀원이 수정할 때 권장 흐름:

```powershell
git pull
git status
python -m pytest -q
git add <수정한 파일>
git commit -m "변경 내용 요약"
git push
```

올리면 안 되는 파일:

- `.env`
- `dist/`
- `build/`
- `*.log`
- `*.zip`
- cache JSON
- outputs 결과물
- `.venv/`
- `__pycache__/`
- `.pytest_cache/`

## 11. 자주 생기는 문제

### API 호출이 안 되는 것처럼 보일 때

- `Monitor` 탭을 먼저 확인합니다.
- `OPENAI_API_KEY`가 `.env`에 있는지 확인합니다.
- Web UI를 쓴다면 `http://127.0.0.1:8765`로 접속했는지 확인합니다.
- 너무 오래 걸리면 `Timeout`을 줄이거나 `Use web search`를 끄고 테스트합니다.
- 이전 결과가 계속 나오면 `Bypass cache and analyze again`을 켭니다.

### Web UI에서 Failed to fetch가 뜰 때

- 서버가 켜져 있는지 확인합니다.

```powershell
.\.venv\Scripts\python.exe -m app.web_server
```

- 브라우저에서 새로고침합니다.
- 가능하면 파일을 직접 더블클릭하지 말고 `http://127.0.0.1:8765` 주소로 접속합니다.

### Stop을 눌러도 바로 안 멈출 때

Stop은 cooperative cancel 방식입니다. 단계 사이에서는 바로 멈추고, 스트리밍 중에는 다음 이벤트에서 멈춥니다. 단일 네트워크 요청이 이미 진행 중이면 timeout 또는 응답이 돌아온 뒤 중단 처리됩니다.

## 12. 팀 개발 메모

- 핵심 실행 흐름은 `app/core/controller.py`의 `AppController.run_simulation()`입니다.
- 컨텍스트 생성은 `app/core/prompt_builder.py`에서 관리합니다.
- 중간 자료는 macro context, behavior framework, company profile, event context로 분리됩니다.
- 최종 시뮬레이션은 `app/core/simulator.py`에서 관리합니다.
- OpenAI Responses API 호출과 streaming 처리는 `app/services/openai_client.py`에 있습니다.
- 데스크톱 UI 수정은 `app/gui/main_window.py`에서 합니다.
- Web UI 수정은 `app/web/index.html`, 서버 수정은 `app/web_server.py`에서 합니다.
- Value Chain 데이터 변환은 `app/web/value_chain_adapter.js`, 캔버스 렌더링은 `app/web/value_chain_canvas.js`에서 합니다.
