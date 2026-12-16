import os
import sys
import shutil
from pathlib import Path
from typing import Optional, List, Dict, Any

# Protect against [Errno 5] Input/output error when daemonized or detached from terminal
class _SafeStream:
    def __init__(self, stream):
        self._stream = stream
    def write(self, data):
        try:
            return self._stream.write(data)
        except OSError:
            pass
    def flush(self):
        try:
            return self._stream.flush()
        except OSError:
            pass
    def __getattr__(self, name):
        return getattr(self._stream, name)

if sys.stdout is not None:
    sys.stdout = _SafeStream(sys.stdout)
if sys.stderr is not None:
    sys.stderr = _SafeStream(sys.stderr)

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    from . import config
    from .store import store
    from .autopilot import autopilot
    from .ai.engine import grade_student, batch_grade_students, verify_single_error
    from .ai.pricing import MODEL_PRICING, generate_comparison_table, estimate_submission_cost
except ImportError:
    import config
    from store import store
    from autopilot import autopilot
    from ai.engine import grade_student, batch_grade_students, verify_single_error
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

class VerifyErrorRequest(BaseModel):
    error_index: int
    error_item: Dict[str, Any]
    model: Optional[str] = None

class ApplyVerificationRequest(BaseModel):
    action: str  # "reject" or "modify"
    error_index: int
    verdict: Optional[Dict[str, Any]] = None

class BatchAiRequest(BaseModel):
    limit: Optional[int] = None
    force: Optional[bool] = False
    model: Optional[str] = None
    start_student_no: Optional[int] = None
    end_student_no: Optional[int] = None

class AutoPilotRequest(BaseModel):
    start_student_no: Optional[int] = None
    end_student_no: Optional[int] = None
    model: Optional[str] = None
    force: Optional[bool] = False

class ResetGradesRequest(BaseModel):
    start_student_no: int = 12

class ArchiveCleanupRequest(BaseModel):
    target_dirs: Optional[List[str]] = None
    delete_originals_in_graded: Optional[bool] = True
    delete_ungraded_folders: Optional[bool] = True
    clean_all_assignments: Optional[bool] = True
    dry_run: Optional[bool] = False

class PackGradedRequest(BaseModel):
    target_dir: Optional[str] = None
    output_dir: Optional[str] = None
    zip_name: Optional[str] = None
    compress_pdf: Optional[bool] = True
    delete_originals: Optional[bool] = False
    clean_in_place: Optional[bool] = False
    quality: Optional[int] = 28
    max_dim: Optional[int] = 2048
    under_100m: Optional[bool] = True
    split: Optional[int] = None
    dry_run: Optional[bool] = False
    only_graded: Optional[bool] = True
    max_student_no: Optional[int] = None

class SetScoreColumnRequest(BaseModel):
    col: int
    assignment_name: Optional[str] = None

@app.get("/api/stats")
def get_stats():
    return store.get_stats()

@app.get("/api/config")
def get_config():
    active_col = getattr(config, "TARGET_SCORE_COL", 7)
    from openpyxl.utils import get_column_letter
    q_pdf = config.get_question_pdf()
    sol_pdf = config.get_solution_pdf()
    has_q = q_pdf.exists()
    has_sol = sol_pdf.exists()
    
    warnings = []
    if not has_sol:
        warnings.append("未检测到本次作业的标准答案 PDF（建议将答案放入作业目录）")
    if not has_q:
        warnings.append("未检测到本次作业的题目卷 PDF（建议将题目放入作业目录）")

    return {
        "course_name": getattr(config, "COURSE_NAME", "Course"),
        "assignment_name": getattr(config, "ASSIGNMENT_NAME", "Assignment 2"),
        "target_score_col": active_col,
        "target_col_letter": get_column_letter(active_col),
        "excel_file": config.EXCEL_PATH.name if config.EXCEL_PATH.exists() else None,
        "question_pdf": q_pdf.name if has_q else None,
        "solution_pdf": sol_pdf.name if has_sol else None,
        "has_question": has_q,
        "has_solution": has_sol,
        "warnings": warnings,
        "default_model": getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash"),
        "work_dir": str(config.WORK_DIR),
    }


