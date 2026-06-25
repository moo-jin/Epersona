# Corporate Persona Simulator v0.1

기업명과 이벤트를 입력하면 OpenAI GPT API 기반으로 기업 대응 시뮬레이션을 생성하는 Windows 데스크톱 앱입니다.

## 주요 기능

- 기업 preset 버튼 선택: `NVIDIA`, `SK hynix`, `Samsung Electronics`, `TSMC`, `Google`, `Microsoft`, `Apple`
- 이벤트/시나리오 입력
- GPT web search 기반 prompt bundle 생성
- 기업 대응 시뮬레이션 JSON 생성
- 읽기 쉬운 Markdown 보고서 표시
- Prompt / JSON / Evidence 탭 제공
- Markdown, Prompt Bundle, JSON 저장
- 동일 입력에 대한 24시간 local cache
- OpenAI API timeout 기본 120초

## 빠른 실행

이미 빌드된 exe는 아래 경로에 있습니다.

```text
C:\Users\KBS\Desktop\Epersona\dist\CorporatePersonaSimulator.exe
```

더블클릭해서 실행하면 됩니다.

## 처음 설정

프로젝트 폴더:

```text
C:\Users\KBS\Desktop\Epersona
```

`.env` 파일을 만들고 OpenAI API 키를 넣어야 합니다.

```env
OPENAI_API_KEY=your_api_key_here
DEFAULT_MODEL=gpt-5.4-mini
HIGH_QUALITY_MODEL=gpt-5.5
CACHE_TTL_HOURS=24
OPENAI_WEB_SEARCH_TOOL=web_search_preview
OPENAI_TIMEOUT_SECONDS=120
```

`.env.example` 파일을 복사해서 `.env`로 만들어도 됩니다.

```powershell
Copy-Item .env.example .env
```

## GUI 사용법

1. 프로그램을 실행합니다.
2. `Company presets`에서 기업 버튼을 선택합니다.
3. `Event or scenario`에 분석할 이벤트를 입력합니다.
4. 분석 모드를 선택합니다.
   - `Fast / Low-cost`: 빠르고 저렴한 기본 모드
   - `High-quality`: 더 깊은 분석 모드
5. 필요하면 옵션을 선택합니다.
   - `Bypass cache and analyze again`: 기존 cache를 무시하고 다시 분석
   - `Force English output`: 결과를 영어로 출력
6. `Run Analysis` 버튼을 누릅니다.
7. 진행 상태는 `Step 1/2`, `Step 2/2`, 경과 시간, progress bar로 표시됩니다.

## 출력 탭 설명

- `Report`: 사람이 읽기 쉬운 Markdown 보고서
- `Prompt`: GPT 시뮬레이션에 사용된 prompt bundle JSON
- `JSON`: prompt bundle과 simulation response를 포함한 전체 구조화 결과
- `Evidence`: web search 기반 근거 요약과 unknowns

## 저장 방법

분석이 완료되면 아래 버튼이 활성화됩니다.

- `Save Markdown`: 보고서를 `.md` 파일로 저장
- `Save Prompt`: prompt bundle만 `.json` 파일로 저장
- `Save JSON`: 전체 결과를 `.json` 파일로 저장

## 개발 모드 실행

의존성을 설치합니다.

```powershell
pip install -r requirements.txt
```

개발 모드로 실행합니다.

```powershell
python -m app.main
```

## exe 다시 빌드

```powershell
.\build_exe.bat
```

또는 직접 실행:

```powershell
pyinstaller --onefile --windowed app/main.py --name CorporatePersonaSimulator --noconfirm
```

빌드 결과:

```text
dist\CorporatePersonaSimulator.exe
```

## 테스트

```powershell
python -m pytest -q
```

## Cache 위치

```text
cache\prompt_bundles
cache\simulations
```

동일한 company, event, mode, language 조합은 기본 24시간 동안 cache를 사용합니다.

## 오래 걸리거나 멈춘 것처럼 보일 때

이 앱은 OpenAI API와 web search를 사용하므로 네트워크/API 상태에 따라 시간이 걸릴 수 있습니다.

- 기본 timeout은 120초입니다.
- 120초를 넘기면 timeout 에러가 표시됩니다.
- 너무 오래 걸리면 이벤트 설명을 짧게 줄이거나 `Fast / Low-cost` 모드를 사용하세요.
- 같은 입력을 다시 분석할 때 새 결과가 필요하면 `Bypass cache and analyze again`을 켜세요.

## 프로젝트 구조

```text
app/
  main.py
  gui/main_window.py
  core/controller.py
  core/prompt_builder.py
  core/simulator.py
  core/formatter.py
  core/schemas.py
  services/openai_client.py
  utils/file_utils.py
  utils/errors.py
tests/
cache/
outputs/
dist/
```
