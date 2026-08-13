# LLM Wiki 첫 실행 보고서

> 실행일: 2026-08-04 · 브랜치: `mj_wiki` (`88470fe` + 백필 보완) · 작성: 자동 분석
>
> 엔티티 계층(`app/core/wiki_entities.py`) 도입 후 첫 실제 파이프라인 실행.
> 이벤트: "HBM super supply" · 기업 8개 · fast 모드 · 2라운드

---

## 1. 실행 요약

| 항목 | 값 |
|---|---|
| 소요 시간 | 141.7초 |
| API 호출 | **29콜** (상류 전체 캐시 히트 덕에 최소화) |
| 상류 캐시 히트 | macro 9/9 · behavior 9/9 · 프로필 8/8 · 이벤트 컨텍스트 8/8 · **시뮬레이션 8/8** |
| 재생성된 계층 | 콘센서스 2건 미스 → 그 해시가 하류 키에 연쇄되어 comparison·graph·rounds·scenarios 재생성 (해시 체인이 설계대로 동작) |
| 생성된 위키 페이지 | **18개** — 이벤트 1 + 기업 17 |
| 검증 실패 | 0회 |

시뮬레이션 8건이 전부 캐시 히트한 것이 핵심이다 — 이벤트 정체성이 위키 페이지로
확립되면서 canonical 문자열이 안정됐고, 기존 JSON 캐시 키가 그대로 유효했다
(전량 무효화 없이 전환 성공).

---

## 2. 생성된 파일 구조

```
knowledge/wiki/
├─ events/
│  └─ hbm-super-supply.md          ← 이벤트 정체성 (alias 축적의 앵커)
└─ companies/                       ← 17개 기업 페이지
   ├─ [지식 백필 완료 — 8개: 선택 기업]
   │   sk-hynix.md (4.8KB) · tsmc-00fb5022.md (4.9KB) · nvidia.md (2.8KB)
   │   samsung-electronics.md · micron-technology.md · broadcom.md
   │   amd-0fd3e4e7.md · advanced-semiconductor-engineering.md
   └─ [정체성만 — 9개: 생태계 클러스터 멤버]
       alphabet.md · amazon.md · microsoft.md            (software_services)
       nextera-energy.md · duke-energy.md · consolidated-edison.md (utilities)
       aecom-0ac534ed.md · fluor-corporation.md · quanta-services.md (capital_goods)
```

### 페이지 구조 (공통)

```markdown
---
id: "sk-hynix"                    ← 캐시 키의 정체성 앵커
canonical: "SK hynix"             ← 파이프라인이 사용하는 표준 표기
aliases: ["SK hynix"]             ← 표기 변형이 여기 누적됨
as_of: "2026-08-03"               ← 지식 신선도
---
# SK hynix
## 프로필 (as of ...)             ← 재조사마다 교체되는 스냅샷 (출처 링크 포함)
## 관찰 기록                       ← 실행마다 한 줄씩 누적되는 이력
```

---

## 3. 이벤트 페이지 — `events/hbm-super-supply.md`

```markdown
id: "hbm-super-supply"
canonical: "HBM super supply"
aliases: ["HBM super supply"]
```

- 이 페이지가 **캐시 분기 버그(08-04 실측)의 방어선**이다: 이후 어떤 표현이
  유사도 판정으로 이 사건과 동일 판정되면 `aliases`에 영구 기록되어, 같은
  질문을 다시 LLM에 묻지 않고 같은 캐시 체인으로 직행한다.
- 현재 본문은 제목뿐 — 사건 지식(전개 요약, 관련 시뮬레이션 링크) 축적은
  다음 단계 과제.

---

## 4. 기업 페이지 — 지식 백필된 8개

JSON 프로필 캐시(위키 도입 전 축적분)가 결정적 코드로 페이지에 백필됐다.
LLM 개입 없이 0콜. 각 페이지의 핵심 필드:

