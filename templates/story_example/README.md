# story_example — 캐릭터 제작 템플릿

VNRPS는 캐릭터(스토리) 콘텐츠를 코드와 분리된 `stories/{story_id}/` 폴더로 관리합니다.
이 템플릿은 그 폴더 구조와 각 파일의 최소 스키마를 보여주는 빈 골격입니다.

## 사용 방법

1. 이 폴더 전체를 `stories/{your_story_id}/`로 복사
2. `meta.yaml`의 `story_id`를 폴더명과 동일하게 수정
3. `<> ` 표시된 자리를 캐릭터에 맞게 채움
4. `characters/example_state.yaml` → `characters/{character_id}_state.yaml`로 파일명 변경
5. `assets/backgrounds/cover.png` 등 필요한 이미지 준비 (직접 그리거나 ComfyUI로 생성)

## 파일별 역할

| 파일 | 역할 |
| --- | --- |
| `meta.yaml` | 카탈로그 메타 + 시작 씬 |
| `persona.yaml` | 시스템 프롬프트 본체 (성격·제약·출력 규칙) |
| `worldbuilding.md` | 세계관·관계·장소 설정 (사람이 읽는 참고 문서) |
| `stages.yaml` | 호감도/굴복도 게이지 + 6단계 허용·금지 정의 |
| `characters/{id}_state.yaml` | 세션 시작 시 relations/goals 초기 시드값 |
| `scenes/opening_default.md` | 시작 씬 보관용 사본 (백엔드 미사용, meta.yaml이 실사용) |
| `user_note.md` | LLM에 추가 주입되는 사용자 직접 지침 |
| `assets/` | 배경·컷인 이미지 |

## content_rating: adult로 설정할 경우

`persona.yaml`의 Hard Limits 섹션과 `stages.yaml`의 단계별 forbidden 목록은
어떤 단계에서도 해제되지 않는 절대 하한선으로 유지하세요. VNRPS 프레임워크는
콘텐츠 등급 자체를 강제하지 않으며, 정책 수립과 준수는 전적으로 캐릭터
제작자(당신) 책임입니다.
