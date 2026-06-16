"""ComfyUI Image Adapter — SDXL 이미지 생성 (API_SPEC §7.4).

POST /prompt → prompt_id 수령 → /history/{prompt_id} 폴링 → /view로 이미지 다운로드.
워크플로우 JSON 노드 "6"."inputs"."text"의 __POSITIVE_PROMPT_PLACEHOLDER__를
[CREATE_IMG: <prompt>]의 prompt로 동적 교체.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path

import httpx

_PLACEHOLDER = "__POSITIVE_PROMPT_PLACEHOLDER__"
_DEFAULT_WORKFLOW = Path(__file__).parent / "workflows" / "sdxl_anime.json"


@dataclass(frozen=True)
class GeneratedImage:
    image_b64: str
    prompt: str
    format: str = "png"
    width: int = 1024
    height: int = 1024


class ComfyUIAdapter:
    """ComfyUI 비동기 이미지 생성.

    워크플로우 JSON을 로드하여 프롬프트를 주입한 뒤 POST /prompt로 큐잉.
    /history/{prompt_id} 폴링으로 완료 대기 후 /view로 이미지 다운로드.
    """

    def __init__(
        self,
        host: str | None = None,
        workflow_path: str | Path | None = None,
        prompt_node_id: str = "6",
        timeout: float = 60.0,
        poll_interval: float = 0.5,
    ) -> None:
        self._host = host or os.environ.get("COMFYUI_HOST", "http://127.0.0.1:8188")
        self._workflow_path = Path(workflow_path) if workflow_path else _DEFAULT_WORKFLOW
        self._prompt_node_id = prompt_node_id
        self._timeout = timeout
        self._poll_interval = poll_interval
        self._workflow_cache: dict | None = None

    def _load_workflow(self) -> dict:
        if self._workflow_cache is None:
            with open(self._workflow_path, encoding="utf-8") as f:
                self._workflow_cache = json.load(f)
        return json.loads(json.dumps(self._workflow_cache))

    async def generate(self, prompt: str) -> GeneratedImage:
        workflow = self._load_workflow()

        node = workflow[self._prompt_node_id]
        node["inputs"]["text"] = node["inputs"]["text"].replace(_PLACEHOLDER, prompt)

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._host}/prompt",
                json={"prompt": workflow},
            )
            resp.raise_for_status()
            prompt_id = resp.json()["prompt_id"]

            while True:
                history_resp = await client.get(f"{self._host}/history/{prompt_id}")
                history_resp.raise_for_status()
                data = history_resp.json()

                if prompt_id in data:
                    status = data[prompt_id].get("status", {})
                    if status.get("status_str") == "error":
                        raise RuntimeError(
                            f"ComfyUI generation failed: {status.get('messages', '')}"
                        )
                    if status.get("completed", False) or "outputs" in data[prompt_id]:
                        outputs = data[prompt_id].get("outputs") or {}
                        # PEP 479: async 함수 안에서 next(iter(...)) 가 StopIteration을
                        # raise하면 "coroutine raised StopIteration" RuntimeError로 변환됨.
                        # 빈 outputs / images 누락 케이스를 명시 처리.
                        node_output = None
                        for value in outputs.values():
                            images = (value or {}).get("images") or []
                            if images:
                                node_output = images[0]
                                break
                        if node_output is None:
                            # 폴링 중 일시적으로 outputs가 비어있을 수 있어 계속 폴링
                            await asyncio.sleep(self._poll_interval)
                            continue
                        image_info = node_output
                        img_resp = await client.get(
                            f"{self._host}/view",
                            params={
                                "filename": image_info["filename"],
                                "subfolder": image_info.get("subfolder", ""),
                                "type": "output",
                            },
                        )
                        img_resp.raise_for_status()
                        return GeneratedImage(
                            image_b64=base64.b64encode(img_resp.content).decode(),
                            prompt=prompt,
                        )
                await asyncio.sleep(self._poll_interval)

    async def health_check(self) -> dict:
        """GET /system_stats."""
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{self._host}/system_stats")
                if resp.status_code == 200:
                    return {"status": "ok", "stats": resp.json()}
                return {"status": "error", "status_code": resp.status_code}
        except httpx.ConnectError:
            return {"status": "error", "message": "ComfyUI not running"}
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
