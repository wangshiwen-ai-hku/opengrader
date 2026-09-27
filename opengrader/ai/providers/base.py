from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
import json

class BaseAIProvider(ABC):
    """
    Abstract interface for multimodal AI grading providers.
    """
    def __init__(self, model_name: str, api_key: Optional[str] = None, base_url: Optional[str] = None):
        self.model_name = model_name
        self.api_key = api_key
        self.base_url = base_url

    @abstractmethod
    def grade_submission(
        self,
        student_info: Dict[str, Any],
        question_images: List[bytes],
        solution_images: List[bytes],
        student_images: List[bytes],
        prompt: str,
        max_retries: int = 3
    ) -> Dict[str, Any]:
        """
        Executes multimodal grading and returns structured result matching standard schema.
        """
        pass

    @staticmethod
    def safe_parse_json(raw: str) -> Dict[str, Any]:
        """Robust parser for markdown-wrapped JSON or partial text."""
        raw = raw.strip()
        if raw.startswith("```"):
            lines = raw.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            raw = "\n".join(lines).strip()

        try:
            return json.loads(raw)
        except Exception:
            pass

        # Attempt to locate outer JSON braces
        first_brace = raw.find('{')
        last_brace = raw.rfind('}')
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            candidate = raw[first_brace:last_brace + 1]
            try:
                return json.loads(candidate)
            except Exception:
                pass

        raise ValueError(f"Failed to parse valid JSON from AI response: {raw[:200]}...")
