import os
import sys
from pathlib import Path
from typing import Optional, List, Dict, Any
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    from . import config
    from .store import store
    from .ai.engine import grade_student, batch_grade_students
    from .ai.pricing import MODEL_PRICING, generate_comparison_table, estimate_submission_cost
except ImportError:
    import config
    from store import store
    from ai.engine import grade_student, batch_grade_students
    from ai.pricing import MODEL_PRICING, generate_comparison_table, estimate_submission_cost

app = FastAPI(title="OpenGrader - Universal AI Grading Workstation")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = config.PACKAGE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

class GradeRequest(BaseModel):
    grade: str
    remark: Optional[str] = ""
    auto_stamp: Optional[bool] = True
    annotations: Optional[List[Dict[str, Any]]] = None

class AiGradeRequest(BaseModel):
    model: Optional[str] = None

class BatchAiRequest(BaseModel):
    limit: Optional[int] = None
    force: Optional[bool] = False
    model: Optional[str] = None

@app.get("/api/stats")
def get_stats():
    return store.get_stats()

@app.get("/api/config")
def get_config():
    return {
        "course_name": getattr(config, "COURSE_NAME", "Course"),
        "assignment_name": getattr(config, "ASSIGNMENT_NAME", "Assignment"),
        "excel_file": config.EXCEL_PATH.name if config.EXCEL_PATH.exists() else None,
        "question_pdf": config.QUESTIONS_PDF.name if config.QUESTIONS_PDF.exists() else None,
        "solution_pdf": config.SOLUTION_PDF.name if config.SOLUTION_PDF.exists() else None,
        "default_model": getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash"),
        "work_dir": str(config.WORK_DIR),
    }

@app.get("/api/models")
def list_models():
    """Returns list of supported multimodal models with real-time pricing and info."""
    models = []
    for model_id, info in MODEL_PRICING.items():
        models.append({
            "id": model_id,
            "name": info["name"],
            "provider": info["provider"],
            "notes": info["notes"],
            "speed": info["speed"],
            "accuracy": info["accuracy"],
            "prompt_per_m": info["prompt_per_m"],
            "completion_per_m": info["completion_per_m"],
        })
    return {
        "default": getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash"),
        "models": models
    }

@app.get("/api/pricing-table")
def get_pricing_table():
    cohort_size = store.get_stats().get("total_students", 436)
    table = generate_comparison_table(cohort_size=cohort_size)
    return {
        "cohort_size": cohort_size,
        "pricing_table": table
    }

@app.get("/api/students")
def list_students(
    filter: Optional[str] = Query("all", pattern="^(all|pending|graded|unsubmitted)$"),
    search: Optional[str] = None
):
    students = store.get_all()
    if search:
        s_lower = search.strip().lower()
        students = [
            s for s in students 
            if s_lower in s["name"].lower() or s_lower in s["uni_no"].lower() or s_lower in s["email"].lower()
        ]

    for student in students:
        store.annotate_file_status(student)

    if filter == "pending":
        students = [s for s in students if not s["has_score"] and s["has_submission"]]
    elif filter == "graded":
        students = [s for s in students if s["has_score"]]
    elif filter == "unsubmitted":
        students = [s for s in students if not s["has_submission"]]

    return {
        "total": len(students),
        "students": students
    }

@app.get("/api/students/{student_id}")
def get_student(student_id: str):
    s = store.get_by_id(student_id)
    if not s:
        raise HTTPException(status_code=404, detail="Student not found")
    store.annotate_file_status(s)
    page_count = store.get_pdf_page_count(student_id)
    return {
        **s,
        "page_count": page_count
    }

@app.get("/api/students/{student_id}/page/{page_num}")
def get_student_page(
    student_id: str, 
    page_num: int, 
    dpi: int = Query(130, ge=72, le=300),
    rotation: int = Query(0),
    graded: Optional[bool] = None
):
    img_bytes = store.render_pdf_page_jpg(student_id, page_num, dpi=dpi, graded=graded, rotation=rotation)
    if not img_bytes:
        raise HTTPException(status_code=404, detail=f"Page {page_num} not found or failed to render")
    return Response(content=img_bytes, media_type="image/jpeg")

