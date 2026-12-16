#!/usr/bin/env python3
"""
OpenGrader CLI - Universal Terminal Command-line Interface.
"""
import argparse
import os
import sys
import time
import webbrowser
from pathlib import Path

# Ensure package is on sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR.parent) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR.parent))

def _configure_stdio():
    """Keep Chinese and UTF-8 characters printable on all consoles."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

_configure_stdio()

try:
    from opengrader import config
    from opengrader.store import store
    from opengrader.ai.engine import grade_student, batch_grade_students
    from opengrader.ai.pricing import MODEL_PRICING, generate_comparison_table, estimate_submission_cost
except ImportError:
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

def print_banner():
    course = getattr(config, "COURSE_NAME", "MATH1009")
    assignment = getattr(config, "ASSIGNMENT_NAME", "Assignment 1")
    banner = f"""
========================================================================
   🎓 OPENGRADER • MULTIMODAL AI-ASSISTED GRADING WORKSTATION
   Course: {course} • {assignment}
========================================================================
"""
    print(banner)

def cmd_status(args):
    print_banner()
    stats = store.get_stats()
    total = stats["total_students"]
    graded = stats["graded_count"]
    pending = stats["pending_count"]
    pct = (graded / total * 100) if total > 0 else 0

    bar_len = 30
    filled_len = int(round(bar_len * (graded / total))) if total > 0 else 0
    bar = "█" * filled_len + "░" * (bar_len - filled_len)

    print(f"📊 Grading Progress:")
    print(f"   [{bar}] {graded}/{total} ({pct:.1f}%)")
    print()
    print(f"   • Total Enrolled:     {total}")
    print(f"   • Submissions Found:  {stats['submissions_found']}")
    print(f"   • Unsubmitted:        {stats['unsubmitted']}")
    print(f"   • Graded:             {graded}")
    print(f"   • Pending Grading:    {pending}")
    print()
    print(f"📈 Grade Distribution:")
    dist = stats["grade_distribution"]
    max_d = max(dist.values()) if any(dist.values()) else 1
    for g, count in dist.items():
        g_bar_len = int(round(20 * (count / max_d))) if max_d > 0 else 0
        g_bar = "■" * g_bar_len
        score_val = config.GRADE_MAP.get(g, 0.0)
        print(f"   {g:3s} ({score_val:.1f} pts): {count:3d}  {g_bar}")
    print("=" * 72)

def cmd_pricing(args):
    print_banner()
    stats = store.get_stats()
    total = stats.get("total_students", 0)
    cohort_size = total if total > 0 else 436

    print(f"💰 MULTIMODAL AI PRICING ESTIMATION (Cohort Size: {cohort_size} Submissions)")
    print(f"   Reference Basis: ~2 Question Pages + ~3 Solution Pages + ~4 Student Pages (Total ~9 images/call)")
    print("-" * 88)
    print(f"{'Model Name':<28} | {'Provider':<10} | {'1 Sub (HKD)':<11} | {'Cohort (HKD)':<12} | {'Speed':<6}")
    print("-" * 88)

    table = generate_comparison_table(cohort_size=cohort_size)
    for row in table:
        single_hkd = f"${row['cost_hkd']:.3f}"
        cohort_hkd = f"${row['cohort_cost_hkd']:.1f}"
        print(f"{row['display_name'][:28]:<28} | {row['provider']:<10} | {single_hkd:<11} | {cohort_hkd:<12} | {row['speed']}")

    print("-" * 88)
    print("💡 Notes:")
    print("   • Gemini 2.5 Flash is recommended: blazing fast and ~1 HKD per assignment with enterprise tiles.")
    print("   • GPT-4o-mini is an ultra-low-cost alternative (~0.014 HKD/student).")
    print("   • Claude 3.5 Sonnet offers maximum academic precision for complex handwriting derivation.")
    print("   • GLM-4V and Kimi provide direct Chinese mainland connectivity without international proxy.")
    print("=" * 88)

def cmd_sync(args):
    print("⏳ Synchronizing grades to Excel...")
    count = store.sync_to_excel()
    print(f"✅ Successfully wrote {count} grades to Excel sheet '{config.SHEET_NAME}'!")
    print(f"   Excel file: {config.EXCEL_PATH}")

def cmd_auto_zero(args):
    unsubmitted = [s for s in store.get_all() if not s["has_submission"]]
    print(f"Found {len(unsubmitted)} students without submission.")
    count = 0
    for s in unsubmitted:
        if s["grade"] is None or args.force:
            store.set_grade(s["id"], grade="0", remark="No submission", auto_stamp=False)
            count += 1
            print(f"   - Marked 0 for: {s['name']} (Row {s['row']})")
    print(f"✅ Marked {count} unsubmitted students as 0 / No submission.")

def cmd_set(args):
    query = args.query.strip().lower()
    grade = args.grade.strip().upper()
    if grade not in config.GRADE_MAP:
        print(f"❌ Invalid grade '{grade}'. Allowed: {list(config.GRADE_MAP.keys())}")
        return

    matched = []
    for s in store.get_all():
        if query in s["name"].lower() or query in s["uni_no"].lower() or query == s["id"].lower():
            matched.append(s)

    if not matched:
        print(f"❌ No student found matching '{args.query}'")
        return
    if len(matched) > 1:
        print(f"⚠️ Multiple students matched:")
        for m in matched:
            print(f"   - {m['name']} (ID: {m['uni_no']}, Row {m['row']})")
        print("Please specify unique Uni. No.")
        return

    target = matched[0]
    remark = args.remark or target.get("remark", "")
    store.set_grade(target["id"], grade=grade, remark=remark, auto_stamp=not args.no_stamp)
    print(f"✅ Set {target['name']} -> Grade {grade} ({config.GRADE_MAP[grade]} pts) | Remark: {remark}")

def cmd_ai_grade(args):
    query = args.student.strip().lower()
    matched = [
        s for s in store.get_all() 
        if query in s["name"].lower() or query in s["uni_no"].lower() or query == s["id"].lower()
    ]
    if not matched:
        print(f"❌ Student '{args.student}' not found.")
        return

    s = matched[0]
    model = args.model or getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
    print(f"🤖 Invoking AI model '{model}' for {s['name']} (Uni No: {s['uni_no']})...")

    try:
        res = grade_student(s["id"], model_name=model)
        print(f"\n📊 AI Evaluation Results:")
        print(f"   • Recommended Grade: {res['suggested_grade']}")
        print(f"   • Substantial Errors: {res.get('error_count', 0)}")
        print(f"   • Confidence:        {res.get('confidence', 'N/A')}")
        print(f"   • Summary:           {res.get('summary', '')}")
        cost_hkd = res.get("cost_estimate", {}).get("cost_hkd", 0)
        print(f"   • Estimated Cost:    ${cost_hkd:.3f} HKD")

        errs = res.get("error_list", [])
        if errs:
            print(f"\n   Detected Errors ({len(errs)}):")
            for err in errs:
                print(f"     [{err.get('q', '')}] Page {err.get('page', 1)}: {err.get('title_zh', '')} - {err.get('detail_zh', '')}")

        if args.apply:
            store.set_grade(s["id"], grade=res["suggested_grade"], remark=res.get("remark", ""), auto_stamp=True)
            print(f"\n✅ Automatically applied grade '{res['suggested_grade']}' and stamped PDF!")
    except Exception as e:
        print(f"❌ AI Grading Failed: {e}")

def cmd_batch_ai(args):
    model = args.model or getattr(config, "DEFAULT_AI_MODEL", "gemini-2.5-flash")
    print(f"🚀 Launching Batch Multimodal AI Grading with model '{model}'...")
    print(f"   Limit: {args.limit or 'All'}, Force: {args.force}\n")

    for step in batch_grade_students(limit=args.limit, force=args.force, model_name=model):
        if step["status"] == "success":
            print(f"[{step['current']}/{step['total']}] ✅ {step['name']:<25} -> {step['suggested_grade']:<3} (Errors: {step['error_count']}, Cost: ${step['cost_hkd']:.3f} HKD)")
        else:
            print(f"[{step['current']}/{step['total']}] ❌ {step['name']:<25} -> Error: {step.get('error')}")

    print("\n🎉 Batch AI evaluation completed!")

def cmd_start(args):
    import uvicorn
    from .server import app

    host = args.host or getattr(config, "HOST", "127.0.0.1")
    port = args.port or getattr(config, "PORT", 8765)

    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.8)
    try:
        sock.connect((host, port))
        sock.close()
        print_banner()
        print(f"✨ OpenGrader 服务已经在后台稳定运行中！")
        print(f"   访问地址: http://{host}:{port}")
        if not args.no_browser and getattr(config, "AUTO_OPEN_BROWSER", True):
            print("   正在为您打开浏览器...")
            webbrowser.open(f"http://{host}:{port}")
        return
    except Exception:
        try:
            sock.close()
        except Exception:
            pass

    print_banner()
    print(f"🌐 Starting OpenGrader Web Workstation...")
    print(f"   URL: http://{host}:{port}")
    print(f"   Press Ctrl+C to terminate.")

    if not args.no_browser and getattr(config, "AUTO_OPEN_BROWSER", True):
        def _open():
            time.sleep(1.2)
            try:
                webbrowser.open(f"http://{host}:{port}")
            except Exception:
                pass
        import threading
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(app, host=host, port=port, log_level="info")

def format_size(bytes_val: int) -> str:
    if bytes_val >= 1024 * 1024 * 1024:
        return f"{bytes_val / (1024**3):.2f} GB"
    if bytes_val >= 1024 * 1024:
        return f"{bytes_val / (1024**2):.2f} MB"
    if bytes_val >= 1024:
        return f"{bytes_val / 1024:.1f} KB"
    return f"{bytes_val} B"

def cmd_clean_graded(args):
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

    target_dir = Path(args.target).resolve() if args.target else getattr(config, "WORK_DIR", Path.cwd())
    if not target_dir.is_dir():
        print(f"❌ Target directory not found: {target_dir}")
        return

    output_dest = Path(args.output).resolve() if args.output else (getattr(config, "WORK_DIR", Path.cwd()) / "outputs")
    output_dest.mkdir(parents=True, exist_ok=True)

    print("=" * 72)
    print("   📦 OPENGRADER • SUBMISSION CLEANER & ZIP PACKAGER")
    print("=" * 72)
    print(f"📁 Target Folder:     {target_dir}")
    print(f"📦 Output Destination: {output_dest}")
    print(f"🗜️ Compress PDF:      {'Yes (JPEG q=' + str(args.quality) + ', max=' + str(args.max_dim) + 'px)' if not args.no_compress else 'No'}")
    print(f"🗑️ Delete Originals:  {'No' if args.keep_originals else 'Yes (Keep only compressed graded files)'}")
    print(f"⚙️ Parallel Workers:  {args.workers}")
    if getattr(args, "under_100m", False):
        print(f"🎯 100MB LMS Limit:   ENABLED (Generating single ZIP under 100MB)")
    if getattr(args, "split", None):
        print(f"✂️ Split Multi-Part:  ENABLED ({args.split} parts)")
    if args.dry_run:
        print("🔍 Dry-Run Mode:      ENABLED (No files will be modified or created)")
    print("-" * 72)

    def on_progress(current, total, filename):
        if total > 0 and (current % 10 == 0 or current == total or current == 1):
            pct = current / total * 100
            print(f"   [{current:3d}/{total:3d}] ({pct:5.1f}%) 🗜️ Compressing: {filename[:40]}...")

    t0 = time.time()
    stats = clean_and_compress_graded_folder(
        target_dir=target_dir,
        compress_pdf=not args.no_compress,
        max_dim=args.max_dim,
        quality=args.quality,
        delete_originals=not args.keep_originals,
        workers=args.workers,
        dry_run=args.dry_run,
        progress_callback=on_progress if not args.dry_run else None,
    )
    t_clean = time.time() - t0

    zip_paths = []
    if not args.no_zip and not args.dry_run:
        print("\n📦 Generating final LMS-ready ZIP archive...")
        t_zip_0 = time.time()
        
        if getattr(args, "under_100m", False):
            z_path = create_under100m_submission_zip(
                target_dir=target_dir,
                output_dest=output_dest,
                zip_name=args.zip_name,
                workers=args.workers,
            )
            zip_paths.append(z_path)
        elif getattr(args, "split", None) and args.split > 1:
            split_paths = create_split_submission_zips(
                target_dir=target_dir,
                output_dest=output_dest,
                num_parts=args.split,
                zip_prefix=args.zip_name,
            )
            zip_paths.extend(split_paths)
        else:
            z_path = create_submission_zip(
                target_dir=target_dir,
                output_dest=output_dest,
                zip_name=args.zip_name,
            )
            zip_paths.append(z_path)
        t_zip = time.time() - t_zip_0
    else:
        t_zip = 0

    print("\n" + "=" * 72)
    print("📊 CLEANUP & PACKAGING SUMMARY:")
    print("=" * 72)
    print(f"   • Total Student Folders:    {stats['total_student_folders']}")
    print(f"   • Folders Cleaned:          {stats['graded_folders_count']}")
    print(f"   • Preserved (No Graded):    {stats['preserved_folders_count']}")
    print(f"   • Graded PDFs Processed:    {stats['all_graded_files_count']}")
    print(f"   • PDFs Shrunk in Size:      {stats['shrank_file_count']}")
    print(f"   • Original Files Removed:   {stats['removed_files_count']} ({format_size(stats['removed_files_bytes'])})")

    orig_g = stats['graded_orig_bytes']
    comp_g = stats['graded_compressed_bytes']
    g_saved = orig_g - comp_g
    g_pct = (g_saved / orig_g * 100) if orig_g > 0 else 0
    print(f"   • Graded PDF Size Change:   {format_size(orig_g)} -> {format_size(comp_g)} (-{g_pct:.1f}%)")
    print(f"   • Total Disk Space Saved:   {format_size(stats['total_saved_bytes'])}")
    print(f"   • Cleanup Time:             {t_clean:.1f}s")

    if zip_paths:
        print(f"\n✅ ZIP Archive(s) Created Successfully ({t_zip:.1f}s):")
        for zp in zip_paths:
            if zp.exists():
                print(f"   📁 {zp.name:<45} | Size: {format_size(zp.stat().st_size)}")
    print("=" * 72)

def cmd_autopilot(args):
    print_banner()
    start_no = getattr(args, "start", None)
    end_no = getattr(args, "end", None)
    model = getattr(args, "model", "gemini-3.7-flash")
    print(f"🚀 启动 AutoPilot 全自动接管...")
    print(f"   目标范围: 第 {start_no or '首位未评'} 份 → 第 {end_no or '末位全量'} 份")
    print(f"   高级模型: {model}")
    print(f"   处理规则: 自动跳过已批改作业，正常作业深度仲裁盖章，存疑作业自动跳过留待人工 Review！")
    print("------------------------------------------------------------------------")
    try:
        from opengrader.autopilot import autopilot
    except ImportError:
        from autopilot import autopilot

    started = autopilot.start(start_student_no=start_no, end_student_no=end_no, model_name=model)
    if not started:
        print("⚠️ AutoPilot 已经在运行中。")
        return

    try:
        while autopilot.is_running:
            time.sleep(1)
            p = autopilot.get_progress()
            print(f"\r[{p['status_detail']}] 自动采纳: {p['auto_accepted_count']} | 存疑: {p['doubt_count']} | 跳过: {p['skipped_count']}", end="", flush=True)
        print("\n\n✅ AutoPilot 运行结束。")
    except KeyboardInterrupt:
        print("\n🛑 收到中断信号，正在停止 AutoPilot...")
        autopilot.stop()
        time.sleep(1)
        print("已停止。")

def cmd_organize(args):
    print_banner()
    from opengrader.adapter import detect_structure, convert_flat_to_folders, convert_folders_to_flat
    target_dir = Path(args.target).resolve() if args.target else getattr(config, "WORK_DIR", Path.cwd())
    print(f"📁 Target Directory: {target_dir}")
    info = detect_structure(target_dir)
    print(f"   Current Structure: {info['type'].upper()} ({info['folder_count']} folders, {info['flat_file_count']} flat files)")
    if info['question_pdf']:
        print(f"   Question PDF:      {info['question_pdf']}")
    if info['solution_pdf']:
        print(f"   Solution PDF:      {info['solution_pdf']}")
    print()

    if args.to_folders:
        print("🚀 Converting flat submissions into nested folders (Assignment 1 & 2 format)...")
        res = convert_flat_to_folders(target_dir, dry_run=args.dry_run)
        print(f"✅ Converted: {res['converted_count']} files into student folders.")
    elif args.to_flat:
        print("🚀 Converting nested folders back into flat files...")
        res = convert_folders_to_flat(target_dir, dry_run=args.dry_run)
        print(f"✅ Flattened: {res['flattened_count']} files across {res['folders_count']} folders.")
    else:
        print("ℹ️  Use --to-folders to batch organize into student folders, or --to-flat to flatten back.")

def main():
    parser = argparse.ArgumentParser(
        prog="grade",
        description="OpenGrader • Universal AI-Assisted Assignment Grading Workstation"
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # start
    p_start = subparsers.add_parser("start", help="Start the interactive web grading workstation")
    p_start.add_argument("--host", default=None, help="Host address (default: 127.0.0.1)")
    p_start.add_argument("-p", "--port", type=int, default=None, help="Port (default: 8765)")
    p_start.add_argument("--no-browser", action="store_true", help="Do not automatically open browser")

    # status
    subparsers.add_parser("status", help="Show grading progress and grade distribution histogram")

    # pricing
    subparsers.add_parser("pricing", help="Show multimodal AI token and pricing estimation table")

    # sync
    subparsers.add_parser("sync", help="Synchronize grades back to Excel file")

    # auto-zero
    p_zero = subparsers.add_parser("auto-zero", help="Automatically set grade 0 for unsubmitted students")
    p_zero.add_argument("--force", action="store_true", help="Force overwrite already graded students")

    # set
    p_set = subparsers.add_parser("set", help="Manually set grade for a student")
    p_set.add_argument("query", help="Student Name or Uni. No.")
    p_set.add_argument("grade", help="Grade tier (A+, A, A-, B+, etc.)")
    p_set.add_argument("-r", "--remark", default="", help="Optional feedback remark")
    p_set.add_argument("--no-stamp", action="store_true", help="Do not stamp PDF")

    # ai-grade
    p_ai = subparsers.add_parser("ai-grade", help="Grade a single student using Multimodal AI")
    p_ai.add_argument("student", help="Student Name or Uni. No.")
    p_ai.add_argument("-m", "--model", default=None, help="AI model name (e.g. gemini-2.5-flash, gpt-4o-mini, claude-3-5-sonnet-20241022)")
    p_ai.add_argument("--apply", action="store_true", help="Automatically accept AI grade and stamp PDF")

    # batch-ai
    p_batch = subparsers.add_parser("batch-ai", help="Batch grade students using Multimodal AI in background")
    p_batch.add_argument("-l", "--limit", type=int, default=None, help="Limit number of students to grade")
    p_batch.add_argument("-f", "--force", action="store_true", help="Re-grade students who already have AI evaluations")
    p_batch.add_argument("-m", "--model", default=None, help="AI model name")

    # clean-graded / pack
    for sub_name in ("clean-graded", "pack"):
        p_clean = subparsers.add_parser(
            sub_name,
            help="Clean student folders to keep only compressed graded PDFs and package to ZIP"
        )
        p_clean.add_argument(
            "target",
            nargs="?",
            default=None,
            help="Path to assignment directory (defaults to current work dir)"
        )
        p_clean.add_argument(
            "-o", "--output",
            default=None,
            help="Destination directory or ZIP filepath for the output archive"
        )
        p_clean.add_argument(
            "--zip-name",
            default=None,
            help="Custom filename for the output ZIP archive"
        )
        p_clean.add_argument(
            "--no-compress",
            action="store_true",
            help="Skip PDF image and stream re-compression"
        )
        p_clean.add_argument(
            "--quality",
            type=int,
            default=80,
            help="JPEG quality for embedded PDF images (default: 80)"
        )
        p_clean.add_argument(
            "--max-dim",
            type=int,
            default=2048,
            help="Maximum image dimension in px (default: 2048)"
        )
        p_clean.add_argument(
            "-j", "--workers",
            type=int,
            default=min(8, os.cpu_count() or 4),
            help="Number of parallel compression workers (default: min(8, CPU count))"
        )
        p_clean.add_argument(
            "--keep-originals",
            action="store_true",
            help="Keep original un-graded submissions in student folders instead of removing them"
        )
        p_clean.add_argument(
            "--no-zip",
            action="store_true",
            help="Perform cleanup only, without packaging into a ZIP"
        )
        p_clean.add_argument(
            "--under-100m",
            action="store_true",
            help="Generate a single ZIP guaranteed to be strictly under 100MB for LMS upload limits"
        )
        p_clean.add_argument(
            "--split",
            type=int,
            default=None,
            help="Split submissions across N separate ZIP archives (e.g. --split 2 for ~45MB each)"
        )
        p_clean.add_argument(
            "--dry-run",
            action="store_true",
            help="Simulate cleanup and print stats without modifying any files"
        )

    # organize / adapter
    for sub_name in ("organize", "adapter"):
        p_org = subparsers.add_parser(
            sub_name,
            help="Adapt/convert between flat LMS files and nested student folders"
        )
        p_org.add_argument(
            "target",
            nargs="?",
            default=None,
            help="Path to assignment directory (defaults to current work dir)"
        )
        p_org.add_argument(
            "--to-folders",
            action="store_true",
            help="Batch organize flat submissions into student folders (Assignment 1 & 2 format)"
        )
        p_org.add_argument(
            "--to-flat",
            action="store_true",
            help="Batch flatten student folders into flat submission files"
        )
        p_org.add_argument(
            "--dry-run",
            action="store_true",
            help="Simulate conversion without moving files"
        )

    # autopilot
    p_auto = subparsers.add_parser("autopilot", help="AutoPilot autonomous grading takeover starting from Nth student")
    p_auto.add_argument("--start", type=int, default=None, help="Start student number (1-based, default: first ungraded)")
    p_auto.add_argument("--end", type=int, default=None, help="End student number (1-based, default: end of cohort)")
    p_auto.add_argument("--model", type=str, default="gemini-3.7-flash", help="AI model to use (default: gemini-3.7-flash)")

    args = parser.parse_args()

    # Default action: start workstation if no subcommand given
    if args.command is None:
        cmd_start(argparse.Namespace(host=None, port=None, no_browser=False))
    elif args.command == "start":
        cmd_start(args)
    elif args.command == "status":
        cmd_status(args)
    elif args.command == "pricing":
        cmd_pricing(args)
    elif args.command == "sync":
        cmd_sync(args)
    elif args.command == "auto-zero":
        cmd_auto_zero(args)
    elif args.command == "set":
        cmd_set(args)
    elif args.command == "ai-grade":
        cmd_ai_grade(args)
    elif args.command == "batch-ai":
        cmd_batch_ai(args)
    elif args.command in ("clean-graded", "pack"):
        cmd_clean_graded(args)
    elif args.command in ("organize", "adapter"):
        cmd_organize(args)
    elif args.command == "autopilot":
        cmd_autopilot(args)

if __name__ == "__main__":
    main()

