import os
import shutil
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
import openpyxl
from openpyxl.utils import get_column_letter

try:
    from opengrader import config
except ImportError:
    try:
        from . import config
    except ImportError:
        import config

def discover_score_columns(wb_path: Optional[Path] = None, sheet_name: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Scans the Excel header row to discover all score columns (e.g. A1 Score, A2 Score, etc.).
    Returns a list of dicts: [{'col': 6, 'letter': 'F', 'header': 'A1 Score', 'is_active': False}, ...]
    """
    path = wb_path or config.EXCEL_PATH
    if not path.exists():
        return []

    wb = openpyxl.load_workbook(path, data_only=True)
    s_name = sheet_name or config.SHEET_NAME
    if s_name not in wb.sheetnames:
        s_name = wb.sheetnames[0]
    ws = wb[s_name]

    active_col = getattr(config, "TARGET_SCORE_COL", 7)
    score_cols = []
    
    header_row = getattr(config, "HEADER_ROW", 11)
    for c in range(1, ws.max_column + 1):
        val = ws.cell(header_row, c).value
        if not val:
            continue
        header_text = str(val).strip()
        header_lower = header_text.lower()
        
        # Match score headers like 'A1 Score', 'A2 Score', 'Assignment 1', etc., avoiding Total/Remark/No/Name
        if any(skip in header_lower for skip in ("total", "remark", "subclass", "email", "uni. no", "no.")):
            continue
            
        if "score" in header_lower or "assignment" in header_lower or "hw" in header_lower or re.search(r'\ba\d+\b', header_lower):
            score_cols.append({
                "col": c,
                "letter": get_column_letter(c),
                "header": header_text,
                "is_active": (c == active_col)
            })

    # If no headers detected with the pattern, provide default assignments A1-A5 (cols 6-10)
    if not score_cols:
        for c in range(6, 11):
            val = ws.cell(header_row, c).value
            h_text = str(val).strip() if val else f"A{c-5} Score"
            score_cols.append({
                "col": c,
                "letter": get_column_letter(c),
                "header": h_text,
                "is_active": (c == active_col)
            })

    wb.close()
    return score_cols

def get_excel_students(score_col: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    Reads students list and existing scores from Excel Sheet.
    Dynamically falls back to available sheets if the configured one is missing.
    """
    if not config.EXCEL_PATH.exists():
        return []

    target_score_col = score_col or getattr(config, "TARGET_SCORE_COL", 7)

    wb = openpyxl.load_workbook(config.EXCEL_PATH, data_only=True)
    sheet_name = config.SHEET_NAME
    if sheet_name not in wb.sheetnames:
        sheet_name = wb.sheetnames[0]
        print(f"Notice: Configured sheet '{config.SHEET_NAME}' not found, using first sheet '{sheet_name}'")

    ws = wb[sheet_name]
    students = []

    for r in range(config.STUDENT_START_ROW, ws.max_row + 1):
        name_val = ws.cell(r, config.COL_NAME).value
        if name_val is None or not str(name_val).strip():
            continue

        name = str(name_val).strip()
        uni_no = ws.cell(r, config.COL_UNI_NO).value
        subclass = ws.cell(r, config.COL_SUBCLASS).value
        email = ws.cell(r, config.COL_EMAIL).value
        score_val = ws.cell(r, target_score_col).value
        remark = ws.cell(r, config.COL_REMARK).value

        uni_no_str = ""
        if uni_no is not None:
            try:
                uni_no_str = str(int(float(uni_no)))
            except (ValueError, TypeError):
                uni_no_str = str(uni_no).strip()

        students.append({
            "row": r,
            "no": ws.cell(r, config.COL_NO).value,
            "uni_no": uni_no_str,
            "name": name,
            "subclass": str(subclass).strip() if subclass else "",
            "email": str(email).strip() if email else "",
            "existing_score": float(score_val) if isinstance(score_val, (int, float)) else None,
            "existing_remark": str(remark).strip() if remark else "",
        })

    wb.close()
    return students

def backup_excel() -> Path:
    """Creates a timestamped backup of the Excel file before modifying it."""
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    course_clean = getattr(config, "COURSE_NAME", "Grades").replace(" ", "_")
    backup_path = config.BACKUP_DIR / f"{course_clean}_backup_{timestamp}.xlsx"
    shutil.copy2(config.EXCEL_PATH, backup_path)
    return backup_path

def write_scores_to_excel(grade_updates: Dict[str, Dict[str, Any]], score_col: Optional[int] = None) -> int:
    """
    Writes grades back to Excel in the specified score column.
    grade_updates: { uni_no_or_name: { 'score': 1.8, 'grade': 'A', 'remark': '...' } }
    """
    if not grade_updates:
        return 0

    target_score_col = score_col or getattr(config, "TARGET_SCORE_COL", 7)

    backup_path = backup_excel()
    print(f"Backed up Excel to: {backup_path}")

    wb = openpyxl.load_workbook(config.EXCEL_PATH)
    sheet_name = config.SHEET_NAME if config.SHEET_NAME in wb.sheetnames else wb.sheetnames[0]
    ws = wb[sheet_name]

    updated_count = 0
    for r in range(config.STUDENT_START_ROW, ws.max_row + 1):
        name_val = ws.cell(r, config.COL_NAME).value
        if not name_val:
            continue
        clean_name = str(name_val).strip().lower()

        uni_val = ws.cell(r, config.COL_UNI_NO).value
        uni_no_str = ""
        if uni_val is not None:
            try:
                uni_no_str = str(int(float(uni_val)))
            except (ValueError, TypeError):
                uni_no_str = str(uni_val).strip()

        row_key = f"row_{r}"

        item = None
        if uni_no_str and uni_no_str in grade_updates:
            item = grade_updates[uni_no_str]
        elif row_key in grade_updates:
            item = grade_updates[row_key]
        elif clean_name in grade_updates:
            item = grade_updates[clean_name]

        if item is not None:
            score = item.get("score")
            remark = item.get("remark")

            if score is not None:
                ws.cell(r, target_score_col, value=float(score))
                updated_count += 1
            if remark:
                existing_rem = str(ws.cell(r, config.COL_REMARK).value or "")
                if remark not in existing_rem:
                    ws.cell(r, config.COL_REMARK, value=f"{existing_rem} {remark}".strip())

    wb.save(config.EXCEL_PATH)
    wb.close()
    return updated_count

