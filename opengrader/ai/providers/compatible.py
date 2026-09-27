import os
import base64
import time
from typing import Dict, Any, List, Optional
import httpx
from .base import BaseAIProvider

class CompatibleProvider(BaseAIProvider):
    """
    OpenAI-Compatible Multimodal Provider.
    Supports Zhipu AI (GLM-4V), Moonshot AI (Kimi Vision), DeepSeek, OneAPI, and Local vLLM.
    """
    def __init__(
        self,
        model_name: str,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        provider_type: str = "custom"
    ):
        # Auto-configure endpoints based on provider type or model name
        if not base_url:
            if "glm" in model_name.lower() or provider_type == "zhipu":
                base_url = "https://open.bigmodel.cn/api/paas/v4"
                api_key = api_key or os.environ.get("ZHIPUAI_API_KEY") or os.environ.get("GLM_API_KEY")
            elif "moonshot" in model_name.lower() or "kimi" in model_name.lower() or provider_type == "moonshot":
                base_url = "https://api.moonshot.cn/v1"
                api_key = api_key or os.environ.get("MOONSHOT_API_KEY") or os.environ.get("KIMI_API_KEY")
            elif "deepseek" in model_name.lower() or provider_type == "deepseek":
                base_url = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
                api_key = api_key or os.environ.get("DEEPSEEK_API_KEY")
            else:
                base_url = os.environ.get("CUSTOM_BASE_URL", "https://api.openai.com/v1")
                api_key = api_key or os.environ.get("CUSTOM_API_KEY") or os.environ.get("OPENAI_API_KEY")

        super().__init__(model_name=model_name, api_key=api_key, base_url=base_url)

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
                f"API key missing for {self.model_name}. Please set the respective environment variable in .env."
            )

        user_content: List[Dict[str, Any]] = [
            {"type": "text", "text": "Below are the reference Question Paper, Official Solution Key, and Student Handwritten Submission Pages:"}
        ]

        for i, img in enumerate(question_images):
            b64 = base64.b64encode(img).decode("utf-8")
            user_content.append({"type": "text", "text": f"=== ASSIGNMENT QUESTION PAPER (Page {i+1}) ==="})
            user_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})

        for i, img in enumerate(solution_images):
            b64 = base64.b64encode(img).decode("utf-8")
            user_content.append({"type": "text", "text": f"=== OFFICIAL SOLUTION KEY (Page {i+1}) ==="})
            user_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})

        for i, img in enumerate(student_images):
            b64 = base64.b64encode(img).decode("utf-8")
            user_content.append({"type": "text", "text": f"=== STUDENT SUBMISSION PAGE {i+1} of {len(student_images)} ==="})
            user_content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})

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
            "temperature": 0.1
        }

        last_exc = None
        for attempt in range(1, max_retries + 1):
            try:
                with httpx.Client(timeout=140.0) as client:
                    resp = client.post(url, json=payload, headers=headers)
                    if resp.status_code != 200:
                        raise RuntimeError(f"API Error ({resp.status_code}): {resp.text}")
                    data = resp.json()
                    raw_text = data["choices"][0]["message"]["content"]
                    return self.safe_parse_json(raw_text)
            except Exception as e:
                last_exc = e
                if attempt < max_retries:
                    time.sleep(min(30, 6 * attempt))
                else:
                    raise last_exc
