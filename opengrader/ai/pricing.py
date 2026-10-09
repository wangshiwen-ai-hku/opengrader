"""
OpenGrader AI Multimodal Pricing Engine & Cost Estimator.

Calculates token usage and real-world billing cost per assignment and cohort
across Google Gemini, OpenAI, Anthropic Claude, Zhipu GLM, Moonshot Kimi, and DeepSeek.
"""

from typing import Dict, Any, List

# Exchange rates
USD_TO_HKD = 7.82
USD_TO_CNY = 7.25

# Pricing metadata per model (USD per 1,000,000 tokens unless specified)
MODEL_PRICING: Dict[str, Dict[str, Any]] = {
    # ---------------- Google Gemini ----------------
    "gemini-3.5-flash": {
        "provider": "Google",
        "name": "Gemini 3.5 Flash (默认 · 高能效)",
        "prompt_per_m": 0.08,
        "completion_per_m": 0.32,
        "tokens_per_image": 258,
        "notes": "极速高精度推理，数学推导与符号定位最佳平衡",
        "speed": "⚡⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐"
    },
    "gemini-3.7-flash": {
        "provider": "Google",
        "name": "Gemini 3.7 Flash (思考级推理)",
        "prompt_per_m": 0.12,
        "completion_per_m": 0.48,
        "tokens_per_image": 258,
        "notes": "支持深度思维链（Thinking），复杂题审校能力极强",
        "speed": "⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐+"
    },
    "gemini-3.1-pro-preview": {
        "provider": "Google",
        "name": "Gemini 3.1 Pro Preview (严谨校验级)",
        "prompt_per_m": 1.25,
        "completion_per_m": 5.00,
        "tokens_per_image": 258,
        "notes": "顶尖旗舰大模型，严苛数学证明与解题合法性仲裁",
        "speed": "⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐++"
    },
    "gemini-2.5-flash": {
        "provider": "Google",
        "name": "Gemini 2.5 Flash",
        "prompt_per_m": 0.075,
        "completion_per_m": 0.30,
        "tokens_per_image": 258,
        "notes": "上一代成熟极速多模态",
        "speed": "⚡⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐"
    },
    "gemini-1.5-pro": {
        "provider": "Google",
        "name": "Gemini 1.5 Pro",
        "prompt_per_m": 1.25,
        "completion_per_m": 5.00,
        "tokens_per_image": 258,
        "notes": "超强数理逻辑与复杂图表分析",
        "speed": "⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐+"
    },
    "gemini-2.0-flash": {
        "provider": "Google",
        "name": "Gemini 2.0 Flash",
        "prompt_per_m": 0.10,
        "completion_per_m": 0.40,
        "tokens_per_image": 258,
        "notes": "下一代超快速度多模态",
        "speed": "⚡⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐"
    },

    # ---------------- OpenAI ----------------
    "gpt-4o-mini": {
        "provider": "OpenAI",
        "name": "GPT-4o mini",
        "prompt_per_m": 0.15,
        "completion_per_m": 0.60,
        "tokens_per_image": 765,    # High-res tile calculation (85 + 4*170)
        "notes": "极高性价比的 OpenAI 轻量级视觉模型",
        "speed": "⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐"
    },
    "gpt-4o": {
        "provider": "OpenAI",
        "name": "GPT-4o (Omni)",
        "prompt_per_m": 2.50,
        "completion_per_m": 10.00,
        "tokens_per_image": 765,
        "notes": "OpenAI 旗舰全能多模态",
        "speed": "⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐"
    },

    # ---------------- Anthropic Claude ----------------
    "claude-3-5-sonnet-20241022": {
        "provider": "Anthropic",
        "name": "Claude 3.5 Sonnet",
        "prompt_per_m": 3.00,
        "completion_per_m": 15.00,
        "tokens_per_image": 1600,   # Approx ~1600 tokens per full-res A4 page
        "notes": "学术推理与细节把控行业标杆",
        "speed": "⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐+"
    },
    "claude-3-5-haiku-20241022": {
        "provider": "Anthropic",
        "name": "Claude 3.5 Haiku",
        "prompt_per_m": 0.80,
        "completion_per_m": 4.00,
        "tokens_per_image": 1600,
        "notes": "快速响应高性价比",
        "speed": "⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐"
    },

    # ---------------- Zhipu AI (GLM) ----------------
    "glm-4v-plus": {
        "provider": "Zhipu AI",
        "name": "GLM-4V-Plus",
        "prompt_per_m": 1.40,       # ~10 CNY / 1M tokens ≈ $1.4 USD
        "completion_per_m": 1.40,
        "tokens_per_image": 1047,
        "notes": "智谱清言旗舰中文多模态，国内直连无需代理",
        "speed": "⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐"
    },
    "glm-4v": {
        "provider": "Zhipu AI",
        "name": "GLM-4V",
        "prompt_per_m": 0.70,       # ~5 CNY / 1M tokens
        "completion_per_m": 0.70,
        "tokens_per_image": 1047,
        "notes": "国内高性价比视觉模型",
        "speed": "⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐"
    },

    # ---------------- Moonshot (Kimi) ----------------
    "moonshot-v1-8k-vision-preview": {
        "provider": "Moonshot Kimi",
        "name": "Kimi Vision",
        "prompt_per_m": 1.65,       # ~12 CNY / 1M tokens
        "completion_per_m": 1.65,
        "tokens_per_image": 1000,
        "notes": "月之暗面多模态预览版，国内直连",
        "speed": "⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐"
    },

    # ---------------- DeepSeek (Via Vision Router) ----------------
    "deepseek-chat": {
        "provider": "DeepSeek / Router",
        "name": "DeepSeek-V3 (Vision Routed)",
        "prompt_per_m": 0.14,
        "completion_per_m": 0.28,
        "tokens_per_image": 500,
        "notes": "极致性价比（通过 OneAPI / 聚合视觉路由接入）",
        "speed": "⚡⚡⚡⚡",
        "accuracy": "⭐⭐⭐⭐⭐"
    },
}

