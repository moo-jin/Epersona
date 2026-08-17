# 웹 배포 (Railway)

발표/심사 기간(~9월 중순) 동안 온라인 전시 체험관 iframe에 임베드하기 위한 배포 절차.
데모 리플레이는 누구나 무료로 볼 수 있고, 실제 시뮬레이션 실행("시뮬레이션 시작")만
비밀번호로 막혀 있다 — 자세한 이유는 커밋 로그(`3286353`) 참고.

## 1. Railway 프로젝트 생성

1. [railway.com](https://railway.com) 가입 → New Project → Deploy from GitHub repo
2. `Epersona` 레포 연결, 배포 브랜치로 `lhs_integration` 선택 (main 머지 여부와 무관하게 배포 가능)
3. Railway의 빌드 시스템은 **Railpack**이다 (예전 Nixpacks 아님). `railway.json`이 시작 명령(`python -m app.web_server`)을 지정하지만, **설치 명령은 파일로 못 넣고 환경변수로만 지정 가능**하므로 2번의 `RAILPACK_INSTALL_CMD`를 반드시 등록해야 한다 — 안 하면 `requirements.txt`(PySide6 포함, 데스크톱 GUI용)를 그대로 설치하려다 빌드가 느려지거나 실패할 수 있다.

## 2. 환경변수 등록 (Settings → Variables)

| 변수 | 값 | 필수 여부 |
|---|---|---|
| `OPENAI_API_KEY` | 실제 OpenAI 키 | **필수** — 없으면 모든 실행이 실패 |
| `EPERSONA_RUN_PASSWORD` | 팀이 정한 비밀번호 | **필수** — 없으면 실제 실행이 아무나 가능해짐 (데모는 이 값과 무관하게 항상 열려있음) |
| `EPERSONA_DATA_ROOT` | `/data` | **필수** — 3번의 볼륨 마운트 경로와 반드시 일치해야 함 |
| `RAILPACK_INSTALL_CMD` | `pip install -r requirements-web.txt` | **필수** — 안 넣으면 GUI용 무거운 의존성까지 설치하려다 빌드가 깨질 수 있음 |
| `EPERSONA_COMPANY_PARALLELISM` | `2` | 권장 — 최소 사양 인스턴스에서 동시 기업 시뮬레이션 부담을 줄임 (기본값 4) |
| `OPENAI_BASE_URL` 등 나머지 | (로컬 `.env`와 동일하게 필요한 것만) | 선택 |

`.env` 파일 자체는 올리지 않는다 — 값만 Railway 대시보드에 옮겨 적는다.
변수를 저장하면 Railway가 자동으로 재배포한다.

## 3. 영구 볼륨 (Settings → Volumes)

- 볼륨 생성 → 마운트 경로 `/data`
- 이 경로가 2번의 `EPERSONA_DATA_ROOT`와 같아야 캐시(`cache/`)와 세계 기록(`outputs/sessions/`)이 재배포해도 유지된다. 안 맞추면 배포할 때마다 전부 초기화됨.
- 예시 시나리오(`demo_scenarios/`)는 코드에 포함돼 있어 볼륨과 무관하게 항상 유지된다.

## 4. 배포 및 확인

1. Deploy 클릭 → Railway가 무료 서브도메인 발급 (`xxx.up.railway.app`)
2. 발급된 URL로 접속해 데모 하나 재생 → 정상 표시되는지 확인
3. "시뮬레이션 시작" 눌러서 비밀번호 프롬프트가 뜨는지, 맞는 비밀번호 입력 시 정상 실행되는지 확인
4. 전시관 운영진에게 제출할 iframe 테스트: 아무 페이지에 `<iframe src="https://xxx.up.railway.app"></iframe>` 넣어보고 화면이 뜨는지 확인 (막히면 `Content-Security-Policy: frame-ancestors *` 헤더가 응답에 있는지 브라우저 개발자도구 Network 탭에서 재확인)

## 5. 이후 수정 반영

`git push origin lhs_integration` → Railway가 자동으로 다시 빌드·배포 (보통 1~2분). 재배포 순간 서버가 잠깐 재시작되니, 사람이 몰릴 시간대는 피해서 push할 것.

## 6. 비용 관리

- OpenAI 대시보드에서 예산 알림(budget alert) 설정 — 심사 기간 내내 켜둘 것이므로 필수 안전장치
- Railway 사용량은 대시보드에서 실시간 확인 가능. 최소 사양(0.25~0.5 vCPU)으로 시작했고, 심사 중 응답이 느리면 사양을 올리는 것도 고려
