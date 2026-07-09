# assets/backgrounds/

작품 배경 이미지 보관 폴더.
직접 배치하거나 ComfyUI 생성 이미지를 저장하세요.

## 파일 목록 (예시)

- `cover.png` — 작품 카드 썸네일 (meta.yaml의 cover_image가 참조)
- 그 외 자주 등장하는 장소별 이미지 (worldbuilding.md §3 참조)

## 사용 방법

1. ComfyUI에서 원하는 배경 이미지 생성 후 본 폴더에 저장
2. `meta.yaml`의 `cover_image` 또는 각 씬의 `[CREATE_IMG]` 프롬프트와 연결
3. EpisodeCard 썸네일은 `cover.png`를 기본값으로 사용 (UI_SPEC §6.13)
