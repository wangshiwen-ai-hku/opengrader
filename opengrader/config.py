import os
import sys
from pathlib import Path
from typing import Dict, Any, Optional, List

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Root of package
PACKAGE_DIR = Path(__file__).resolve().parent
APP_DIR = PACKAGE_DIR

# Determine Working Directory (can be set via env var or dynamically detected)
def get_work_dir() -> Path:
    env_dir = os.environ.get("GRADER_WORK_DIR")
    if env_dir:
        p = Path(env_dir).resolve()
        if p.is_dir():
            return p

    # Check cwd
    cwd = Path.cwd().resolve()
    try:
        if any(("_assignsubmission_file" in p.name) for p in cwd.iterdir()):
            return cwd
        if any(p.name.endswith(".xlsx") and not p.name.startswith("~$") and "backup" not in p.name.lower() for p in cwd.iterdir()):
            return cwd
    except Exception:
        pass

    # Check cwd parent
    try:
        parent = cwd.parent
        if any(("_assignsubmission_file" in p.name) for p in parent.iterdir()):
            return parent
        if any(p.name.endswith(".xlsx") and not p.name.startswith("~$") and "backup" not in p.name.lower() for p in parent.iterdir()):
            return parent
    except Exception:
        pass

    # Check PACKAGE_DIR parent
    try:
        pkg_parent = PACKAGE_DIR.parent.parent
        if any(("_assignsubmission_file" in p.name) for p in pkg_parent.iterdir()):
            return pkg_parent
    except Exception:
        pass

    return cwd

WORK_DIR = get_work_dir()
BASE_DIR = WORK_DIR

# Auto-detect Excel File
def find_excel_file(work_dir: Path) -> Path:
    env_excel = os.environ.get("EXCEL_FILE")
    if env_excel:
        p = Path(env_excel)
        if not p.is_absolute():
            p = work_dir / p
        if p.exists():
            return p

    # Search in work_dir
    candidates = [
        f for f in sorted(work_dir.glob("*.xlsx")) 
        if not f.name.startswith("~$") and "backup" not in f.name.lower()
    ]
    if candidates:
        return candidates[0]

    # Search in parent
    parent_candidates = [
        f for f in sorted(work_dir.parent.glob("*.xlsx"))
        if not f.name.startswith("~$") and "backup" not in f.name.lower()
    ]
    if parent_candidates:
        return parent_candidates[0]

    return work_dir / "grades.xlsx"

EXCEL_PATH = find_excel_file(WORK_DIR)
DATA_FILE = WORK_DIR / "grades_data.json"
BACKUP_DIR = WORK_DIR / "backups"

# Auto-detect Solution PDF
def find_solution_pdf(work_dir: Path) -> Path:
    env_sol = os.environ.get("SOLUTION_PDF")
    if env_sol:
        p = Path(env_sol)
        if not p.is_absolute():
            p = work_dir / p
        if p.exists():
            return p

    assign_name = os.environ.get("ASSIGNMENT_NAME", "Assignment 2").lower()
    assign_num = "".join(c for c in assign_name if c.isdigit()) or "2"
    course_name = os.environ.get("COURSE_NAME", "Course").lower()
    course_code = "".join(c for c in course_name if c.isdigit()) or "course"

    import re

    # Priority 1: Match within work_dir
    for f in sorted(work_dir.glob("*.pdf")):
        if f.name.startswith(".") or "_assignsubmission_file" in f.name:
            continue
        nm = f.stem.lower()
        if any(k in nm for k in ("sol", "ans", "key")):
            return f

    # Priority 2: Match within parent dir ONLY if explicitly matching course AND assignment
    for f in sorted(work_dir.parent.glob("*.pdf")):
        if f.name.startswith("."):
            continue
        nm = f.stem.lower()
        if (course_code in nm or course_name in nm) and any(k in nm for k in ("sol", "ans", "key")):
            if re.search(rf"\b(a|assignment|hw)\s*0*{assign_num}\b", nm) or f"{assign_num}" in nm:
                return f

    return work_dir / "Solution.pdf"

# Auto-detect Question Paper PDF
def find_question_pdf(work_dir: Path) -> Path:
    env_q = os.environ.get("QUESTION_PDF")
    if env_q:
        p = Path(env_q)
        if not p.is_absolute():
            p = work_dir / p
        if p.exists():
            return p

    assign_name = os.environ.get("ASSIGNMENT_NAME", "Assignment 2").lower()
    assign_num = "".join(c for c in assign_name if c.isdigit()) or "2"
    course_name = os.environ.get("COURSE_NAME", "Course").lower()
    course_code = "".join(c for c in course_name if c.isdigit()) or "course"
    sol_name = find_solution_pdf(work_dir).name.lower()

    import re

    # Priority 1: Match within work_dir
    for f in sorted(work_dir.glob("*.pdf")):
        if f.name.startswith(".") or "_assignsubmission_file" in f.name or f.name.lower() == sol_name:
            continue
        nm = f.stem.lower()
        if not any(k in nm for k in ("sol", "ans", "key")) and any(k in nm for k in ("question", "assignment", "hw", "paper")):
            return f

    # Priority 2: Match in parent dir with strict course code AND assignment number
    for f in sorted(work_dir.parent.glob("*.pdf")):
        if f.name.startswith(".") or f.name.lower() == sol_name:
            continue
        nm = f.stem.lower()
        if (course_code in nm or course_name in nm) and not any(k in nm for k in ("sol", "ans", "key")):
            if re.search(rf"\b(a|assignment|hw)\s*0*{assign_num}\b", nm):
                return f

    return work_dir / "Assignment.pdf"



