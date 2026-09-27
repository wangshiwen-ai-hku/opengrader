import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
import openpyxl
try:
    from opengrader import config
except ImportError:
    try:
        from . import config
    except ImportError:
        import config

def get_excel_students() -> List[Dict[str, Any]]:
    """
    Reads students list and existing scores from Excel Sheet.
    Dynamically falls back to available sheets if the configured one is missing.
    """
    if not config.EXCEL_PATH.exists():
        return []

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
        a1_score = ws.cell(r, config.COL_A1_SCORE).value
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
            "existing_score": float(a1_score) if isinstance(a1_score, (int, float)) else None,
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

def write_scores_to_excel(grade_updates: Dict[str, Dict[str, Any]]) -> int:
    """
    Writes grades back to Excel.
    grade_updates: { uni_no_or_name: { 'score': 1.8, 'grade': 'A', 'remark': '...' } }
    """
    if not grade_updates:
        return 0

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
                ws.cell(r, config.COL_A1_SCORE, value=float(score))
                updated_count += 1
            if remark:
                existing_rem = str(ws.cell(r, config.COL_REMARK).value or "")
                if remark not in existing_rem:
                    ws.cell(r, config.COL_REMARK, value=f"{existing_rem} {remark}".strip())

    wb.save(config.EXCEL_PATH)
    wb.close()
    return updated_count
