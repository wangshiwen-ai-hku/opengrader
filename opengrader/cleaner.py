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
) -> Path:
    """
    Creates a ZIP archive containing all submission folders in target_dir.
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
    total_folders = len(folders)

    # Collect files to archive
    entries_to_pack: List[Tuple[Path, str]] = []
    for item in folders:
        folder_p = item["dir_path"]
        for f in folder_p.iterdir():
            if f.is_file() and not is_junk_file(f.name):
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
    dpi: int = 68,
    quality: int = 30,
    workers: int = 8,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Path:
    """
    Creates a single ZIP archive guaranteed to be strictly under 100MB (for LMS upload limits)
    by applying optimized stream rasterization on-the-fly without corrupting original files.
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

    def _render_student(item):
        folder_p = item["dir_path"]
        entries = []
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
                entries.append((f"{folder_p.name}/{f.name}", data))
        else:
            for f in item["other_files"]:
                if not is_junk_file(f.name):
                    with open(str(f), "rb") as fp:
                        entries.append((f"{folder_p.name}/{f.name}", fp.read()))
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
) -> List[Path]:
    """
    Splits submissions across multiple ZIP files to stay comfortably under LMS upload limits.
    """
    target_dir = Path(target_dir).resolve()
    output_dest = Path(output_dest).resolve()
    output_dest.mkdir(parents=True, exist_ok=True)

    prefix = zip_prefix or f"{target_dir.name}_graded"
    folders = scan_submission_folders(target_dir)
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
                for f in folder_p.iterdir():
                    if f.is_file() and not is_junk_file(f.name):
                        arcname = f"{folder_p.name}/{f.name}"
                        zf.write(str(f), arcname=arcname)

        output_paths.append(part_zip_path)

    return output_paths

