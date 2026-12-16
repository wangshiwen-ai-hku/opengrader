import os
import json
import time
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path
from .. import config
from .pricing import estimate_submission_cost, MODEL_PRICING
from .providers.base import BaseAIProvider
from .providers.gemini import GeminiProvider
from .providers.openai_provider import OpenAIProvider
from .providers.claude import ClaudeProvider
from .providers.compatible import CompatibleProvider

_cached_q_images: Optional[List[bytes]] = None
_cached_sol_images: Optional[List[bytes]] = None

def get_provider(model_name: Optional[str] = None) -> BaseAIProvider:
    if not model_name:
        model_name = getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
    
    m_lower = model_name.lower()
    if "gemini" in m_lower:
        return GeminiProvider(model_name=model_name)
    elif "gpt" in m_lower or "o1" in m_lower or "o3" in m_lower:
        return OpenAIProvider(model_name=model_name)
    elif "claude" in m_lower:
        return ClaudeProvider(model_name=model_name)
    elif "glm" in m_lower:
        return CompatibleProvider(model_name=model_name, provider_type="zhipu")
    elif "moonshot" in m_lower or "kimi" in m_lower:
        return CompatibleProvider(model_name=model_name, provider_type="moonshot")
    elif "deepseek" in m_lower:
        return CompatibleProvider(model_name=model_name, provider_type="deepseek")
    else:
        return CompatibleProvider(model_name=model_name, provider_type="custom")

def render_page_safe_jpgs(page, max_dim: int = 1600) -> List[bytes]:
    import pymupdf
    rect = page.rect
    w, h = rect.width, rect.height
    if w <= 0 or h <= 0:
        return []
    aspect = h / w

    # Long stitched strip (e.g. continuous smartphone scan)
    if aspect > 2.5:
        slices = []
        slice_height = w * 1.414  # standard A4 aspect
        y = 0.0
        while y < h:
            clip = pymupdf.Rect(0, y, w, min(y + slice_height, h))
            scale = min(max_dim / slice_height, 1.8)
            mat = pymupdf.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=mat, clip=clip, alpha=False)
            slices.append(pix.tobytes("jpg"))
            y += slice_height
        return slices
    else:
        scale = min(max_dim / max(w, h), 1.8)
        mat = pymupdf.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        return [pix.tobytes("jpg")]

def clear_reference_cache():
    global _cached_q_images, _cached_sol_images
    _cached_q_images = None
    _cached_sol_images = None

def get_question_and_solution_images() -> Tuple[List[bytes], List[bytes]]:
    global _cached_q_images, _cached_sol_images
    if _cached_q_images is not None and _cached_sol_images is not None:
        return _cached_q_images, _cached_sol_images

    import pymupdf

    q_pdf = config.get_question_pdf()
    q_imgs = []
    if q_pdf.exists():
        q_doc = pymupdf.open(str(q_pdf))
        for page in q_doc:
            q_imgs.extend(render_page_safe_jpgs(page, max_dim=1500))
        q_doc.close()
        print(f"📖 [OpenGrader] Loaded Question Paper: {q_pdf.name} ({len(q_imgs)} pages)")
    else:
        print(f"⚠️ [OpenGrader Warning] No Question Paper PDF detected in {config.WORK_DIR}")

    sol_pdf = config.get_solution_pdf()
    sol_imgs = []
    if sol_pdf.exists():
        sol_doc = pymupdf.open(str(sol_pdf))
        for page in sol_doc:
            sol_imgs.extend(render_page_safe_jpgs(page, max_dim=1500))
        sol_doc.close()
        print(f"📖 [OpenGrader] Loaded Official Solution Key: {sol_pdf.name} ({len(sol_imgs)} pages)")
    else:
        print(f"⚠️ [OpenGrader Warning] No Solution Key PDF detected in {config.WORK_DIR}")

    _cached_q_images = q_imgs
    _cached_sol_images = sol_imgs
    return q_imgs, sol_imgs


