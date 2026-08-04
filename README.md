# Corporate Persona Simulator v0.2

기업 이름과 시장 이벤트를 입력하면, OpenAI API를 사용해 기업 페르소나 기반 대응 시뮬레이션을 생성하는 프로젝트입니다.

이 저장소는 팀원이 GitHub에서 clone한 뒤 바로 실행하고 수정할 수 있도록 구성되어 있습니다.

## 주요 기능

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
- 기업 DB (v0.2): 이벤트·기업의 정체성(표기 변형 alias)과 축적 지식·관계를
  `knowledge/wiki/` 마크다운 페이지로 관리, `/db` 관리 툴과 오프라인 스냅샷 제공

### 시뮬레이션 엔진 (multi-agent)

- GICS 산업그룹 기반 섹터 분류 + 섹터별 가치사슬 단계 (`app/core/taxonomy.py`)
- 선택/자동선정 기업은 전원 개별 에이전트로 시뮬레이션 (클러스터 병합 없음)
- 핵심 경쟁사 자동 링킹: 단일 기업 콘센서스 액터로 참여 (`COMPETITOR_LINK_MAX`)
- 인접 섹터 생태계 클러스터 자동 편입: 전력·건설 등 (`ECOSYSTEM_CLUSTER_MAX`)
- 라운드 시뮬레이션은 진짜 멀티 에이전트: 라운드마다 액터별 개별 LLM 호출,
  상대의 공개 행동(public_signal)만 관찰, 사적 rationale/내부 결정은 비공개,
  자기 자신의 과거 수는 기억 (`ROUND_SIM_ROUNDS`, `ROUND_SIM_MAX_ACTORS`,
  `ROUND_SIM_MULTI_AGENT=0`이면 레거시 단일 호출)
- 에이전트는 경영진 관점으로 행동: 매 수마다 내부 결정(internal_moves — capex 재배정,
  가격/계약 조건, 생산 계획, 가이던스) 포함
- 최종 Verdict: 헤드라인 + 액터별 방향성 전망(strong_up~strong_down, 확신도, 근거),
  섹터 클러스터는 섹터 단위 결론; Value Chain 캔버스에 초록/빨강으로 표시
- 유저 프롬프트만 넣고 기업 자동 선정: Auto-select 체크박스 (`DISCOVERY_MIN/MAX_COMPANIES`)
- 이벤트 의미 유사도 캐시: 패러프레이즈/번역된 프롬프트는 과거 동일 이벤트의 캐시를
  전체 재사용 (`EVENT_SIMILARITY`) — 판정 결과는 기업 DB의 이벤트 페이지 alias로
  영구 축적되어 같은 표현을 다시 묻지 않음 (v0.2)
- Value Chain 캔버스: 가치사슬 순서대로 좌→우 배치(업스트림→코어→다운스트림→수요),
  섹터 세부 단계(EDA→소재→장비→팹리스→파운드리→메모리→OSAT) 서브 정렬,
  스테이지 레인 배경/라벨과 흐름 화살표, Companies Only 토글로 기업/클러스터 노드만 보기
- 라운드 간 지목 공개 메시지: 액터가 특정 상대(고객·공급사·타 섹터 액터)에게 공개 성명을
  보내면 다음 라운드에 수신자의 인박스로 전달되어 응답을 강제 (라운드 로그에 ✉ 표시,
  재생 시 하늘색 파티클로 시각화)
