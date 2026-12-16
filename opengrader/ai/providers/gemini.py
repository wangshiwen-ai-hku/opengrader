import os
import json
import time
from pathlib import Path
from typing import Dict, Any, List, Optional
from .base import BaseAIProvider

class GeminiProvider(BaseAIProvider):
    """
    Google Gemini multimodal provider (Gemini 2.5 Flash, 1.5 Pro, 2.0 Flash).
    Supports either direct AI Studio API key or Google Cloud Vertex AI credentials.
    """
    def __init__(self, model_name: str = "gemini-3.5-flash", api_key: Optional[str] = None):
        super().__init__(model_name=model_name, api_key=api_key or os.environ.get("GEMINI_API_KEY"))
        self._client = None

    def _find_service_account(self) -> Optional[Path]:
        env_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        if env_path and Path(env_path).is_file():
            return Path(env_path)
        
        # Check standard locations
        from .. import config
        for p in (config.APP_DIR / "credentials.json", config.WORK_DIR / "credentials.json"):
            if p.is_file():
                return p
        
        for p in sorted(config.APP_DIR.glob("*.json")):
            if p.name == "grades_data.json" or p.stat().st_size > 2_000_000:
                continue
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:3000]
                if '"private_key"' in head and '"project_id"' in head:
                    return p
            except OSError:
                continue
        return None

    def _get_client(self):
        if self._client is not None:
            return self._client

        from google import genai
        from google.genai import types

        # Priority 1: Direct API Key (AI Studio, or Vertex AI Express Mode if GOOGLE_GENAI_USE_VERTEXAI=true)
        if self.api_key:
            use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in ("1", "true", "yes")
            self._client = genai.Client(
                api_key=self.api_key,
                vertexai=use_vertex if use_vertex else None,
                http_options=types.HttpOptions(
                    headers={"User-Agent": "opengrader-app"},
                    timeout=120000
                )
            )
            return self._client

        # Priority 2: Service account credentials (Vertex AI)
        sa_path = self._find_service_account()
        if sa_path:
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(sa_path.resolve())
            project = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
            if not project:
                try:
                    data = json.loads(sa_path.read_text(encoding="utf-8"))
                    project = str(data.get("project_id", "")).strip()
                except Exception:
                    pass

            location = os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
            self._client = genai.Client(
                vertexai=True,
                project=project,
                location=location,
                http_options=types.HttpOptions(
                    headers={"User-Agent": "opengrader-app"},
                    timeout=120000
                )
            )
            return self._client

        raise RuntimeError(
            "Gemini credentials not found. Either set GEMINI_API_KEY in .env, "
            "or set GOOGLE_APPLICATION_CREDENTIALS to your service account JSON."
        )

    def grade_submission(
        self,
        student_info: Dict[str, Any],
        question_images: List[bytes],
        solution_images: List[bytes],
        student_images: List[bytes],
        prompt: str,
        max_retries: int = 3
    ) -> Dict[str, Any]:
        from google.genai import types

        client = self._get_client()

        # Build parts
        contents = []
        for i, img_bytes in enumerate(question_images):
            contents.append(f"=== ASSIGNMENT QUESTION PAPER (Page {i + 1}) ===")
            contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

        for i, img_bytes in enumerate(solution_images):
            contents.append(f"=== OFFICIAL SOLUTION KEY (Page {i + 1}) ===")
            contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

        for i, img_bytes in enumerate(student_images):
            contents.append(f"=== STUDENT SUBMISSION PAGE {i + 1} of {len(student_images)} ===")
            contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

        contents.append(prompt)

        last_exc = None
        for attempt in range(1, max_retries + 1):
            try:
                res = client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        http_options=types.HttpOptions(
                            headers={"User-Agent": "opengrader-app"},
                            timeout=120000
                        )
                    )
                )
                if not res or not res.text:
                    raise ValueError("Gemini returned empty response")
                return self.safe_parse_json(res.text)
            except Exception as e:
                last_exc = e
                err_str = str(e)
                print(f"❌ [Gemini {self.model_name}] 错误 (尝试 {attempt}/{max_retries}) [{student_info.get('name')}]: {err_str}")
                if attempt < max_retries:
                    wait_sec = min(30, 6 * attempt)
                    time.sleep(wait_sec)
                else:
                    raise last_exc
