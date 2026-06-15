# QA 리포트 — {phase} / {대상 파일}

- **실행 일시**: {YYYY-MM-DD HH:MM}
- **대상 테스트케이스**: `docs/testcase/{phase}/{file}.md`
- **실행 에이전트**: qa-agent
- **백엔드 로그**: `logs/qa/backend_{ts}.log`
- **프론트 로그**: `logs/qa/frontend_{ts}.log`
- **Playwright 스크린샷**: `logs/qa/shots/` (FAIL 항목만)

---

## 1. 집계

| 결과 | 개수 |
| --- | --- |
| PASS | 0 |
| FAIL | 0 |
| BLOCKED | 0 |
| SKIP (MANUAL) | 0 |
| SKIP (전제 미충족) | 0 |
| **합계** | 0 |

### 사전 점검 (헬스체크)

| 서비스 | 상태 |
| --- | --- |
| 백엔드 :8000 | ✅ / ❌ |
| 프론트 :5173 | ✅ / ❌ |
| ComfyUI :8188 | ✅ / ❌ |
| GPT-SoVITS :9880 | ✅ / ❌ |
| Ollama :11434 | ✅ / ❌ |

---

## 2. FAIL / BLOCKED 상세 (수정 필요 항목)

> 메인 에이전트가 이 섹션을 읽고 사용자에게 요약 + 디스패치 결정.

### TC-XXX-NN — {제목}  ❌ FAIL

- **유형**: `AUTO:UI`
- **기대 (SoT)**: {SPEC/UI_SPEC/API_SPEC 인용 + 기대 동작}
- **실제 관측**: {실제 동작}
- **재현 단계**:
  1. ...
- **증거**:
  - SSE/HTTP: ```{페이로드 또는 응답코드}```
  - 로그: ```{logs/qa/*.log 발췌}```
  - 스크린샷: `logs/qa/shots/TC-XXX-NN.png`
- **추정 원인**: {1줄, 단정 금지}
- **추정 디스패치 대상**: `frontend-agent` / `backend-agent` / ... (README §5 매핑)
- **드리프트 분류**: 구현 누락 / 임의 변경 / SoT 위반 / 외부 서비스

---

## 3. PASS 항목 (요약)

- TC-XXX-NN ✅, TC-XXX-NN ✅, ...

## 4. SKIP 항목

| TC | 사유 |
| --- | --- |
| TC-XXX-NN | MANUAL — 사용자 확인 필요 ({무엇을 확인}) |
| TC-XXX-NN | 전제 미충족 — {서비스} 미기동 |

---

## 5. 메인 에이전트용 요약 (반환 메시지에 그대로 사용)

- **핵심 FAIL N건**: {한 줄씩}
- **사용자 확인 필요(MANUAL) M건**: {한 줄씩}
- **권장 디스패치 순서**: {예: backend-agent(API 계약) → frontend-agent(UI 드리프트)}
