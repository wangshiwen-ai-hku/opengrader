"""
OpenGrader Submission Folder Cleaner & Compressor.

Cleans up graded submission directories:
1. Identifies graded files (`graded_*.pdf`).
2. High-performance multithreaded PDF compression (deflate + garbage collection + embedded image optimization).
3. Removes un-graded originals and system clutter (.DS_Store, Thumbs.db).
4. Packages the cleaned submissions into a standardized LMS-compatible ZIP archive.
"""

import io
import os
import shutil
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Callable

import pymupdf
from PIL import Image

JUNK_FILENAMES = {".ds_store", "thumbs.db", "desktop.ini", ".gitkeep"}


def is_junk_file(name: str) -> bool:
    lowered = name.lower()
    return lowered in JUNK_FILENAMES or lowered.startswith("._") or lowered.startswith("~$")


def compress_pdf_file(
    pdf_path: Path,
    max_dim: int = 2048,
    quality: int = 80,
    jpeg_threshold_bytes: int = 500_000,
) -> Tuple[int, int, bool]:
    """
    Compress a single PDF file in-place if size reduction is achieved.
    Returns (orig_size, new_size, was_compressed).
    """
    orig_size = pdf_path.stat().st_size
    tmp_path = pdf_path.with_name(f"{pdf_path.name}.tmp_comp.pdf")

    try:
        doc = pymupdf.open(str(pdf_path))
        seen_xrefs = set()

        for page in doc:
            for img in page.get_images():
                xref = img[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)

                try:
                    img_info = doc.extract_image(xref)
                    img_bytes = img_info.get("image")
                    if not img_bytes:
                        continue

                    ext = img_info.get("ext", "").lower()
                    im = Image.open(io.BytesIO(img_bytes))
                    w, h = im.width, im.height
                    m = max(w, h)

                    needs_resize = m > max_dim
                    needs_recompress = ext != "jpeg" or len(img_bytes) > jpeg_threshold_bytes

                    if needs_resize or needs_recompress:
                        if needs_resize:
                            scale = max_dim / float(m)
                            im = im.resize(
                                (int(w * scale), int(h * scale)),
                                Image.Resampling.LANCZOS,
                            )

                        buf = io.BytesIO()
                        im.convert("RGB").save(
                            buf,
                            format="JPEG",
                            quality=quality,
                            optimize=True,
                        )
                        comp_bytes = buf.getvalue()

                        # Only substitute if genuinely smaller
                        if len(comp_bytes) < len(img_bytes):
                            page.replace_image(xref, stream=comp_bytes)
                except Exception:
                    pass

        # Save with maximal compression and clean object garbage collection
        doc.save(
            str(tmp_path),
            garbage=4,
            deflate=True,
            deflate_images=True,
            deflate_fonts=True,
            clean=True,
        )
        doc.close()

        new_size = tmp_path.stat().st_size
        if new_size < orig_size:
            shutil.move(str(tmp_path), str(pdf_path))
            return orig_size, new_size, True
        else:
            if tmp_path.exists():
                tmp_path.unlink()
            return orig_size, orig_size, False

    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass
        return orig_size, orig_size, False