@app.post("/api/students/{student_id}/grade")
def grade_student_endpoint(student_id: str, req: GradeRequest):
    try:
        updated = store.set_grade(
            student_id, 
            grade=req.grade, 
            remark=req.remark, 
            auto_stamp=req.auto_stamp,
            annotations=req.annotations
        )
        return {
            "success": True,
            "student": updated,
            "stats": store.get_stats()
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/students/{student_id}/ai-grade")
def ai_grade_student_endpoint(student_id: str, req: Optional[AiGradeRequest] = None):
    try:
        model = req.model if req and req.model else getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
        suggestion = grade_student(student_id, model_name=model)
        return {
            "success": True,
            "suggestion": suggestion,
            "student": store.get_by_id(student_id)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/students/{student_id}/clear-ai")
def clear_student_ai(student_id: str):
    s = store.get_by_id(student_id)
    if s:
        s["ai_suggestion"] = None
        store.save()
    return {"success": True, "student": s}

@app.post("/api/clear-ai-cache")
def clear_all_ai_cache():
    count = 0
    for s in store.get_all():
        if s.get("ai_suggestion") is not None:
            s["ai_suggestion"] = None
            count += 1
    store.save()
    return {"success": True, "cleared_count": count}

import threading
import time

class BackgroundGrader:
    def __init__(self):
        self.is_running = False
        self.total = 0
        self.current = 0
        self.success_count = 0
        self.fail_count = 0
        self.current_student_name = ""
        self.current_student_id = ""
        self.stop_requested = False
        self.last_error = None
        self.status_detail = "就绪"
        self._thread = None
        self.model = None

    def start(self, limit: Optional[int] = None, force: bool = False, model: Optional[str] = None):
        if self.is_running:
            return False
        self.is_running = True
        self.stop_requested = False
        self.total = 0
        self.current = 0
        self.success_count = 0
        self.fail_count = 0
        self.last_error = None
        self.model = model or getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
        self.status_detail = f"正在初始化后台批改 ({self.model})..."

        def run():
            try:
                for step in batch_grade_students(limit=limit, force=force, model_name=self.model):
                    if self.stop_requested:
                        self.status_detail = "已暂停"
                        break
                    self.total = step["total"]
                    self.current = step["current"]
                    self.current_student_name = step["name"]
                    self.current_student_id = step["student_id"]
                    if step["status"] == "success":
                        self.success_count += 1
                        self.status_detail = f"已完成 {step['name']} ({step['suggested_grade']})"
                    else:
                        self.fail_count += 1
                        self.last_error = f"{step['name']}: {step.get('error')}"
                        self.status_detail = f"失败 {step['name']}"
                    time.sleep(0.5)
            except Exception as e:
                self.last_error = str(e)
                self.status_detail = f"异常终止: {e}"
            finally:
                self.is_running = False
                if not self.stop_requested:
                    self.status_detail = "批改完成"

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self.stop_requested = True

    def get_progress(self):
        return {
            "is_running": self.is_running,
            "total": self.total,
            "current": self.current,
            "success_count": self.success_count,
            "fail_count": self.fail_count,
            "current_student_name": self.current_student_name,
            "current_student_id": self.current_student_id,
            "last_error": self.last_error,
            "status_detail": self.status_detail,
            "model": self.model
        }

bg_grader = BackgroundGrader()

@app.post("/api/batch-ai/start")
def start_batch_ai(req: BatchAiRequest):
    started = bg_grader.start(limit=req.limit, force=req.force, model=req.model)
    if not started:
        raise HTTPException(status_code=400, detail="后台评估任务已在运行中")
    return {"success": True, "progress": bg_grader.get_progress()}

@app.get("/api/batch-ai/progress")
def get_batch_ai_progress():
    return bg_grader.get_progress()

@app.post("/api/batch-ai/stop")
def stop_batch_ai():
    bg_grader.stop()
    return {"success": True, "message": "已发送停止请求"}

@app.post("/api/sync-excel")
def sync_excel():
    try:
        count = store.sync_to_excel()
        return {
            "success": True,
            "updated_count": count,
            "excel_path": str(config.EXCEL_PATH)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/auto-zero-unsubmitted")
def auto_zero():
    try:
        count = 0
        for s in store.get_all():
            if not s["has_submission"] and s["grade"] is None:
                store.set_grade(s["id"], grade="0", remark="No submission", auto_stamp=False)
                count += 1
        return {"success": True, "marked_count": count}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/solution/page/{page_num}")
def get_solution_page(page_num: int, dpi: int = Query(130, ge=72, le=300)):
    import pymupdf
    if not config.SOLUTION_PDF.exists():
        raise HTTPException(status_code=404, detail="Solution PDF not found")
    try:
        doc = pymupdf.open(str(config.SOLUTION_PDF))
        if page_num < 1 or page_num > len(doc):
            raise HTTPException(status_code=404, detail="Page out of range")
        page = doc[page_num - 1]
        scale = dpi / 72.0
        mat = pymupdf.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img_bytes = pix.tobytes("jpg")
        doc.close()
        return Response(content=img_bytes, media_type="image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/solution/page-count")
def get_solution_page_count():
    import pymupdf
    if not config.SOLUTION_PDF.exists():
        return {"page_count": 0}
    try:
        doc = pymupdf.open(str(config.SOLUTION_PDF))
        cnt = len(doc)
        doc.close()
        return {"page_count": cnt}
    except Exception:
        return {"page_count": 0}

@app.get("/api/question/page/{page_num}")
def get_question_page(page_num: int, dpi: int = Query(130, ge=72, le=300)):
    import pymupdf
    if not config.QUESTIONS_PDF.exists():
        raise HTTPException(status_code=404, detail="Question PDF not found")
    try:
        doc = pymupdf.open(str(config.QUESTIONS_PDF))
        if page_num < 1 or page_num > len(doc):
            raise HTTPException(status_code=404, detail="Page out of range")
        page = doc[page_num - 1]
        scale = dpi / 72.0
        mat = pymupdf.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img_bytes = pix.tobytes("jpg")
        doc.close()
        return Response(content=img_bytes, media_type="image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/question/page-count")
def get_question_page_count():
    import pymupdf
    if not config.QUESTIONS_PDF.exists():
        return {"page_count": 0}
    try:
        doc = pymupdf.open(str(config.QUESTIONS_PDF))
        cnt = len(doc)
        doc.close()
        return {"page_count": cnt}
    except Exception:
        return {"page_count": 0}

# Mount static web UI
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

@app.get("/")
def index():
    idx_path = STATIC_DIR / "index.html"
    if idx_path.exists():
        return FileResponse(str(idx_path))
    return HTMLResponse("<h1>OpenGrader</h1><p>Web UI index.html not found in static directory.</p>")
