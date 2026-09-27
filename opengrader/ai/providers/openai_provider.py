import os
import base64
import time
from typing import Dict, Any, List, Optional
import httpx
from .base import BaseAIProvider

class OpenAIProvider(BaseAIProvider):
    """
    OpenAI Multimodal Provider (GPT-4o, GPT-4o-mini).
    Supports standard OpenAI endpoint or custom reverse proxy / base_url.
    """
    def __init__(self, model_name: str = "gpt-4o-mini", api_key: Optional[str] = None, base_url: Optional[str] = None):
        super().__init__(
            model_name=model_name,
            api_key=api_key or os.environ.get("OPENAI_API_KEY"),
            base_url=base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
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
                "OpenAI API key not found. Please set OPENAI_API_KEY in .env or system environment."
            )

        # Build multimodal messages
        user_content: List[Dict[str, Any]] = [
            {"type": "text", "text": "Below are the reference Question Paper, Official Solution Key, and Student Handwritten Submission Pages:"}
        ]

        # Add question pages
        for i, img in enumerate(question_images):
            b64 = base64.b64encode(img).decode("utf-8")
            user_content.append({"type": "text", "text": f"=== ASSIGNMENT QUESTION PAPER (Page {i+1}) ==="})
            user_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"}})

        # Add solution pages
        for i, img in enumerate(solution_images):
            b64 = base64.b64encode(img).decode("utf-8")
            user_content.append({"type": "text", "text": f"=== OFFICIAL SOLUTION KEY (Page {i+1}) ==="})
            user_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"}})

        # Add student submission pages
        for i, img in enumerate(student_images):
            b64 = base64.b64encode(img).decode("utf-8")
            user_content.append({"type": "text", "text": f"=== STUDENT SUBMISSION PAGE {i+1} of {len(student_images)} ==="})
            user_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"}})

        # Append system instruction & rubric
        user_content.append({"type": "text", "text": prompt})

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        url = f"{self.base_url.rstrip('/')}/chat/completions"

        payload = {
            "model": self.model_name,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a professional university teaching assistant. You grade assignments strictly according to rubrics and return ONLY valid JSON."
                },
                {
                    "role": "user",
                    "content": user_content
                }
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1
        }

        last_exc = None
        for attempt in range(1, max_retries + 1):
            try:
                with httpx.Client(timeout=120.0) as client:
                    resp = client.post(url, json=payload, headers=headers)
                    if resp.status_code != 200:
                        raise RuntimeError(f"OpenAI API Error ({resp.status_code}): {resp.text}")
                    data = resp.json()
                    raw_text = data["choices"][0]["message"]["content"]
                    return self.safe_parse_json(raw_text)
            except Exception as e:
                last_exc = e
                if attempt < max_retries:
                    time.sleep(min(25, 5 * attempt))
                else:
                    raise last_exc