@app.get("/api/score-columns")
def get_score_columns_endpoint():
    try:
        from opengrader.excel_handler import discover_score_columns
    except ImportError:
        from .excel_handler import discover_score_columns
    cols = discover_score_columns()
    active_col = getattr(config, "TARGET_SCORE_COL", 7)
    from openpyxl.utils import get_column_letter
    active_name = "Score"
    for c in cols:
        if c["col"] == active_col:
            active_name = c["header"]
            break
    return {
        "active_col": active_col,
        "active_col_letter": get_column_letter(active_col),
        "active_col_name": active_name,
        "assignment_name": getattr(config, "ASSIGNMENT_NAME", "Assignment 2"),
        "columns": cols
    }

@app.post("/api/set-score-column")
def set_score_column_endpoint(req: SetScoreColumnRequest):
    try:
        store.switch_score_column(req.col, req.assignment_name)
        from openpyxl.utils import get_column_letter
        return {
            "success": True,
            "active_col": req.col,
            "active_col_letter": get_column_letter(req.col),
            "assignment_name": getattr(config, "ASSIGNMENT_NAME", "Assignment 2"),
            "stats": store.get_stats()
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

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
    search: Optional[str] = None,
    refresh: bool = Query(False)
):
    if refresh:
        store.load()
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

@app.post("/api/rescan")
def rescan_store():
    store.load()
    return {"success": True, "total": len(store.get_all()), "stats": store.get_stats()}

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
        import traceback
        traceback.print_exc()
        print(f"❌ [AI Grade Error] Student {student_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/students/{student_id}/clear-ai")
def clear_student_ai(student_id: str):
    s = store.get_by_id(student_id)
    if s:
        s["ai_suggestion"] = None
        store.save()
    return {"success": True, "student": s}