| 기업 | 시장 지위 | 경영 기질 (프로필에서 발췌) | 크기 |
|---|---|---|---|
| **SK hynix** | leader | 공격적 역주기 캐파 투자자; 프리미엄 메모리 가격 주도 | 4.8KB |
| **TSMC** | leader | 공격적 장기 캐파·R&D 투자자; 가격 주도자 | 4.9KB |
| **ASE** | leader | 선단 패키징에 공격적 캐파 투자; 범용재는 가격 추종 | 3.0KB |
| **AMD** | challenger | 공격적 제품 사이클 투자자; 성숙 PC 칩은 가격 추종 | 2.8KB |
| **Broadcom** | leader | 공격적·고도로 규율된 자본 배분가; 인프라 가격 주도 | 2.8KB |
| **NVIDIA** | leader | 공격적 플랫폼 투자자; AI 가속기 가격 주도 | 2.8KB |
| **Samsung** | leader | 공격적 초장기 기술 투자자; 메모리는 가격·규모 주도 | 2.7KB |
| **Micron** | leader | 기술 주도 공격적 캐파 투자자; 가격 규율 유지 | 2.5KB |

내용 품질 참고 (SK hynix 페이지 발췌):

> - **점유율 추정**: 2025년 DRAM 매출 기준 약 30% 중반, HBM 출하 기준 약 60%+
> - **위기 대응 이력**: 2020–2021 칩 부족: 타이트한 공급의 수혜, 고부가 수요
>   우선 배정으로 마진 확대 / 2024–2025 AI 붐: HBM·서버 메모리로 믹스 전환,
>   DRAM 리더십 회복 / 2026: capex 가이던스 상향
> - 모든 항목에 출처 링크(news.skhynix.com, sec.gov, trendforce.com 등) 유지

**이 8개 페이지는 다음 재조사부터 `prior_knowledge`로 조사 프롬프트에 동봉된다**
— "아는 것을 재발견하지 말고 검증·갱신하라". 축적이 시작된 상태.

---

## 5. 기업 페이지 — 정체성만 확립된 9개

생태계 클러스터의 대표 기업들. 프로필 조사가 돈 적 없어 지식은 비어 있지만,
**정체성 앵커(id + canonical + alias)는 확보**됐다:

| 클러스터 | 기업 |
|---|---|
| software_services | Alphabet · Amazon · Microsoft |
| utilities | NextEra Energy · Duke Energy · Consolidated Edison |
| capital_goods | AECOM · Fluor Corporation · Quanta Services |

이후 이들이 선택 기업으로 등장하는 실행에서 프로필이 조사되면 같은 페이지에
지식이 채워진다 — 파일이 곧 축적의 자리다.

---

## 6. 파일명 규칙 메모

- 기본: ASCII 슬러그 (`sk-hynix`, `nvidia`)
- 짧은 이름(6자 미만 슬러그)은 충돌 방지 해시 접미: `amd-0fd3e4e7`, `tsmc-00fb5022`, `aecom-0ac534ed`
- 비라틴 텍스트는 해시 폴백 (한국어 이벤트도 안전)

---

## 7. 확인된 것 / 남은 것

**이번 실행으로 확인:**
- ✅ 이벤트 정체성 페이지 생성·해석 (기존 캐시 키와 호환 — 시뮬레이션 8/8 히트)
- ✅ 기업 17개 정체성 확립, 8개 지식 백필 (0콜, 결정적)
- ✅ 관찰 기록 로그 시작 ("캐시된 프로필 백필" 1줄씩)
- ✅ 검증 실패 0회, 테스트 82/82

**다음 단계:**
1. 이벤트 페이지 본문에 사건 지식 축적 (실행 요약·시뮬레이션 링크)
2. probe UI에 "아는 기업 / 신규 기업" 표시 (제안서 §6의 첫 노출 지점)
3. 콘센서스 2건이 캐시 미스가 된 원인 확인 (하류 재생성 29콜의 근원)
4. `knowledge/` 커밋 정책 결정 — 팀 공유(git) vs 로컬 (제안서 §7-2 논의 사항)
