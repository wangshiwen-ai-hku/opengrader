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

if __name__ == "__main__":
    main()