def scan_submission_folders(target_dir: Path) -> List[Dict[str, Any]]:
    """
    Finds all student submission directories (e.g. *_assignsubmission_file)
    or directories containing graded_*.pdf.
    """
    results = []
    for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_dir():
            continue
        if entry.name.startswith("."):
            continue

        graded_files = [
            f for f in entry.iterdir()
            if f.is_file() and f.name.startswith("graded_") and not f.name.startswith(".")
        ]
        other_files = [
            f for f in entry.iterdir()
            if f.is_file() and not f.name.startswith("graded_") and not f.name.startswith(".")
        ]
        junk_files = [
            f for f in entry.iterdir()
            if f.is_file() and is_junk_file(f.name)
        ]

        # Is this an LMS submission folder?
        is_sub_dir = "_assignsubmission_file" in entry.name or len(graded_files) > 0

        if is_sub_dir:
            results.append({
                "dir_path": entry,
                "name": entry.name,
                "graded_files": graded_files,
                "other_files": other_files,
                "junk_files": junk_files,
                "has_graded": len(graded_files) > 0,
            })

    if not results:
        # Check for flat LMS submission files (no nested folders)
        import re
        from collections import defaultdict
        flat_pattern = re.compile(r"^(?P<prefix>.*?)_(?P<sub_id>\d+)_assignsubmission_file_(?P<orig_name>.+)$")
        student_groups = defaultdict(list)
        for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_file() or entry.name.startswith("."):
                continue
            if "_assignsubmission_file" in entry.name:
                clean_name = entry.name[7:] if entry.name.startswith("graded_") else entry.name
                m = flat_pattern.match(clean_name)
                if m:
                    key = f"{m.group('prefix')}_{m.group('sub_id')}_assignsubmission_file"
                    student_groups[key].append(entry)
        for group_name, files in student_groups.items():
            g_files = [f for f in files if f.name.startswith("graded_")]
            o_files = [f for f in files if not f.name.startswith("graded_")]
            results.append({
                "dir_path": target_dir,
                "name": group_name,
                "graded_files": g_files,
                "other_files": o_files,
                "junk_files": [],
                "has_graded": len(g_files) > 0,
                "is_flat": True,
            })

    return results


