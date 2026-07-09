# VNRPS

Visual Novel Role Playing Service — 로컬 환경에서 돌아가는 비주얼 노벨 롤플레이 프레임워크.

자기 하드웨어에 직접 설치해서, 자신의 LLM API 키·TTS 보이스·이미지 생성 모델·캐릭터로
채워 넣어 쓰는 것을 목표로 합니다. 캐릭터/페르소나 콘텐츠는 이 리포에 포함되어 있지
않습니다 — 아래 [캐릭터 만들기](#4-캐릭터-만들기) 참조.

## 1. 사전 준비

VNRPS 자체는 백엔드(FastAPI) + 프론트엔드(React)지만, 다음 외부 서비스를 각자
별도로 설치해서 로컬에 띄워야 합니다. 전부 로컬(127.0.0.1) 실행을 전제로 합니다.

| 서비스 | 역할 | 기본 포트 |
| --- | --- | --- |
| [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | 이미지 생성 (SDXL 등, GPU 권장) | 8188 |
| [GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS) | TTS (보이스 클론) | 9880 |
| [Ollama](https://ollama.com/) | 씬 요약용 로컬 LLM (Gemma 등) | 11434 |

LLM 답변 생성은 Anthropic Claude API 또는 Google Gemini API를 사용합니다 (클라우드,
API 키 필요). 로컬 LLM으로 완전 대체하는 것은 현재 지원 범위 밖입니다.

추가로 필요한 것: Python 3.11+, Node.js 18+.

## 2. 백엔드 설정

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -e ".[dev]"
```

## 3. 프론트엔드 설정

```bash
cd frontend
npm install
```

## 4. 캐릭터 만들기

`stories/` 폴더는 이 리포에 포함되어 있지 않습니다 (캐릭터·페르소나는 개인 창작물이라
git 추적 대상이 아님). `templates/story_example/`를 복사해서 시작하세요.

```bash
cp -r templates/story_example stories/example_character
```

`stories/example_character/` 안의 `<>` 표시된 자리를 채우면 됩니다. 각 파일의 역할은
`templates/story_example/README.md`를 참조하세요. 완성 후 폴더명을 바꾸고 싶다면
`config.yaml`의 `story.active` 값도 함께 바꿔주세요.

## 5. 환경 설정

리포 루트에 두 파일을 준비합니다 (둘 다 `.gitignore` 처리되어 있어 git에는 올라가지
않습니다).

```bash
cp .env.example .env
cp config.yaml.example config.yaml
```

- **`.env`** — `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` 채우기
- **`config.yaml`** — 최소한 다음 두 가지는 필수로 채워야 정상 동작합니다:
  - `tts.ref_audio_path` / `tts.prompt_text` — 본인이 준비한 GPT-SoVITS 보이스 클론
    레퍼런스 오디오 + 그 스크립트. 비워두면 TTS 없이 텍스트만으로 동작합니다.
  - `backend/vnrps/image/workflows/sdxl_anime.json`의 `ckpt_name` — 본인 ComfyUI에
    설치된 SDXL 체크포인트 파일명으로 직접 수정 (상세: 같은 폴더의 `README.md`)

나머지 항목(`ollama.model` 등)은 기본값으로도 동작하며, 필요할 때만 바꾸면 됩니다.

### Windows에서 한 번에 실행 (선택)

ComfyUI/GPT-SoVITS/Ollama/백엔드/프론트엔드를 한 번에 띄우고 종료 시 정리까지
해주는 launcher가 있습니다.

```bash
cp paths.local.ps1.example paths.local.ps1
# paths.local.ps1을 열어 ComfyUI/GPT-SoVITS/Ollama 설치 경로를 채운 뒤
start-vnrps.bat
```

Windows가 아니거나 launcher를 안 쓰고 싶다면, 위 3개 외부 서비스를 각자 실행한 뒤
아래처럼 직접 기동하면 됩니다.

```bash
# backend/
uvicorn vnrps.main:app --host 127.0.0.1 --port 8000 --reload

# frontend/
npm run dev
```

프론트엔드는 `http://127.0.0.1:5173`에서 접속합니다.

## 6. 이 리포에 포함되지 않은 것

| 항목 | 이유 |
| --- | --- |
| `stories/` (캐릭터·페르소나 콘텐츠) | 개인 창작물. `templates/story_example/`로 대체 |
| `.claude/`, `CLAUDE.md` | 내부 개발 워크플로/에이전트 지시문. `templates/agents_example/`에 익명화 버전 제공 |
| 실제 TTS 보이스 자산, ComfyUI 체크포인트 | 각자 준비 필요 (라이선스가 배포자마다 다름) |

프레임워크 설계(아키텍처·API 계약)는 `ARCHITECTURE.md` / `API_SPEC.md` / `UI_SPEC.md` /
`SPEC.md`에 공개되어 있습니다.

## License

[MIT](LICENSE)