def build_grading_prompt(student_name: str, uni_no: str, page_count: int, has_q: bool = False, has_sol: bool = False) -> str:
    course = getattr(config, "COURSE_NAME", "MATH1009")
    assignment = getattr(config, "ASSIGNMENT_NAME", "Assignment 2")

    ref_instructions = (
        "1. Carefully compare the student's handwritten solutions against the provided Question Paper and Official Solution Key."
        if (has_q or has_sol) else
        "1. Standard Question Paper and Official Solution Key are not provided. Evaluate the student's handwritten solutions directly based on university mathematics principles, correctness of step-by-step algebraic derivations, formula applications, and answer accuracy."
    )

    return f"""
You are an expert university Teaching Assistant grading {course} ({assignment}).
Student: {student_name} (ID: {uni_no}). Total submitted pages: {page_count}.

TASK & OBJECTIVE GRADING:
{ref_instructions}
2. Check mathematical reasoning, derivations, formula applications, graphs, and final answers.
3. Be fair and objective:
   - Apply benefit of the doubt for minor notation slips if the mathematical result and reasoning are solid.
   - For substantial conceptual errors or incorrect final deductions, mark as PARTIAL or INCORRECT.
   - For graph questions, check intercepts, shapes, and asymptotes.

GRADING RUBRIC & TIER LADDER:
- Default start grade is A+ (2.0 pts).
- Deduct 1 grade tier per substantial error:
  0 errors: A+ (2.0)
  1 error:  A  (1.8)
  2 errors: A- (1.6)
  3 errors: B+ (1.4)
  4 errors: B  (1.2)
  5 errors: B- (1.0)
  6 errors: C+ (0.8)
  7 errors: C  (0.6)
  8 errors: C- (0.4)
  9+ errors: D+ (0.2)
  Blank/No work: 0 (0.0)

PAGE CITATIONS:
- For each question evaluated, cite the EXACT 1-indexed page number in the student's submission (between 1 and {page_count}) where the question is written.

BILINGUAL ERROR BREAKDOWN:
- For every question where status is PARTIAL, INCORRECT, or MISSING, provide:
  * 'q': Question ID, e.g. "Q1", "Q2"
  * 'sub_part': e.g. "Q1(a)"
  * 'page': 1-indexed page in student's submission (1 to {page_count})
  * 'title_zh': Concise Chinese summary title
  * 'detail_zh': Clear Chinese explanation of what is incorrect
  * 'detail_en': Professional English comment suitable for student feedback stamp
  * 'deduction_tiers': Number of tiers deducted (usually 1)

Return ONLY a valid JSON object matching this schema:
{{
  "suggested_grade": "A+" | "A" | "A-" | "B+" | "B" | "B-" | "C+" | "C" | "C-" | "D+" | "0",
  "error_count": <integer count of substantial errors>,
  "confidence": "HIGH" | "MEDIUM" | "LOW",
  "questions": [
     {{
       "q": "Q1",
       "status": "CORRECT" | "PARTIAL" | "INCORRECT" | "MISSING",
       "page": <integer 1 to {page_count}>,
       "note": "Brief note on correctness or error"
     }}
  ],
  "error_list": [
     {{
       "q": "Q1",
       "sub_part": "Q1(a)",
       "page": <integer 1 to {page_count}>,
       "title_zh": "中文错误总结",
       "detail_zh": "详细错误分析说明",
       "detail_en": "Clear English feedback comment",
       "deduction_tiers": 1
     }}
  ],
  "summary": "1-2 sentence Chinese explanation of grade",
  "remark": "Short English remark for student record"
}}
"""

