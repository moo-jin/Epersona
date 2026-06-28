# Corporate Persona Simulator v0.1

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
  - Interactions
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

Web UI에서는 기업 프리셋을 여러 개 선택할 수 있습니다. 두 개 이상 선택한 상태로 실행하면 각 기업의 단독 대응을 먼저 생성한 뒤 `Comparison` 탭에 기업 간 상대적 포지션, 장점, 취약점, 예상 첫 행동, 협상력, 공통 병목을 비교합니다. 이후 `Interactions` 탭에는 기업/공급사/고객/병목 관계 그래프, `Rounds` 탭에는 라운드별 시장 상호작용, `Scenarios` 탭에는 base/upside/downside/shock 시나리오 분기가 표시됩니다. `Quality` 탭은 evidence 수, relevance, missing URL, unknowns, 중복 출처를 바탕으로 로컬 데이터 품질 점수를 보여줍니다. `History` 탭은 로컬 실행 기록의 생성 시각, 기업, 이벤트, 결과 종류, 품질 점수, 캐시 hit 여부를 보여줍니다.

## 6. exe 빌드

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

## 7. 테스트

수정 후에는 최소한 아래 테스트를 실행합니다.

```powershell
python -m pytest -q
```

문법 확인까지 하고 싶으면:

```powershell
python -m compileall app tests
```

## 8. 캐시와 결과 파일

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

## 9. Git 작업 규칙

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

## 10. 자주 생기는 문제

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

## 11. 팀 개발 메모

- 핵심 실행 흐름은 `app/core/controller.py`의 `AppController.run_simulation()`입니다.
- 컨텍스트 생성은 `app/core/prompt_builder.py`에서 관리합니다.
- 중간 자료는 macro context, behavior framework, company profile, event context로 분리됩니다.
- 최종 시뮬레이션은 `app/core/simulator.py`에서 관리합니다.
- OpenAI Responses API 호출과 streaming 처리는 `app/services/openai_client.py`에 있습니다.
- 데스크톱 UI 수정은 `app/gui/main_window.py`에서 합니다.
- Web UI 수정은 `app/web/index.html`, 서버 수정은 `app/web_server.py`에서 합니다.
