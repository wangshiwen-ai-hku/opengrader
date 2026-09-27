import os
import base64
import time
from typing import Dict, Any, List, Optional
import httpx
from .base import BaseAIProvider

class ClaudeProvider(BaseAIProvider):
    """
    Anthropic Claude Multimodal Provider (Claude 3.5 Sonnet, Claude 3.5 Haiku).
    """
    def __init__(self, model_name: str = "claude-3-5-sonnet-20241022", api_key: Optional[str] = None):
        super().__init__(
            model_name=model_name,
            api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"),
            base_url=os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1")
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
        if not self.api_key:
            raise RuntimeError(
                "Anthropic API key not found. Please set ANTHROPIC_API_KEY in .env or system environment."
            )

        content_blocks: List[Dict[str, Any]] = [
            {"type": "text", "text": "Below are the reference Question Paper, Official Solution Key, and Student Handwritten Submission Pages:"}
        ]

        # Question images
        for i, img in enumerate(question_images):
            b64 = base64.b64encode(img).decode("utf-8")
            content_blocks.append({"type": "text", "text": f"=== ASSIGNMENT QUESTION PAPER (Page {i+1}) ==="})
            content_blocks.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": b64
                }
            })

        # Solution images
        for i, img in enumerate(solution_images):
            b64 = base64.b64encode(img).decode("utf-8")
            content_blocks.append({"type": "text", "text": f"=== OFFICIAL SOLUTION KEY (Page {i+1}) ==="})
            content_blocks.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": b64
                }
            })

        # Student submission images
        for i, img in enumerate(student_images):
            b64 = base64.b64encode(img).decode("utf-8")
            content_blocks.append({"type": "text", "text": f"=== STUDENT SUBMISSION PAGE {i+1} of {len(student_images)} ==="})
            content_blocks.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": b64
                }
            })

        content_blocks.append({"type": "text", "text": prompt})

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        }
        url = f"{self.base_url.rstrip('/')}/messages"

        payload = {
            "model": self.model_name,
            "max_tokens": 4096,
            "system": "You are a professional university teaching assistant. You grade assignments strictly according to rubrics and return ONLY valid JSON.",
            "messages": [
                {
                    "role": "user",
                    "content": content_blocks
                }
            ]
        }

        last_exc = None
        for attempt in range(1, max_retries + 1):
            try:
                with httpx.Client(timeout=140.0) as client:
                    resp = client.post(url, json=payload, headers=headers)
                    if resp.status_code != 200:
                        raise RuntimeError(f"Claude API Error ({resp.status_code}): {resp.text}")
                    data = resp.json()
                    raw_text = ""
                    for block in data.get("content", []):
                        if block.get("type") == "text":
                            raw_text += block.get("text", "")
                    return self.safe_parse_json(raw_text)
            except Exception as e:
                last_exc = e
                if attempt < max_retries:
                    time.sleep(min(30, 6 * attempt))
                else:
                    raise last_exc