def grade_student(
    student_id: str,
    model_name: Optional[str] = None,
    max_retries: int = 3
) -> Dict[str, Any]:
    from ..store import store
    import pymupdf

    s = store.get_by_id(student_id)
    if not s:
        raise KeyError(f"Student {student_id} not found")

    if not s["has_submission"] or not s["pdf_filename"]:
        raise ValueError(f"Student {s['name']} has no submitted PDF")

    pdf_path = store.get_pdf_path(student_id, graded=False)
    if not pdf_path or not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found for student {student_id}")

    if not model_name:
        model_name = getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")

    provider = get_provider(model_name)
    q_imgs, sol_imgs = get_question_and_solution_images()

    doc_st = pymupdf.open(str(pdf_path))
    page_count = len(doc_st)
    st_imgs = []
    for page in doc_st:
        st_imgs.extend(render_page_safe_jpgs(page, max_dim=1600))
    doc_st.close()

    prompt = build_grading_prompt(
        s["name"], 
        str(s.get("uni_no", "")), 
        page_count,
        has_q=bool(q_imgs),
        has_sol=bool(sol_imgs)
    )

    data = provider.grade_submission(
        student_info=s,
        question_images=q_imgs,
        solution_images=sol_imgs,
        student_images=st_imgs,
        prompt=prompt,
        max_retries=max_retries
    )

    # Normalize fields
    if not isinstance(data, dict):
        raise ValueError("AI output is not a valid JSON dictionary")

    data.setdefault("suggested_grade", "A+")
    data.setdefault("error_count", 0)
    data.setdefault("confidence", "HIGH")
    data.setdefault("summary", "批改完成")
    data.setdefault("remark", "")
    data.setdefault("questions", [])
    data.setdefault("error_list", [])
    data["model_used"] = model_name

    # Calculate estimated cost
    cost_info = estimate_submission_cost(
        model_name=model_name,
        question_pages=len(q_imgs),
        solution_pages=len(sol_imgs),
        student_pages=len(st_imgs)
    )
    data["cost_estimate"] = cost_info

    # Save to store
    store.set_ai_suggestion(student_id, data)
    return data

def batch_grade_students(
    limit: Optional[int] = None,
    force: bool = False,
    model_name: Optional[str] = None,
    start_student_no: Optional[int] = None,
    end_student_no: Optional[int] = None
):
    from ..store import store
    store.load()
    students = store.get_all()

    start_idx = max(0, start_student_no - 1) if start_student_no is not None else 0
    end_idx = min(len(students) - 1, end_student_no - 1) if end_student_no is not None else len(students) - 1

    target_slice = students[start_idx : end_idx + 1]
    candidates = [
        s for s in target_slice 
        if s.get("has_submission") and s.get("pdf_filename") and (force or not s.get("ai_suggestion"))
    ]

    if limit and limit > 0:
        candidates = candidates[:limit]

    total = len(candidates)
    for i, s in enumerate(candidates):
        sid = s["id"]
        try:
            res = grade_student(sid, model_name=model_name)
            yield {
                "current": i + 1,
                "total": total,
                "student_id": sid,
                "name": s["name"],
                "suggested_grade": res["suggested_grade"],
                "error_count": res.get("error_count", 0),
                "summary": res.get("summary", ""),
                "cost_hkd": res.get("cost_estimate", {}).get("cost_hkd", 0),
                "status": "success"
            }
        except Exception as e:
            yield {
                "current": i + 1,
                "total": total,
                "student_id": sid,
                "name": s["name"],
                "status": "error",
                "error": str(e)
            }


