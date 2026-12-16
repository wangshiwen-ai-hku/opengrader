import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
try:
    from opengrader import config
    from opengrader.excel_handler import get_excel_students, write_scores_to_excel
    from opengrader.pdf_stamper import stamp_grade_on_pdf
except ImportError:
    try:
        from . import config
        from .excel_handler import get_excel_students, write_scores_to_excel
        from .pdf_stamper import stamp_grade_on_pdf
    except ImportError:
        import config
        from excel_handler import get_excel_students, write_scores_to_excel
        from pdf_stamper import stamp_grade_on_pdf
import threading


def _stamp_failure_reason(exc: Exception) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    lowered = text.lower()
    if "is no pdf" in lowered or "not a pdf" in lowered:
        return "提交文件不是 PDF（多半是图片改了扩展名），无法盖章"
    return text


class StudentStore:
    def __init__(self):
        self._lock = threading.Lock()
        self.students: List[Dict[str, Any]] = []
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.load()

    def _find_pdf_in_folder(self, folder_path: Path) -> Optional[str]:
        if not folder_path.is_dir():
            return None
        files = [f for f in folder_path.iterdir() if not f.name.startswith(".") and not f.name.startswith("graded_")]
        
        # 1. Exact .pdf match (pure original submission)
        for f in files:
            if f.name.lower().endswith(".pdf"):
                return f.name

        # 2. Check if any file is actually a PDF (e.g. missing extension)
        for f in files:
            if f.is_file():
                try:
                    with open(f, "rb") as fp:
                        header = fp.read(5)
                        if header.startswith(b"%PDF-"):
                            return f.name
                except Exception:
                    pass

        # 3. Fallback: If original files were cleaned/archived, use the graded_*.pdf!
        graded_files = [f for f in folder_path.iterdir() if not f.name.startswith(".") and f.name.startswith("graded_")]
        for f in graded_files:
            if f.name.lower().endswith(".pdf"):
                return f.name
        for f in graded_files:
            if f.is_file():
                try:
                    with open(f, "rb") as fp:
                        if fp.read(5).startswith(b"%PDF-"):
                            return f.name
                except Exception:
                    pass

        return None

    def scan_and_merge(self) -> List[Dict[str, Any]]:
        from collections import defaultdict
        excel_students = get_excel_students(score_col=getattr(config, "TARGET_SCORE_COL", 7))

        # Check for nested submission directories first
        base_dir = config.BASE_DIR
        submission_dirs = defaultdict(list)
        for entry in sorted(base_dir.iterdir(), key=lambda p: p.name):
            if entry.is_dir() and "_assignsubmission_file" in entry.name:
                name_prefix = entry.name.split("_")[0].strip().lower()
                submission_dirs[name_prefix].append(entry)

        # If no directories, check for flat LMS submission files
        submission_files = defaultdict(list)
        is_flat = False
        if not submission_dirs:
            import re
            flat_pattern = re.compile(r"^(.*?)_([0-9]+)_assignsubmission_file_(.*)$")
            for entry in sorted(base_dir.iterdir(), key=lambda p: p.name):
                if entry.is_file() and not entry.name.startswith(".") and not entry.name.startswith("graded_"):
                    m = flat_pattern.match(entry.name)
                    if m:
                        name_prefix = m.group(1).strip().lower()
                        submission_files[name_prefix].append(entry)
            if submission_files:
                is_flat = True

        # Load existing json cache if present
        existing_data = {}
        if config.DATA_FILE.exists():
            try:
                with open(config.DATA_FILE, "r", encoding="utf-8") as f:
                    saved_list = json.load(f)
                    for item in saved_list:
                        sid = str(item.get("uni_no") or item.get("id", ""))
                        if sid:
                            existing_data[sid] = item
                        existing_data[item["name"].strip().lower()] = item
            except Exception as e:
                print(f"Warning: Failed to load existing {config.DATA_FILE}: {e}")

        merged = []
        for i, s in enumerate(excel_students):
            clean_name = s["name"].strip().lower()
            student_id = str(s["uni_no"]) if s["uni_no"] else f"row_{s['row']}"
            prev = existing_data.get(student_id) or existing_data.get(clean_name, {})

            if is_flat:
                file_list = submission_files.get(clean_name, [])
                file_entry = file_list.pop(0) if file_list else None
                folder_name = ""
                pdf_name = file_entry.name if file_entry else None
                has_sub = bool(file_entry and pdf_name)
            else:
                # Folder match: pop the next folder matching this student's name
                folder_list = submission_dirs.get(clean_name, [])
                folder_entry = folder_list.pop(0) if folder_list else None
                folder_name = folder_entry.name if folder_entry else ""
                pdf_name = self._find_pdf_in_folder(folder_entry) if folder_entry else None
                has_sub = bool(folder_entry and pdf_name)

            # Preserve grade/score from JSON, or fallback to Excel existing_score
            grade = prev.get("grade")
            score = prev.get("score")
            remark = prev.get("remark", s["existing_remark"])
            stamped = prev.get("stamped", False)
            graded_at = prev.get("graded_at")
            ai_suggestion = prev.get("ai_suggestion", None)
            autopilot_review = prev.get("autopilot_review", None)

            if grade is None and score is None and s["existing_score"] is not None:
                score = float(s["existing_score"])
                # Reverse lookup grade from score
                for g, pts in config.GRADE_MAP.items():
                    if abs(pts - score) < 1e-4:
                        grade = g
                        break

            orig_filename = pdf_name or ""
            while orig_filename.startswith("graded_"):
                orig_filename = orig_filename[7:]
            orig_exists = (config.BASE_DIR / folder_name / orig_filename).exists() if (folder_name and orig_filename) else False
            has_graded_copy = bool(folder_name and pdf_name and (config.BASE_DIR / folder_name / f"graded_{orig_filename}").exists())

            is_archived = has_graded_copy and not orig_exists
            is_locked = bool(is_archived or (grade is not None and has_graded_copy))

            item = {
                "id": student_id,
                "index": i,
                "row": s["row"],
                "no": s["no"],
                "uni_no": s["uni_no"],
                "name": s["name"],
                "subclass": s["subclass"],
                "email": s["email"],
                "has_submission": has_sub,
                "folder_name": folder_name,
                "pdf_filename": pdf_name,
                "existing_score": s.get("existing_score"),
                "grade": grade,
                "score": score,
                "remark": remark,
                "stamped": stamped or has_graded_copy,
                "graded_at": graded_at,
                "ai_suggestion": ai_suggestion,
                "autopilot_review": autopilot_review,
                "is_archived": is_archived,
                "is_locked": is_locked,
                "has_graded_pdf": has_graded_copy,
                "has_score": grade is not None,
            }
            merged.append(item)

        return merged

    def load(self):
        self.students = self.scan_and_merge()
        self.by_id = {s["id"]: s for s in self.students}
        self.save()

    def save(self):
        with self._lock:
            with open(config.DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(self.students, f, ensure_ascii=False, indent=2)

    def get_all(self) -> List[Dict[str, Any]]:
        return self.students

    def get_by_id(self, student_id: str) -> Optional[Dict[str, Any]]:
        return self.by_id.get(student_id)

    def get_pdf_path(self, student_id: str, graded: bool = False) -> Optional[Path]:
        s = self.get_by_id(student_id)
        if not s or not s.get("has_submission") or not s.get("pdf_filename"):
            return None
        folder = config.BASE_DIR / s["folder_name"] if s.get("folder_name") else config.BASE_DIR

        orig_filename = s["pdf_filename"]
        while orig_filename.startswith("graded_"):
            orig_filename = orig_filename[7:]

        graded_path = folder / f"graded_{orig_filename}"
        orig_path = folder / orig_filename
        direct_path = folder / s["pdf_filename"]

        if graded:
            if graded_path.exists():
                return graded_path
            if direct_path.exists() and direct_path.name.startswith("graded_"):
                return direct_path
            if orig_path.exists():
                return orig_path
            return None

        # Viewing original / working copy:
        if orig_path.exists():
            return orig_path
        if graded_path.exists():
            return graded_path
        if direct_path.exists():
            return direct_path

        return None

    def graded_pdf_path(self, student: Dict[str, Any]) -> Optional[Path]:
        """Path of the stamped copy only. Missing files are not replaced by the original."""
        if not student.get("has_submission") or not student.get("pdf_filename"):
            return None
        orig_filename = student["pdf_filename"]
        while orig_filename.startswith("graded_"):
            orig_filename = orig_filename[7:]
        folder = config.BASE_DIR / student["folder_name"] if student.get("folder_name") else config.BASE_DIR
        path = folder / f"graded_{orig_filename}"
        if path.is_file() and path.stat().st_size > 0:
            return path
        direct = folder / student["pdf_filename"]
        if direct.is_file() and direct.name.startswith("graded_") and direct.stat().st_size > 0:
            return direct
        return None

    def annotate_file_status(self, student: Dict[str, Any]) -> Dict[str, Any]:
        grade = student.get("grade")
        student["has_score"] = grade not in (None, "") and student.get("score") is not None
        has_graded = self.graded_pdf_path(student) is not None
        student["has_graded_pdf"] = has_graded

        # Determine if locked/archived
        folder = config.BASE_DIR / student["folder_name"] if student.get("folder_name") else config.BASE_DIR
        orig_filename = student.get("pdf_filename") or ""
        while orig_filename.startswith("graded_"):
            orig_filename = orig_filename[7:]
        orig_exists = (folder / orig_filename).exists() if orig_filename else False

        student["is_archived"] = has_graded and not orig_exists
        student["is_locked"] = bool(student.get("is_archived") or (student.get("has_score") and has_graded))
        return student

    def audit_progress(self) -> Dict[str, int]:
        """Recount scores and real graded PDFs, and align the stamped flag with the file."""
        scored = 0
        pdfs = 0
        fixed = 0
        for student in self.students:
            self.annotate_file_status(student)
            if student["has_score"]:
                scored += 1
            if student["has_graded_pdf"]:
                pdfs += 1
            if bool(student.get("stamped")) != student["has_graded_pdf"]:
                fixed += 1
                student["stamped"] = student["has_graded_pdf"]
        self.save()
        return {
            "total": len(self.students),
            "scored_count": scored,
            "graded_pdf_count": pdfs,
            "stamp_flag_fixed": fixed,
        }

    def get_pdf_page_count(self, student_id: str, graded: bool = False) -> int:
        pdf_path = self.get_pdf_path(student_id, graded=graded)
        if not pdf_path or not pdf_path.exists():
            return 0
        try:
            import pymupdf
            doc = pymupdf.open(str(pdf_path))
            count = len(doc)
            doc.close()
            return count
        except Exception as e:
            print(f"Error reading page count for {student_id}: {e}")
            return 0

    def render_pdf_page_jpg(self, student_id: str, page_num: int, dpi: int = 130, graded: Optional[bool] = None, rotation: int = 0) -> Optional[bytes]:
        s = self.get_by_id(student_id)
        if not s:
            return None
        # If graded not explicitly specified, prefer graded PDF if student is stamped
        is_graded = graded if graded is not None else s.get("stamped", False)
        pdf_path = self.get_pdf_path(student_id, graded=is_graded)
        if not pdf_path or not pdf_path.exists():
            # Fallback to original
            pdf_path = self.get_pdf_path(student_id, graded=False)
        if not pdf_path or not pdf_path.exists():
            return None
        try:
            import pymupdf
            doc = pymupdf.open(str(pdf_path))
            if page_num < 0 or page_num >= len(doc):
                doc.close()
                return None
            page = doc[page_num]
            rot = rotation % 360
            scale = dpi / 72.0
            max_side = max(page.rect.width, page.rect.height)
            if max_side * scale > 2400:
                scale = 2400.0 / max_side
            mat = pymupdf.Matrix(scale, scale)
            if rot != 0:
                mat = mat.prerotate(rot)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            img_bytes = pix.tobytes("jpg")
            doc.close()
            return img_bytes
        except Exception as e:
            print(f"Error rendering page {page_num} for {student_id}: {e}")
            return None

    def get_solution_page_count(self) -> int:
        if not config.SOLUTION_PDF.exists():
            return 0
        try:
            import pymupdf
            doc = pymupdf.open(str(config.SOLUTION_PDF))
            count = len(doc)
            doc.close()
            return count
        except Exception:
            return 0

    def render_solution_page_jpg(self, page_num: int, dpi: int = 130) -> Optional[bytes]:
        if not config.SOLUTION_PDF.exists():
            return None
        try:
            import pymupdf
            doc = pymupdf.open(str(config.SOLUTION_PDF))
            if page_num < 0 or page_num >= len(doc):
                doc.close()
                return None
            page = doc[page_num]
            pix = page.get_pixmap(dpi=dpi)
            img_bytes = pix.tobytes("jpg")
            doc.close()
            return img_bytes
        except Exception:
            return None

    def set_grade(
        self, 
        student_id: str, 
        grade: str, 
        remark: str = "", 
        auto_stamp: bool = True,
        annotations: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        s = self.get_by_id(student_id)
        if not s:
            raise KeyError(f"Student ID {student_id} not found")

        grade = grade.strip().upper()
        if grade not in config.GRADE_MAP:
            raise ValueError(f"Invalid grade '{grade}'. Allowed: {list(config.GRADE_MAP.keys())}")

        score = config.GRADE_MAP[grade]
        s["grade"] = grade
        s["score"] = score
        s["remark"] = remark.strip()
        s["graded_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Auto stamp PDF if student submitted. A stamp failure still keeps the grade.
        stamp_error = None
        if auto_stamp and s["has_submission"] and s["pdf_filename"]:
            pdf_path = self.get_pdf_path(student_id, graded=False)
            if not pdf_path or not pdf_path.exists():
                s["stamped"] = False
                stamp_error = "找不到提交文件，无法生成批注 PDF"
            else:
                try:
                    stamp_grade_on_pdf(pdf_path, grade, annotations=annotations)
                    s["stamped"] = True
                except Exception as e:
                    print(f"Error stamping PDF for {s['name']}: {e}")
                    s["stamped"] = False
                    stamp_error = _stamp_failure_reason(e)

        self.save()
        if not stamp_error:
            return s
        result = dict(s)
        result["stamp_error"] = stamp_error
        return result


    def reset_grades_from(self, start_student_no: int = 12) -> int:
        """
        Resets grades, scores, remarks, stamped flags, and deletes graded_*.pdf
        for all students from start_student_no (1-indexed) onwards.
        Preserves students 1 to (start_student_no - 1) untouched.
        """
        start_idx = max(0, start_student_no - 1)
        count = 0
        with self._lock:
            for s in self.students[start_idx:]:
                s["grade"] = None
                s["score"] = None
                s["remark"] = ""
                s["stamped"] = False
                s["graded_at"] = None
                s["autopilot_review"] = None
                pdf_path = self.get_pdf_path(s["id"], graded=True)
                if pdf_path and pdf_path.exists():
                    try:
                        pdf_path.unlink()
                    except Exception:
                        pass
                count += 1
            self.save()
        return count

    def set_autopilot_review(self, student_id: str, review_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        s = self.get_by_id(student_id)
        if not s:
            return None
        s["autopilot_review"] = review_data
        self.save()
        return s

    def set_ai_suggestion(self, student_id: str, suggestion: Dict[str, Any]) -> Dict[str, Any]:
        s = self.get_by_id(student_id)
        if not s:
            raise KeyError(f"Student ID {student_id} not found")
        s["ai_suggestion"] = suggestion
        self.save()
        return s

    def sync_to_excel(self, score_col: Optional[int] = None) -> int:
        """
        Pushes all graded students to the Excel file in the target score column.
        """
        updates = {}
        for s in self.students:
            if s["score"] is not None:
                key = str(s["uni_no"]) if s["uni_no"] else f"row_{s['row']}"
                updates[key] = {
                    "score": s["score"],
                    "grade": s["grade"],
                    "remark": s["remark"],
                }
        target_col = score_col or getattr(config, "TARGET_SCORE_COL", 7)
        count = write_scores_to_excel(updates, score_col=target_col)
        return count

    def switch_score_column(self, col: int, assignment_name: Optional[str] = None) -> Dict[str, Any]:
        """
        Dynamically switches target grading column and updates existing scores from Excel.
        """
        config.set_active_score_col(col, assignment_name)
        excel_students = get_excel_students(score_col=col)
        excel_by_id = {s["uni_no"]: s for s in excel_students if s.get("uni_no")}
        excel_by_row = {f"row_{s['row']}": s for s in excel_students}

        for s in self.students:
            ex = excel_by_id.get(s.get("uni_no")) or excel_by_row.get(s.get("id"))
            if ex:
                s["existing_score"] = ex.get("existing_score")
                s["existing_remark"] = ex.get("existing_remark", "")
                if s["grade"] is None and ex.get("existing_score") is not None:
                    s["score"] = float(ex["existing_score"])
                    for g, pts in config.GRADE_MAP.items():
                        if abs(pts - s["score"]) < 1e-4:
                            s["grade"] = g
                            break
        self.save()
        return self.get_stats()

    def get_stats(self) -> Dict[str, Any]:
        total = len(self.students)
        has_sub = sum(1 for s in self.students if s["has_submission"])
        graded = sum(1 for s in self.students if s["grade"] is not None)
        ai_evaluated = sum(1 for s in self.students if s.get("ai_suggestion") is not None)
        pending = total - graded

        dist = {g: 0 for g in config.GRADE_MAP}
        for s in self.students:
            if s["grade"] in dist:
                dist[s["grade"]] += 1

        return {
            "total_students": total,
            "submissions_found": has_sub,
            "unsubmitted": total - has_sub,
            "graded_count": graded,
            "ai_evaluated_count": ai_evaluated,
            "pending_count": pending,
            "grade_distribution": dist,
        }

# Global store instance
store = StudentStore()