def get_solution_pdf() -> Path:
    return find_solution_pdf(WORK_DIR)

def get_question_pdf() -> Path:
    return find_question_pdf(WORK_DIR)

SOLUTION_PDF = get_solution_pdf()
QUESTIONS_PDF = get_question_pdf()


# Course and Assignment Meta
COURSE_NAME = os.environ.get("COURSE_NAME", "Course")
ASSIGNMENT_NAME = os.environ.get("ASSIGNMENT_NAME", "Assignment 1")

# Sheet & Columns Config
SHEET_NAME = os.environ.get("EXCEL_SHEET_NAME", "Assignment Score")
HEADER_ROW = int(os.environ.get("EXCEL_HEADER_ROW", "11"))
STUDENT_START_ROW = int(os.environ.get("EXCEL_STUDENT_START_ROW", "12"))

COL_NO = int(os.environ.get("COL_NO", "1"))               # A
COL_UNI_NO = int(os.environ.get("COL_UNI_NO", "2"))       # B
COL_NAME = int(os.environ.get("COL_NAME", "3"))           # C
COL_SUBCLASS = int(os.environ.get("COL_SUBCLASS", "4"))   # D
COL_EMAIL = int(os.environ.get("COL_EMAIL", "5"))         # E
COL_A1_SCORE = int(os.environ.get("COL_A1_SCORE", "6"))   # F
COL_A2_SCORE = int(os.environ.get("COL_A2_SCORE", "7"))   # G
COL_A3_SCORE = int(os.environ.get("COL_A3_SCORE", "8"))   # H
COL_A4_SCORE = int(os.environ.get("COL_A4_SCORE", "9"))   # I
COL_A5_SCORE = int(os.environ.get("COL_A5_SCORE", "10"))  # J
COL_TOTAL = int(os.environ.get("COL_TOTAL", "11"))        # K
COL_REMARK = int(os.environ.get("COL_REMARK", "12"))      # L

def get_default_score_col() -> int:
    env_col = os.environ.get("TARGET_SCORE_COL") or os.environ.get("COL_SCORE")
    if env_col:
        try:
            return int(env_col)
        except ValueError:
            pass
    assign_name = os.environ.get("ASSIGNMENT_NAME", "Assignment 2").lower()
    if "2" in assign_name:
        return COL_A2_SCORE
    elif "3" in assign_name:
        return COL_A3_SCORE
    elif "4" in assign_name:
        return COL_A4_SCORE
    elif "5" in assign_name:
        return COL_A5_SCORE
    elif "1" in assign_name:
        return COL_A1_SCORE
    return COL_A2_SCORE

TARGET_SCORE_COL = get_default_score_col()
COL_SCORE = TARGET_SCORE_COL

def set_active_score_col(col: int, assignment_name: Optional[str] = None):
    global TARGET_SCORE_COL, COL_SCORE, ASSIGNMENT_NAME
    TARGET_SCORE_COL = int(col)
    COL_SCORE = int(col)
    if assignment_name:
        ASSIGNMENT_NAME = str(assignment_name)

# Grade to Score Mapping
GRADE_MAP: Dict[str, float] = {
    "A+": 2.0,
    "A": 1.8,
    "A-": 1.6,
    "B+": 1.4,
    "B": 1.2,
    "B-": 1.0,
    "C+": 0.8,
    "C": 0.6,
    "C-": 0.4,
    "D+": 0.2,
    "0": 0.0,
}

# Number shortcut key mapping
KEY_TO_GRADE: Dict[str, str] = {
    "1": "A+",
    "2": "A",
    "3": "A-",
    "4": "B+",
    "5": "B",
    "6": "B-",
    "7": "C+",
    "8": "C",
    "9": "C-",
    "0": "D+",
    "x": "0",
}

# Web Server Config
HOST = os.environ.get("GRADER_HOST", "127.0.0.1")
PORT = int(os.environ.get("GRADER_PORT", "8765"))
AUTO_OPEN_BROWSER = os.environ.get("AUTO_OPEN_BROWSER", "true").lower() in ("true", "1", "yes")

# AI Model Config
DEFAULT_AI_MODEL = os.environ.get("DEFAULT_AI_MODEL", "gemini-3.5-flash")
