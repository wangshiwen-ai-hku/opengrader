"""
OpenGrader Submission Structure Adapter.

Handles switching between:
1. "nested" structure (Assignment 1 & 2 format):
   {BASE_DIR}/{Student Name}_{ID}_assignsubmission_file/{original_filename}.pdf
2. "flat" structure (Assignment 3 direct Moodle download format):
   {BASE_DIR}/{Student Name}_{ID}_assignsubmission_file_{original_filename}.pdf
"""

import os
import re
import shutil
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

# Regex to match Moodle submission flat filenames:
# e.g.: "Agarwal Daksh_21185408_assignsubmission_file_AGARWAL Daksh 1009 Assignment 3.pdf"
FLAT_PATTERN = re.compile(r"^(?P<prefix>.*?)_(?P<sub_id>\d+)_assignsubmission_file_(?P<orig_name>.+)$")

# Regex to match Moodle submission folder names:
# e.g.: "Agarwal Daksh_21185408_assignsubmission_file"
FOLDER_PATTERN = re.compile(r"^(?P<prefix>.*?)_(?P<sub_id>\d+)_assignsubmission_file$")


def detect_structure(target_dir: Path) -> Dict[str, Any]:
    """
    Detects whether target_dir uses 'nested' folders, 'flat' files, or a 'hybrid' structure.
    """
    target_dir = Path(target_dir).resolve()
    if not target_dir.is_dir():
        return {
            "type": "missing",
            "folder_count": 0,
            "flat_file_count": 0,
            "question_pdf": None,
            "solution_pdf": None,
        }

    folder_count = 0
    flat_file_count = 0
    q_pdf = None
    sol_pdf = None

    for entry in target_dir.iterdir():
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            if FOLDER_PATTERN.match(entry.name) or "_assignsubmission_file" in entry.name:
                folder_count += 1
        elif entry.is_file():
            nm = entry.name.lower()
            if "_assignsubmission_file" in entry.name:
                # Student flat submission
                if FLAT_PATTERN.match(entry.name):
                    flat_file_count += 1
            else:
                if any(k in nm for k in ("sol", "ans", "key")) and entry.suffix.lower() == ".pdf":
                    sol_pdf = entry.name
                elif any(k in nm for k in ("question", "assignment", "hw", "paper")) and entry.suffix.lower() == ".pdf":
                    q_pdf = entry.name

    if folder_count > 0 and flat_file_count == 0:
        st_type = "nested"
    elif flat_file_count > 0 and folder_count == 0:
        st_type = "flat"
    elif folder_count > 0 and flat_file_count > 0:
        st_type = "hybrid"
    else:
        st_type = "empty"

    return {
        "type": st_type,
        "folder_count": folder_count,
        "flat_file_count": flat_file_count,
        "question_pdf": q_pdf,
        "solution_pdf": sol_pdf,
    }


def convert_flat_to_folders(target_dir: Path, dry_run: bool = False) -> Dict[str, Any]:
    """
    Converts flat LMS submission files:
        {Name}_{ID}_assignsubmission_file_{OrigName}.pdf
    into nested folders (Assignment 1 & 2 format):
        {Name}_{ID}_assignsubmission_file/{OrigName}.pdf
    """
    target_dir = Path(target_dir).resolve()
    if not target_dir.is_dir():
        raise FileNotFoundError(f"Directory not found: {target_dir}")

    files_to_move: List[Tuple[Path, Path, str]] = []
    skipped = []

    for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_file() or entry.name.startswith("."):
            continue

        # Skip reference PDFs like Question / Solution
        if "_assignsubmission_file" not in entry.name:
            skipped.append(entry.name)
            continue

        m = FLAT_PATTERN.match(entry.name)
        if not m:
            skipped.append(entry.name)
            continue

        prefix = m.group("prefix")
        sub_id = m.group("sub_id")
        orig_name = m.group("orig_name")

        folder_name = f"{prefix}_{sub_id}_assignsubmission_file"
        dest_folder = target_dir / folder_name
        dest_file = dest_folder / orig_name
        files_to_move.append((entry, dest_file, folder_name))

    moved_count = 0
    if not dry_run:
        for src, dst, _ in files_to_move:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            moved_count += 1
    else:
        moved_count = len(files_to_move)

    return {
        "success": True,
        "dry_run": dry_run,
        "converted_count": moved_count,
        "skipped_count": len(skipped),
        "skipped_files": skipped,
    }


def convert_folders_to_flat(target_dir: Path, dry_run: bool = False) -> Dict[str, Any]:
    """
    Converts nested folders (Assignment 1 & 2 format):
        {Name}_{ID}_assignsubmission_file/{OrigName}.pdf
    into flat LMS submission files:
        {Name}_{ID}_assignsubmission_file_{OrigName}.pdf
    """
    target_dir = Path(target_dir).resolve()
    if not target_dir.is_dir():
        raise FileNotFoundError(f"Directory not found: {target_dir}")

    folders_to_flatten: List[Tuple[Path, List[Tuple[Path, Path]]]] = []

    for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if "_assignsubmission_file" not in entry.name:
            continue

        sub_files = []
        for f in entry.iterdir():
            if f.is_file() and not f.name.startswith("."):
                flat_name = f"{entry.name}_{f.name}"
                dest_file = target_dir / flat_name
                sub_files.append((f, dest_file))
        if sub_files:
            folders_to_flatten.append((entry, sub_files))

    flattened_count = 0
    if not dry_run:
        for folder_path, moves in folders_to_flatten:
            for src, dst in moves:
                shutil.move(str(src), str(dst))
                flattened_count += 1
            # Remove empty directory
            try:
                folder_path.rmdir()
            except OSError:
                pass
    else:
        flattened_count = sum(len(moves) for _, moves in folders_to_flatten)

    return {
        "success": True,
        "dry_run": dry_run,
        "flattened_count": flattened_count,
        "folders_count": len(folders_to_flatten),
    }