@app.post("/api/students/{student_id}/verify-error")
def verify_error_endpoint(student_id: str, req: VerifyErrorRequest):
    try:
        model = req.model or getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
        verdict = verify_single_error(
            student_id=student_id,
            error_item=req.error_item,
            verifier_model=model
        )
        return {
            "success": True,
            "error_index": req.error_index,
            "verdict": verdict
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/students/{student_id}/apply-verification")
def apply_verification_endpoint(student_id: str, req: ApplyVerificationRequest):
    s = store.get_by_id(student_id)
    if not s:
        raise HTTPException(status_code=404, detail="Student not found")
    
    ai_sugg = s.get("ai_suggestion")
    if not ai_sugg or "error_list" not in ai_sugg:
        raise HTTPException(status_code=400, detail="No active AI suggestion found")

    err_list = ai_sugg.get("error_list", [])
    if req.error_index < 0 or req.error_index >= len(err_list):
        raise HTTPException(status_code=400, detail="Invalid error index")

    if req.action == "reject":
        # Remove this false positive error
        removed_err = err_list.pop(req.error_index)
        q_label = removed_err.get("q")
        if q_label and "questions" in ai_sugg:
            other_errs = [e for e in err_list if e.get("q") == q_label]
            if not other_errs:
                for q_obj in ai_sugg["questions"]:
                    if q_obj.get("q") == q_label:
                        q_obj["status"] = "CORRECT"
                        q_obj["note"] = "经高级AI校验推导成立，无扣分错误"

    elif req.action == "modify":
        if req.verdict:
            target = err_list[req.error_index]
            if req.verdict.get("revised_detail_en"):
                target["detail_en"] = req.verdict["revised_detail_en"]
            if req.verdict.get("verdict_zh"):
                target["title_zh"] = req.verdict["verdict_zh"]
            if "confirmed_deduction_tiers" in req.verdict:
                target["deduction_tiers"] = req.verdict["confirmed_deduction_tiers"]

    # Recalculate suggested grade based on updated deduction tiers
    total_tiers = sum(int(e.get("deduction_tiers", 1)) for e in err_list)
    ladder = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+"]
    new_grade = ladder[min(total_tiers, len(ladder) - 1)]
    ai_sugg["suggested_grade"] = new_grade
    ai_sugg["error_count"] = len(err_list)
    
    store.set_ai_suggestion(student_id, ai_sugg)
    return {
        "success": True,
        "student": s,
        "suggestion": ai_sugg
    }

@app.post("/api/clear-ai-cache")
def clear_all_ai_cache():
    count = 0
    for s in store.get_all():
        if s.get("ai_suggestion") is not None:
            s["ai_suggestion"] = None
            count += 1
    store.save()
    return {"success": True, "cleared_count": count}

@app.post("/api/pack-graded")
def pack_graded_endpoint(req: Optional[PackGradedRequest] = None):
    try:
        from opengrader.cleaner import (
            clean_and_compress_graded_folder,
            create_submission_zip,
            create_under100m_submission_zip,
            create_split_submission_zips,
        )
    except ImportError:
        try:
            from .cleaner import (
                clean_and_compress_graded_folder,
                create_submission_zip,
                create_under100m_submission_zip,
                create_split_submission_zips,
            )
        except ImportError:
            from cleaner import (
                clean_and_compress_graded_folder,
                create_submission_zip,
                create_under100m_submission_zip,
                create_split_submission_zips,
            )

    req = req or PackGradedRequest()
    target_dir = Path(req.target_dir).resolve() if req.target_dir else getattr(config, "WORK_DIR", Path.cwd())

    # Output to outputs/<assignment> and package root outputs
    assign_slug = getattr(config, "ASSIGNMENT_NAME", "graded").replace(" ", "").lower()
    default_out = (config.PACKAGE_DIR.parent / "outputs" / assign_slug)
    output_dir = Path(req.output_dir).resolve() if req.output_dir else default_out
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        stats = {}
        # Only clean in-place if explicitly asked
        if req.clean_in_place or (req.delete_originals and not req.under_100m):
            stats = clean_and_compress_graded_folder(
                target_dir=target_dir,
                compress_pdf=bool(req.compress_pdf),
                max_dim=req.max_dim or 2048,
                quality=req.quality or 80,
                delete_originals=bool(req.delete_originals),
                dry_run=bool(req.dry_run),
            )

        zip_paths = []
        if not req.dry_run:
            only_graded = True if req.only_graded is None else bool(req.only_graded)
            if req.under_100m:
                zp = create_under100m_submission_zip(
                    target_dir=target_dir,
                    output_dest=output_dir,
                    zip_name=req.zip_name,
                    dpi=66,
                    quality=req.quality or 28,
                    only_graded=only_graded,
                    max_student_no=req.max_student_no,
                )
                zip_paths.append(zp)
            elif req.split and req.split > 1:
                zps = create_split_submission_zips(
                    target_dir=target_dir,
                    output_dest=output_dir,
                    num_parts=req.split,
                    zip_prefix=req.zip_name,
                    only_graded=only_graded,
                )
                zip_paths.extend(zps)
            else:
                zp = create_submission_zip(
                    target_dir=target_dir,
                    output_dest=output_dir,
                    zip_name=req.zip_name,
                    only_graded=only_graded,
                )
                zip_paths.append(zp)

        # Also copy resulting zip to target_dir if target_dir != output_dir for direct access
        for p in list(zip_paths):
            try:
                dest_in_target = target_dir / p.name
                if dest_in_target != p:
                    shutil.copy2(str(p), str(dest_in_target))
            except Exception:
                pass

        return {
            "success": True,
            "stats": stats,
            "zip_files": [
                {
                    "name": p.name,
                    "path": str(p),
                    "size": p.stat().st_size if p.exists() else 0,
                    "download_url": f"/api/download-zip?path={p}"
                }
                for p in zip_paths
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/download-zip")
def download_zip(path: str):
    p = Path(path).resolve()
    if not p.exists() or p.suffix.lower() != ".zip":
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(
        path=str(p),
        filename=p.name,
        media_type="application/zip",
    )


@app.post("/api/archive-cleanup")
def archive_cleanup_endpoint(req: Optional[ArchiveCleanupRequest] = None):
    req = req or ArchiveCleanupRequest()
    try:
        from opengrader.cleaner import cleanup_assignment_residuals
    except ImportError:
        try:
            from .cleaner import cleanup_assignment_residuals
        except ImportError:
            from cleaner import cleanup_assignment_residuals

    results = []
    work_dir = Path(getattr(config, "WORK_DIR", Path.cwd())).resolve()

    if req.clean_all_assignments:
        parent_dir = work_dir.parent
        candidate_dirs = [
            d for d in sorted(parent_dir.iterdir())
            if d.is_dir() and "assignment" in d.name.lower()
        ] if parent_dir.is_dir() else [work_dir]
    elif req.target_dirs:
        candidate_dirs = [Path(d).resolve() for d in req.target_dirs]
    else:
        candidate_dirs = [work_dir]

    total_saved_bytes = 0
    for d in candidate_dirs:
        if d.exists() and d.is_dir():
            res = cleanup_assignment_residuals(
                target_dir=d,
                backup_to_outputs=True,
                delete_originals_in_graded=bool(req.delete_originals_in_graded),
                delete_ungraded_folders=bool(req.delete_ungraded_folders),
                dry_run=bool(req.dry_run),
            )
            results.append(res)
            total_saved_bytes += res["total_saved_bytes"]

    return {
        "success": True,
        "results": results,
        "total_saved_bytes": total_saved_bytes,
        "total_saved_mb": round(total_saved_bytes / (1024 * 1024), 2),
        "total_saved_gb": round(total_saved_bytes / (1024 * 1024 * 1024), 2),
    }



import threading
import time

def safe_print(*args, **kwargs):
    try:
        print(*args, **kwargs)
    except Exception:
        pass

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

    def start(
        self, 
        limit: Optional[int] = None, 
        force: bool = False, 
        model: Optional[str] = None,
        start_student_no: Optional[int] = None,
        end_student_no: Optional[int] = None
    ):
        if self.is_running:
            return False
        store.load()
        self.is_running = True
        self.stop_requested = False
        self.total = 0
        self.current = 0
        self.success_count = 0
        self.fail_count = 0
        self.last_error = None
        self.model = model or getattr(config, "DEFAULT_AI_MODEL", "gemini-3.5-flash")
        self.status_detail = f"正在初始化后台批改 ({self.model})..."

        def run():
            try:
                for step in batch_grade_students(
                    limit=limit, 
                    force=force, 
                    model_name=self.model,
                    start_student_no=start_student_no,
                    end_student_no=end_student_no
                ):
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
                        safe_print(f"[Batch AI] ✅ [{self.current}/{self.total}] {step['name']} -> {step['suggested_grade']}")
                    else:
                        self.fail_count += 1
                        self.last_error = f"{step['name']}: {step.get('error')}"
                        self.status_detail = f"失败 {step['name']}: {step.get('error')}"
                        safe_print(f"❌ [Batch AI 失败] [{self.current}/{self.total}] {self.last_error}")
                    time.sleep(0.5)
            except Exception as e:
                self.last_error = str(e)
                self.status_detail = f"异常终止: {e}"
                safe_print(f"❌ [Batch AI 异常终止] {e}")
            finally:
                self.is_running = False
                if not self.stop_requested:
                    self.status_detail = "批改完成"

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self.stop_requested = True

    def reset(self):
        self.stop_requested = True
        self.is_running = False
        self.total = 0
        self.current = 0
        self.success_count = 0
        self.fail_count = 0
        self.last_error = None
        self.status_detail = "就绪"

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
@app.post("/api/ai-batch-start")
def start_batch_ai(req: BatchAiRequest):
    started = bg_grader.start(
        limit=req.limit, 
        force=req.force, 
        model=req.model,
        start_student_no=req.start_student_no,
        end_student_no=req.end_student_no
    )
    if not started:
        raise HTTPException(status_code=400, detail="后台评估任务已在运行中")
    return {"success": True, "progress": bg_grader.get_progress()}

@app.get("/api/batch-ai/progress")
@app.get("/api/ai-batch-status")
def get_batch_ai_progress():
    return bg_grader.get_progress()

@app.post("/api/batch-ai/stop")
@app.post("/api/ai-batch-stop")
def stop_batch_ai():
    bg_grader.stop()
    return {"success": True, "message": "已发送停止请求"}

@app.post("/api/ai-batch-reset")
def reset_batch_ai():
    bg_grader.reset()
    return {"success": True, "message": "已强制复位后台AI状态"}

@app.post("/api/ai-batch-retry-failed")
def retry_failed_batch_ai():
    bg_grader.reset()
    started = bg_grader.start(limit=None, force=False)
    return {"success": started, "progress": bg_grader.get_progress()}

@app.post("/api/autopilot/start")
def start_autopilot(req: Optional[AutoPilotRequest] = None):
    start_no = req.start_student_no if req and req.start_student_no is not None else None
    end_no = req.end_student_no if req and req.end_student_no is not None else None
    model = req.model if req and req.model else getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
    force = bool(req.force) if req and req.force is not None else False
    started = autopilot.start(start_student_no=start_no, end_student_no=end_no, model_name=model, force=force)
    if not started:
        raise HTTPException(status_code=400, detail="AutoPilot 任务已在运行中")
    return {"success": True, "progress": autopilot.get_progress()}

@app.get("/api/autopilot/status")
def get_autopilot_status():
    return autopilot.get_progress()

@app.post("/api/autopilot/stop")
def stop_autopilot():
    autopilot.stop()
    return {"success": True, "message": "已发送 AutoPilot 停止请求"}

class ArbitrateStudentRequest(BaseModel):
    model: Optional[str] = None

@app.post("/api/students/{student_id}/arbitrate")
def arbitrate_single_student_endpoint(student_id: str, req: Optional[ArbitrateStudentRequest] = None):
    try:
        model = req.model if req and req.model else getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
        res = autopilot.arbitrate_student(student_id=student_id, verifier_model=model)
        return res
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/reset-grades-from")
def reset_grades_from_endpoint(req: ResetGradesRequest):
    count = store.reset_grades_from(req.start_student_no)
    return {
        "success": True,
        "reset_count": count,
        "message": f"已成功重置第 {req.start_student_no} 份及以后的全部成绩与盖章（共 {count} 人），前 {req.start_student_no - 1} 份完好保留"
    }

@app.post("/api/sync")
@app.post("/api/sync-excel")
def sync_excel():
    try:
        count = store.sync_to_excel()
        return {
            "success": True,
            "updated_count": count,
            "excel_path": str(config.EXCEL_PATH),
            "column": getattr(config, "TARGET_SCORE_COL", 7)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/auto-zero")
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
    sol_pdf = config.get_solution_pdf()
    if not sol_pdf.exists():
        raise HTTPException(status_code=404, detail="未检测到标准答案 PDF")
    try:
        doc = pymupdf.open(str(sol_pdf))
        # Support both 0-indexed and 1-indexed page requests
        idx = page_num if 0 <= page_num < len(doc) else (page_num - 1 if 1 <= page_num <= len(doc) else -1)
        if idx < 0 or idx >= len(doc):
            raise HTTPException(status_code=404, detail="Page out of range")
        page = doc[idx]
        scale = dpi / 72.0
        mat = pymupdf.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img_bytes = pix.tobytes("jpg")
        doc.close()
        return Response(content=img_bytes, media_type="image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/solution/page-count")
@app.get("/api/solution/pages")
def get_solution_page_count():
    import pymupdf
    sol_pdf = config.get_solution_pdf()
    if not sol_pdf.exists():
        return {"page_count": 0, "has_solution": False, "filename": None}
    try:
        doc = pymupdf.open(str(sol_pdf))
        cnt = len(doc)
        doc.close()
        return {"page_count": cnt, "has_solution": True, "filename": sol_pdf.name}
    except Exception:
        return {"page_count": 0, "has_solution": False, "filename": None}

@app.get("/api/question/page/{page_num}")
def get_question_page(page_num: int, dpi: int = Query(130, ge=72, le=300)):
    import pymupdf
    q_pdf = config.get_question_pdf()
    if not q_pdf.exists():
        raise HTTPException(status_code=404, detail="未检测到题目卷 PDF")
    try:
        doc = pymupdf.open(str(q_pdf))
        idx = page_num if 0 <= page_num < len(doc) else (page_num - 1 if 1 <= page_num <= len(doc) else -1)
        if idx < 0 or idx >= len(doc):
            raise HTTPException(status_code=404, detail="Page out of range")
        page = doc[idx]
        scale = dpi / 72.0
        mat = pymupdf.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img_bytes = pix.tobytes("jpg")
        doc.close()
        return Response(content=img_bytes, media_type="image/jpeg")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/question/page-count")
@app.get("/api/question/pages")
def get_question_page_count():
    import pymupdf
    q_pdf = config.get_question_pdf()
    if not q_pdf.exists():
        return {"page_count": 0, "has_question": False, "filename": None}
    try:
        doc = pymupdf.open(str(q_pdf))
        cnt = len(doc)
        doc.close()
        return {"page_count": cnt, "has_question": True, "filename": q_pdf.name}
    except Exception:
        return {"page_count": 0, "has_question": False, "filename": None}


# Mount static web UI
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

@app.get("/")
def index():
    idx_path = STATIC_DIR / "index.html"
    if idx_path.exists():
        return FileResponse(str(idx_path))
    return HTMLResponse("<h1>OpenGrader</h1><p>Web UI index.html not found in static directory.</p>")