- 클러스터 노드 상세에 대표 기업(Representative Companies) 표시
- World Map 모드: 기업을 본사 국가 위치(등장방형 투영)에 배치해 지리적으로 보기
- 라운드 액터 호출 병렬 실행으로 실행 시간 단축 (`ROUND_SIM_PARALLEL`, 기본 켜짐)
- Value Chain 오프라인 내보내기: `python export_value_chain.py` → `outputs/*.html`
  (라운드 재생 포함 완전 독립 파일)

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
├─ cache/                # 실행 캐시(계산 재사용), JSON 결과는 git 제외
├─ knowledge/            # 기업 DB: 이벤트·기업 엔티티 마크다운 페이지 (wiki/)
├─ docs/                 # 설계 제안서·장애 보고서
├─ outputs/              # 저장 결과, git 제외
├─ .env.example          # 환경변수 예시
├─ requirements.txt      # Python 의존성
├─ export_entity_db.py   # 기업 DB 오프라인 스냅샷 내보내기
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
MACRO_CONTEXT_TTL_HOURS=24
BEHAVIOR_FRAMEWORK_TTL_HOURS=720
COMPANY_PROFILE_TTL_HOURS=168
EVENT_CONTEXT_TTL_HOURS=24
COMPARISON_TTL_HOURS=24
INTERACTION_GRAPH_TTL_HOURS=24
ROUND_SIMULATION_TTL_HOURS=24
SCENARIO_BRANCH_TTL_HOURS=24
OPENAI_WEB_SEARCH_TOOL=web_search_preview
OPENAI_TIMEOUT_SECONDS=120
```

중요: `.env`는 GitHub에 올리면 안 됩니다. 이미 `.gitignore`에 포함되어 있습니다.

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
  - event_context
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

오른쪽 패널은 네 개의 내부 탭으로 나뉩니다.

```text
Overview   병목, leverage shift, unknowns, legend
Scenario   Base/Upside/Downside/Shock 시나리오 상세
Round      현재 라운드 액션 로그
Node       클릭한 노드의 stage, importance, 관련 엣지
```

`Play Round`는 `round_simulation`의 다음 라운드를 재생합니다. 라운드는 기업과 시장 참여자가 서로 영향을 주고받는 순서를 표현합니다. 현재 기본 흐름은 대략 `초기 충격 → 기업 1차 대응 → 상대방 반응 → 병목/협상력 변화 → 안정화 또는 재편`입니다. 라운드 수는 스키마에서 고정하지 않고 AI가 생성하지만, 보통 4~5개 라운드가 생성됩니다.

시나리오 버튼은 다음 의미입니다.

```text
Base      기준 경로
Upside    긍정적 전개
Downside  부정적 전개
Shock     정책, 공급망, 지정학 등 외부 충격 경로
```

주의: 여러 기업을 선택한 전체 분석은 API 호출이 많을 수 있습니다. 비용을 줄이려면 같은 입력을 다시 확인할 때 `Bypass cache`를 끄고 실행합니다. 캐시가 있으면 기업별 context, simulation, comparison, graph, round, scenario 결과를 재사용할 수 있습니다.

## 7. 기업 DB (v0.2)

JSON 캐시와 기업 DB는 역할이 다릅니다. **캐시는 계산 재사용**(같은 입력이면 API
호출 생략), **기업 DB는 캐시가 못 하는 두 가지** — 어떤 문자열이 같은 대상인가
(정체성), 실행을 넘어 쌓여야 하는 지식(축적) — 를 담당합니다.

- 저장 위치: `knowledge/wiki/events/`, `knowledge/wiki/companies/` 마크다운 페이지.
  frontmatter(id·canonical·aliases·relations)가 기계용, 본문이 사람용입니다.
- **정체성**: 표기 변형이 alias로 영구 축적됩니다. "SK hynix"와 "SK하이닉스",
  같은 사건의 다른 문장이 같은 캐시 체인을 공유합니다. 유사도 판정(LLM)은
  표현당 1회만 일어나고 결과가 기록되므로 재실행 때 다시 묻지 않습니다.
- **지식**: 기업 프로필 재조사 결과가 페이지에 누적되고(스냅샷 교체 + 이력 로그),
  다음 재조사 때 "아는 것 위에서 검증·갱신"하도록 프롬프트에 동봉됩니다.
- **관계**: 실행마다 가치사슬 그래프의 기업 간 엣지(공급/의존/경쟁 + 근거)와
  이벤트 참여가 자동 기록됩니다 (본문에는 `[[id]]` 링크, 중복 제거).
- 페이지 쓰기는 전부 결정적 코드입니다(LLM이 쓰지 않음) — 축적된 내용이
  요약·통합 과정에서 변질되지 않습니다.

관리 툴 (서버 실행 중일 때):

```text
http://127.0.0.1:8765/db
```

계층 트리(지식·관계 배지, 검색), 페이지 상세(관계 클릭 이동, 출처 링크),
관계 그래프(타입별 색), 표기(alias) 등록을 지원합니다.

서버 없이 보는 스냅샷 — `outputs/entity_db_snapshot.html` 하나로 떨어지며
더블클릭으로 열립니다:

```powershell
python export_entity_db.py
```

유사도 판정이 틀렸다면 사람이 교정합니다: `/db`에서 맞는 페이지에 alias를
추가하거나, md 파일의 `aliases`를 직접 옮기면 이후 해석이 그쪽으로 갑니다.

## 8. exe 빌드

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

## 9. 테스트

수정 후에는 최소한 아래 테스트를 실행합니다.

```powershell
python -m pytest -q
```

문법 확인까지 하고 싶으면:

```powershell
python -m compileall app tests
```

## 10. 캐시와 결과 파일

캐시 위치:

```text
cache\prompt_bundles
cache\macro_contexts
cache\behavior_frameworks
cache\company_profiles
cache\event_contexts
cache\simulations
cache\comparisons
cache\interaction_graphs
cache\round_simulations
cache\scenario_branches
```

저장 결과 위치:

```text
outputs
```

캐시 JSON, 저장 결과, 로컬 실행 기록, 빌드 파일은 GitHub에 올리지 않습니다. 같은 입력을 다시 분석할 때 캐시가 사용될 수 있으며, 새 API 호출을 강제로 하고 싶으면 GUI에서 `Bypass cache and analyze again`을 선택합니다.

Web UI의 `Cache` 탭에서는 현재 저장된 캐시 목록, 생성 시각, 만료 시각, TTL, fresh/expired 상태를 확인할 수 있습니다. `View`로 캐시 JSON을 확인하고, `Delete`로 특정 캐시 파일만 삭제할 수 있습니다.

컨텍스트 캐시는 자료 성격별로 TTL을 다르게 둡니다.

```text
macro_context        기본 24시간
behavior_framework   기본 720시간
company_profile      기본 168시간
event_context        기본 24시간
final_simulation     기본 24시간
multi_company_comparison 기본 24시간
interaction_graph    기본 24시간
round_simulation     기본 24시간
scenario_branches    기본 24시간
```

최종 시뮬레이션 캐시는 context bundle hash를 포함하므로, 중간 컨텍스트가 바뀌면 이전 최종 판단을 재사용하지 않습니다. Multi-company comparison 캐시는 기업별 context와 simulation hash를 포함하므로, 개별 기업 분석 결과가 바뀌면 비교 결과도 새로 생성됩니다.

Value Chain 관련 캐시는 프롬프트/스키마 계약 버전을 hash에 포함합니다. `interaction_graph`, `round_simulation`, `scenario_branches`의 생성 규칙이 바뀌면 이전 캐시와 섞이지 않도록 새 캐시 키가 만들어집니다.

캐시 키가 사용하는 이벤트·기업의 표준 표기(canonical)는 v0.2부터 기업 DB(`knowledge/wiki/`)가 결정합니다. 표기 변형은 해당 페이지의 alias로 축적되어 같은 캐시 체인을 공유하며, `cache/event_registry.json`은 더 이상 사용하지 않습니다(레거시로 남아 있음).

## 11. Git 작업 규칙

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

## 12. 자주 생기는 문제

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

## 13. 팀 개발 메모

- 핵심 실행 흐름은 `app/core/controller.py`의 `AppController.run_simulation()`입니다.
- 컨텍스트 생성은 `app/core/prompt_builder.py`에서 관리합니다.
- 중간 자료는 macro context, behavior framework, company profile, event context로 분리됩니다.
- 최종 시뮬레이션은 `app/core/simulator.py`에서 관리합니다.
- OpenAI Responses API 호출과 streaming 처리는 `app/services/openai_client.py`에 있습니다.
- 데스크톱 UI 수정은 `app/gui/main_window.py`에서 합니다.
- Web UI 수정은 `app/web/index.html`, 서버 수정은 `app/web_server.py`에서 합니다.
- Value Chain 데이터 변환은 `app/web/value_chain_adapter.js`, 캔버스 렌더링은 `app/web/value_chain_canvas.js`에서 합니다.
- 기업 DB(엔티티 정체성·지식·관계)는 `app/core/wiki_entities.py`, 관리 툴 UI는 `app/web/entity_db.html`, API는 `app/web_server.py`의 `/api/db/*`에서 관리합니다.
