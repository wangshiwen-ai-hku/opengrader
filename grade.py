#!/usr/bin/env python3
"""
OpenGrader Launcher - Cross-Platform Entry Point for Windows, macOS, and Linux.

Usage:
    python grade.py               # Starts web workstation & opens browser
    python grade.py status        # Shows grading stats & histogram
    python grade.py pricing       # Shows AI model pricing estimation table
    python grade.py sync          # Syncs grades to Excel
    python grade.py --help        # Shows all commands
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIREMENTS = ROOT / "requirements.txt"
CORE_IMPORTS = ("pymupdf", "fastapi", "uvicorn", "openpyxl", "httpx", "PIL")

def _missing_core():
    missing = []
    for name in CORE_IMPORTS:
        try:
            __import__(name)
        except ImportError:
            missing.append(name)
    return missing

def _ensure_packages():
    missing = _missing_core()
    if not missing:
        return
    print(f"📦 Missing core packages: {', '.join(missing)}")
    print("Installing packages from requirements.txt ...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(REQUIREMENTS)])
    except subprocess.CalledProcessError:
        print("⚠️ Could not automatically install packages. Please run:")
        print(f"   {sys.executable} -m pip install -r requirements.txt")
        sys.exit(1)

def main():
    _ensure_packages()
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from opengrader.cli import main as cli_main
    cli_main()

if __name__ == "__main__":
    main()