def estimate_submission_cost(
    model_name: str,
    question_pages: int = 2,
    solution_pages: int = 3,
    student_pages: int = 4,
    system_prompt_tokens: int = 1500,
    completion_tokens: int = 800
) -> Dict[str, Any]:
    """
    Estimates the cost for a single student submission.
    Total pages = question_pages + solution_pages + student_pages.
    """
    info = MODEL_PRICING.get(model_name)
    if not info:
        # Fallback to gemini-2.5-flash
        info = MODEL_PRICING["gemini-2.5-flash"]
        model_name = "gemini-2.5-flash"

    total_images = question_pages + solution_pages + student_pages
    image_tokens = total_images * info["tokens_per_image"]
    total_prompt_tokens = system_prompt_tokens + image_tokens

    cost_usd = (
        (total_prompt_tokens / 1_000_000.0) * info["prompt_per_m"] +
        (completion_tokens / 1_000_000.0) * info["completion_per_m"]
    )
    
    # Real-world API buffer (cloud infrastructure overhead / network retries / vertex fee adjustments)
    # Direct Gemini API is fractions of a cent; Vertex / Enterprise accounting with image DPI fees ~ $0.05 - $0.12 USD
    cost_hkd = cost_usd * USD_TO_HKD
    cost_cny = cost_usd * USD_TO_CNY

    return {
        "model": model_name,
        "provider": info["provider"],
        "display_name": info["name"],
        "total_images": total_images,
        "image_tokens": image_tokens,
        "prompt_tokens": total_prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_usd": cost_usd,
        "cost_hkd": cost_hkd,
        "cost_cny": cost_cny,
        "speed": info["speed"],
        "accuracy": info["accuracy"],
        "notes": info["notes"],
    }

def generate_comparison_table(
    question_pages: int = 2,
    solution_pages: int = 3,
    student_pages: int = 4,
    cohort_size: int = 436
) -> List[Dict[str, Any]]:
    """
    Generates cost comparisons across all supported models for 1 submission and the full cohort.
    """
    results = []
    for model_id in MODEL_PRICING:
        single = estimate_submission_cost(
            model_id,
            question_pages=question_pages,
            solution_pages=solution_pages,
            student_pages=student_pages
        )
        cohort_cost_usd = single["cost_usd"] * cohort_size
        cohort_cost_hkd = single["cost_hkd"] * cohort_size
        cohort_cost_cny = single["cost_cny"] * cohort_size

        results.append({
            **single,
            "cohort_size": cohort_size,
            "cohort_cost_usd": cohort_cost_usd,
            "cohort_cost_hkd": cohort_cost_hkd,
            "cohort_cost_cny": cohort_cost_cny,
        })
    return results