def verify_single_error(
    student_id: str,
    error_item: Dict[str, Any],
    verifier_model: Optional[str] = None,
    max_retries: int = 3
) -> Dict[str, Any]:
    """
    Arbitrates a single proposed error against the official solution using a senior reasoning model (e.g. Gemini 3.7 Flash).
    Returns verdict: ACCEPTED (valid error), REJECTED (false positive), or MODIFIED.
    """
    from ..store import store
    import pymupdf

    s = store.get_by_id(student_id)
    if not s:
        raise KeyError(f"Student {student_id} not found")

    pdf_path = store.get_pdf_path(student_id, graded=False)
    if not pdf_path or not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found for student {student_id}")

    if not verifier_model:
        verifier_model = getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")

    provider = get_provider(verifier_model)
    q_imgs, sol_imgs = get_question_and_solution_images()

    doc_st = pymupdf.open(str(pdf_path))
    st_imgs = []
    for page in doc_st:
        st_imgs.extend(render_page_safe_jpgs(page, max_dim=1600))
    doc_st.close()

    q_name = error_item.get("q") or error_item.get("sub_part") or "Target Question"
    title = error_item.get("title_zh") or error_item.get("title_en") or "Claimed Error"
    detail = error_item.get("detail_zh") or error_item.get("detail_en") or ""
    page = error_item.get("page", 1)
    deduction = error_item.get("deduction_tiers", 1)

    course = getattr(config, "COURSE_NAME", "University Course")
    verification_prompt = f"""
You are the SENIOR MATHEMATICAL ARBITRATION EXPERT & CHIEF VERIFIER for {course}.

A primary grading AI previously reviewed this student's submission and proposed the following deduction:
- Target Question: {q_name}
- Page in Student's Submission: Page {page}
- Claimed Error Title: {title}
- Claimed Error Description: {detail}
- Proposed Deduction: {deduction} grade tier(s)

YOUR SOLE MISSION:
Conduct a rigorous mathematical arbitration to decide whether this deduction is valid or a false positive.

Rules of Arbitration:
1. Compare the student's actual handwritten/typed solution on Page {page} against the Official Solution Key.
2. Determine if the student's solution is mathematically sound:
   - If the student used a valid alternative method, different substitution, notation variant, or arrived at the right logic/answer through sound steps, this is a FALSE POSITIVE. You must REJECT the deduction.
   - If the student actually made an arithmetic error, sign error, flawed deduction, incorrect domain, or omitted an explicitly required question step, you must ACCEPT the deduction.
   - If the error exists but the severity/description should be modified, return MODIFIED.
3. VISUAL GROUNDING (LOCATION):
   - Visually locate where {q_name} is written on Page {page} of the student's submission.
   - Return normalized coordinates (0.0 to 1.0) for the top/start of the target question/error:
     `x_pct`: horizontal position (e.g. 0.08 for left column, 0.40 for middle column, 0.70 for right column)
     `y_pct`: vertical position (0.05 near top of page to 0.85 near bottom)

OUTPUT FORMAT:
Return strictly a valid JSON object matching this schema:
{{
  "status": "ACCEPTED" | "REJECTED" | "MODIFIED",
  "verdict_zh": "中文简短判决 (例如: 驳回扣分：推导在数学上等效正确 / 确认扣分：存在实质算术错误)",
  "verdict_en": "Concise English verdict",
  "reasoning": "Detailed step-by-step mathematical explanation supporting your arbitration verdict",
  "confirmed_deduction_tiers": 0,
  "revised_detail_en": "Clear, concise English feedback explaining the specific mistake for the student stamp (e.g. 'Sign error in equation elimination')",
  "confidence": "HIGH" | "MEDIUM" | "LOW",
  "x_pct": 0.12,
  "y_pct": 0.25
}}
"""

    verdict = provider.grade_submission(
        student_info=s,
        question_images=q_imgs,
        solution_images=sol_imgs,
        student_images=st_imgs,
        prompt=verification_prompt,
        max_retries=max_retries
    )

    if not isinstance(verdict, dict):
        raise ValueError("Verifier returned invalid JSON")

    verdict.setdefault("status", "ACCEPTED")
    verdict.setdefault("verdict_zh", "已完成校验")
    verdict.setdefault("verdict_en", "Verification completed")
    verdict.setdefault("reasoning", "")
    verdict.setdefault("confirmed_deduction_tiers", deduction if verdict.get("status") == "ACCEPTED" else 0)
    verdict.setdefault("revised_detail_en", detail)
    verdict.setdefault("confidence", "HIGH")
    verdict["model_used"] = verifier_model

    return verdict


def locate_question_on_page(pdf_path: Path, page_num: int, q_label: str) -> Optional[Tuple[float, float]]:
    """
    Tries to locate the question label on the given PDF page using PyMuPDF text search.
    Returns (x_pct, y_pct) if found, or None.
    """
    try:
        import pymupdf
        import re
        doc = pymupdf.open(str(pdf_path))
        target_idx = page_num - 1
        if 0 <= target_idx < len(doc):
            page = doc[target_idx]
            pw, ph = page.rect.width, page.rect.height
            q_clean = q_label.strip()
            
            # Extract digits e.g. 6 from 'Q6' or '6(b)'
            m = re.search(r'\d+', q_clean)
            q_digits = m.group(0) if m else ""
            
            candidates = [q_clean]
            if q_digits:
                candidates.extend([f"Q{q_digits}", f"{q_digits})", f"{q_digits}.", f"({q_digits})", f"Question {q_digits}"])

            for cand in candidates:
                rects = page.search_for(cand)
                if rects:
                    r = rects[0]
                    # Anchor slightly to the right of the question label
                    x_pct = min(0.85, max(0.05, (r.x0) / pw))
                    y_pct = min(0.85, max(0.05, (r.y0) / ph))
                    doc.close()
                    return x_pct, y_pct
        doc.close()
    except Exception:
        pass
    return None