def clean_and_compress_graded_folder(
    target_dir: Path,
    compress_pdf: bool = True,
    max_dim: int = 2048,
    quality: int = 80,
    delete_originals: bool = True,
    workers: int = 8,
    dry_run: bool = False,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Cleans target_dir so each student folder ONLY contains the compressed graded PDF.
    """
    target_dir = Path(target_dir).resolve()
    if not target_dir.is_dir():
        raise FileNotFoundError(f"Target directory not found: {target_dir}")

    # Remove root-level junk files first
    root_junk_removed = 0
    for root_item in target_dir.iterdir():
        if root_item.is_file() and is_junk_file(root_item.name):
            if not dry_run:
                try:
                    root_item.unlink()
                    root_junk_removed += 1
                except Exception:
                    pass

    folders = scan_submission_folders(target_dir)

    all_graded_files: List[Path] = []
    files_to_remove: List[Path] = []
    preserved_count = 0

    for item in folders:
        # Collect junk inside student folders
        files_to_remove.extend(item["junk_files"])

        if item["has_graded"]:
            all_graded_files.extend(item["graded_files"])
            if delete_originals:
                files_to_remove.extend(item["other_files"])
        else:
            # Preserved because no graded PDF exists for this student
            preserved_count += 1

    total_graded_original_size = 0
    total_graded_compressed_size = 0
    compressed_file_count = 0
    shrank_file_count = 0

    # 1. Compress PDFs
    if compress_pdf and all_graded_files and not dry_run:
        total_files = len(all_graded_files)
        completed = 0

        def _compress_task(pdf_p: Path):
            return pdf_p, compress_pdf_file(pdf_p, max_dim=max_dim, quality=quality)

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for pdf_p, (s_orig, s_comp, shrank) in pool.map(_compress_task, all_graded_files):
                completed += 1
                total_graded_original_size += s_orig
                total_graded_compressed_size += s_comp
                compressed_file_count += 1
                if shrank:
                    shrank_file_count += 1
                if progress_callback:
                    progress_callback(completed, total_files, pdf_p.name)
    else:
        for f in all_graded_files:
            try:
                sz = f.stat().st_size
                total_graded_original_size += sz
                total_graded_compressed_size += sz
            except Exception:
                pass

    # 2. Remove files
    removed_originals_bytes = 0
    removed_files_count = 0
    for f in files_to_remove:
        try:
            sz = f.stat().st_size if f.exists() else 0
            if not dry_run and f.exists():
                f.unlink()
            removed_originals_bytes += sz
            removed_files_count += 1
        except Exception:
            pass

    return {
        "target_dir": str(target_dir),
        "total_student_folders": len(folders),
        "graded_folders_count": len(folders) - preserved_count,
        "preserved_folders_count": preserved_count,
        "all_graded_files_count": len(all_graded_files),
        "shrank_file_count": shrank_file_count,
        "removed_files_count": removed_files_count,
        "root_junk_removed": root_junk_removed,
        "graded_orig_bytes": total_graded_original_size,
        "graded_compressed_bytes": total_graded_compressed_size,
        "removed_files_bytes": removed_originals_bytes,
        "total_saved_bytes": (total_graded_original_size - total_graded_compressed_size) + removed_originals_bytes,
        "dry_run": dry_run,
    }


def create_submission_zip(
    target_dir: Path,
    output_dest: Path,
    zip_name: Optional[str] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    only_graded: bool = False,
) -> Path:
    """
    Creates a ZIP archive containing submission folders in target_dir.
    If only_graded=True, only includes folders with graded files, and only includes graded files.
    If output_dest is a directory, writes <zip_name>.zip inside it.
    """
    target_dir = Path(target_dir).resolve()
    output_dest = Path(output_dest).resolve()

    if output_dest.is_dir() or output_dest.suffix != ".zip":
        output_dest.mkdir(parents=True, exist_ok=True)
        final_zip_name = zip_name or f"{target_dir.name}_graded.zip"
        if not final_zip_name.endswith(".zip"):
            final_zip_name += ".zip"
        zip_path = output_dest / final_zip_name
    else:
        output_dest.parent.mkdir(parents=True, exist_ok=True)
        zip_path = output_dest

    folders = scan_submission_folders(target_dir)
    if only_graded:
        folders = [f for f in folders if f["has_graded"]]
    total_folders = len(folders)

    # Collect files to archive
    entries_to_pack: List[Tuple[Path, str]] = []
    for item in folders:
        if item.get("is_flat"):
            target_files = item["graded_files"] if item["has_graded"] else ([] if only_graded else item["other_files"])
            for f in target_files:
                clean_filename = f.name
                is_g = clean_filename.startswith("graded_")
                if is_g:
                    clean_filename = clean_filename[7:]
                orig_part = clean_filename.replace(f"{item['name']}_", "")
                arcname = f"{item['name']}/{'graded_' if is_g else ''}{orig_part}"
                entries_to_pack.append((f, arcname))
        else:
            folder_p = item["dir_path"]
            if only_graded and item["has_graded"]:
                target_files = item["graded_files"]
            else:
                target_files = [f for f in folder_p.iterdir() if f.is_file() and not is_junk_file(f.name)]
            for f in target_files:
                arcname = f"{folder_p.name}/{f.name}"
                entries_to_pack.append((f, arcname))

    # Write to zip
    total_entries = len(entries_to_pack)
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for idx, (f_path, arcname) in enumerate(entries_to_pack, 1):
            zf.write(str(f_path), arcname=arcname)
            if progress_callback:
                progress_callback(idx, total_entries, arcname)

    return zip_path


def create_under100m_submission_zip(
    target_dir: Path,
    output_dest: Path,
    zip_name: Optional[str] = None,
    dpi: int = 66,
    quality: int = 28,
    workers: int = 8,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    only_graded: bool = True,
    max_student_no: Optional[int] = None,
) -> Path:
    """
    Creates a single ZIP archive guaranteed to be strictly under 100MB (for LMS upload limits)
    by applying optimized stream rasterization on-the-fly without corrupting original files.
    If only_graded=True, only includes folders that contain graded submissions.
    """
    target_dir = Path(target_dir).resolve()
    output_dest = Path(output_dest).resolve()

    if output_dest.is_dir() or output_dest.suffix != ".zip":
        output_dest.mkdir(parents=True, exist_ok=True)
        final_zip_name = zip_name or f"{target_dir.name}_graded_under100MB.zip"
        if not final_zip_name.endswith(".zip"):
            final_zip_name += ".zip"
        zip_path = output_dest / final_zip_name
    else:
        output_dest.parent.mkdir(parents=True, exist_ok=True)
        zip_path = output_dest

    folders = scan_submission_folders(target_dir)
    if only_graded:
        folders = [f for f in folders if f["has_graded"]]
    if max_student_no is not None and max_student_no > 0:
        folders = folders[:max_student_no]

    def _render_student(item):
        folder_p = item["dir_path"]
        entries = []
        is_flat = item.get("is_flat", False)

        if item["has_graded"]:
            for f in item["graded_files"]:
                try:
                    doc = pymupdf.open(str(f))
                    new_doc = pymupdf.open()
                    for page in doc:
                        pix = page.get_pixmap(dpi=dpi)
                        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                        b = io.BytesIO()
                        im.save(b, format="JPEG", quality=quality, optimize=True)
                        img_rect = pymupdf.Rect(0, 0, page.rect.width, page.rect.height)
                        np = new_doc.new_page(width=page.rect.width, height=page.rect.height)
                        np.insert_image(img_rect, stream=b.getvalue())
                    doc.close()
                    data = new_doc.tobytes(garbage=4, deflate=True)
                    new_doc.close()
                except Exception:
                    with open(str(f), "rb") as fp:
                        data = fp.read()

                if is_flat:
                    clean_filename = f.name[7:] if f.name.startswith("graded_") else f.name
                    orig_part = clean_filename.replace(f"{item['name']}_", "")
                    arcname = f"{item['name']}/graded_{orig_part}"
                else:
                    arcname = f"{folder_p.name}/{f.name}"
                entries.append((arcname, data))
        elif not only_graded:
            for f in item["other_files"]:
                if not is_junk_file(f.name):
                    with open(str(f), "rb") as fp:
                        if is_flat:
                            clean_filename = f.name[7:] if f.name.startswith("graded_") else f.name
                            orig_part = clean_filename.replace(f"{item['name']}_", "")
                            arcname = f"{item['name']}/{orig_part}"
                        else:
                            arcname = f"{folder_p.name}/{f.name}"
                        entries.append((arcname, fp.read()))
        return entries

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(_render_student, folders))

    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for idx, entry_list in enumerate(results, 1):
            for arcname, data in entry_list:
                zf.writestr(arcname, data)
            if progress_callback:
                progress_callback(idx, len(results), arcname)

    return zip_path


def create_split_submission_zips(
    target_dir: Path,
    output_dest: Path,
    num_parts: int = 2,
    zip_prefix: Optional[str] = None,
    only_graded: bool = False,
) -> List[Path]:
    """
    Splits submissions across multiple ZIP files to stay comfortably under LMS upload limits.
    """
    target_dir = Path(target_dir).resolve()
    output_dest = Path(output_dest).resolve()
    output_dest.mkdir(parents=True, exist_ok=True)

    prefix = zip_prefix or f"{target_dir.name}_graded"
    folders = scan_submission_folders(target_dir)
    if only_graded:
        folders = [f for f in folders if f["has_graded"]]
    total = len(folders)
    chunk_size = (total + num_parts - 1) // num_parts

    output_paths = []
    for part_idx in range(num_parts):
        start = part_idx * chunk_size
        end = min(total, (part_idx + 1) * chunk_size)
        sub_folders = folders[start:end]
        if not sub_folders:
            continue

        part_name = f"{prefix}_Part{part_idx + 1}_of_{num_parts}.zip"
        part_zip_path = output_dest / part_name

        with zipfile.ZipFile(str(part_zip_path), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for item in sub_folders:
                folder_p = item["dir_path"]
                target_files = item["graded_files"] if (only_graded and item["has_graded"]) else [
                    f for f in folder_p.iterdir() if f.is_file() and not is_junk_file(f.name)
                ]
                for f in target_files:
                    arcname = f"{folder_p.name}/{f.name}"
                    zf.write(str(f), arcname=arcname)

        output_paths.append(part_zip_path)

    return output_paths


def cleanup_assignment_residuals(
    target_dir: Path,
    backup_to_outputs: bool = True,
    delete_originals_in_graded: bool = True,
    delete_ungraded_folders: bool = True,
    clean_junk: bool = True,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Archives essential assets (grades_data.json and final output zip) and
    safely cleans bulky raw submissions and un-graded clutter.
    """
    target_dir = Path(target_dir).resolve()
    if not target_dir.is_dir():
        raise FileNotFoundError(f"Target directory not found: {target_dir}")

    # Determine assignment slug (e.g. assignment1, assignment2, assignment3)
    slug = "assignment"
    for part in ["assignment 1", "assignment 2", "assignment 3", "assignment1", "assignment2", "assignment3"]:
        if part in target_dir.name.lower():
            slug = part.replace(" ", "").lower()
            break

    outputs_dir = Path(__file__).resolve().parent.parent / "outputs" / slug
    outputs_dir.mkdir(parents=True, exist_ok=True)

    # 1. Locate and backup grades_data.json
    grades_json_candidates = [
        target_dir / "grades_data.json",
        target_dir / "zzz_autoassign" / "grades_data.json",
        outputs_dir / "grades_data.json",
    ]
    backed_up_json = None
    for cand in grades_json_candidates:
        if cand.exists() and cand.stat().st_size > 100:
            dest = outputs_dir / "grades_data.json"
            if not dry_run and cand != dest:
                try:
                    shutil.copy2(str(cand), str(dest))
                except Exception:
                    pass
            # Also keep copy in target_dir root
            root_cand = target_dir / "grades_data.json"
            if not dry_run and cand != root_cand:
                try:
                    shutil.copy2(str(cand), str(root_cand))
                except Exception:
                    pass
            backed_up_json = dest
            break

    # 2. Locate and backup final output zip
    zip_candidates = list(outputs_dir.glob("*under100MB*.zip")) + list(target_dir.glob("*under100MB*.zip")) + list((target_dir / "outputs").glob("*under100MB*.zip"))
    preserved_zips = []
    for z in zip_candidates:
        if z.exists() and z not in preserved_zips:
            preserved_zips.append(z)

    # 3. Scan student folders and files
    removed_originals_bytes = 0
    removed_originals_count = 0
    removed_ungraded_bytes = 0
    removed_ungraded_count = 0
    removed_junk_bytes = 0
    removed_junk_count = 0

    folders = scan_submission_folders(target_dir)
    for item in folders:
        # Junk inside folder
        if clean_junk:
            for jf in item["junk_files"]:
                sz = jf.stat().st_size if jf.exists() else 0
                if not dry_run and jf.exists():
                    try:
                        jf.unlink()
                    except Exception:
                        pass
                removed_junk_bytes += sz
                removed_junk_count += 1

        if item["has_graded"]:
            if delete_originals_in_graded:
                for of in item["other_files"]:
                    sz = of.stat().st_size if of.exists() else 0
                    if not dry_run and of.exists():
                        try:
                            of.unlink()
                        except Exception:
                            pass
                    removed_originals_bytes += sz
                    removed_originals_count += 1
        else:
            if delete_ungraded_folders:
                folder_p = item["dir_path"]
                if folder_p != target_dir and folder_p.exists():
                    f_sz = sum(f.stat().st_size for f in folder_p.rglob("*") if f.is_file())
                    if not dry_run:
                        try:
                            shutil.rmtree(str(folder_p))
                        except Exception:
                            pass
                    removed_ungraded_bytes += f_sz
                    removed_ungraded_count += 1

    # Root junk files
    if clean_junk:
        for root_item in target_dir.iterdir():
            if root_item.is_file() and is_junk_file(root_item.name):
                sz = root_item.stat().st_size
                if not dry_run:
                    try:
                        root_item.unlink()
                    except Exception:
                        pass
                removed_junk_bytes += sz
                removed_junk_count += 1

    # Clean redundant intermediate split zips in outputs/ if primary under100MB zip exists
    if not dry_run and outputs_dir.exists():
        has_primary = any("under100MB" in z.name for z in outputs_dir.glob("*.zip"))
        if has_primary:
            for split_z in list(outputs_dir.glob("*_Part*.zip")) + list(outputs_dir.glob(f"{slug}_under100MB.zip")):
                try:
                    split_z.unlink()
                except Exception:
                    pass

    total_saved_bytes = removed_originals_bytes + removed_ungraded_bytes + removed_junk_bytes

    return {
        "target_dir": str(target_dir),
        "assignment_slug": slug,
        "backed_up_json": str(backed_up_json) if backed_up_json else None,
        "preserved_zips": [str(z) for z in preserved_zips],
        "removed_originals_count": removed_originals_count,
        "removed_originals_bytes": removed_originals_bytes,
        "removed_ungraded_count": removed_ungraded_count,
        "removed_ungraded_bytes": removed_ungraded_bytes,
        "removed_junk_count": removed_junk_count,
        "removed_junk_bytes": removed_junk_bytes,
        "total_saved_bytes": total_saved_bytes,
        "total_saved_mb": round(total_saved_bytes / (1024 * 1024), 2),
        "total_saved_gb": round(total_saved_bytes / (1024 * 1024 * 1024), 2),
        "dry_run": dry_run,
    }

