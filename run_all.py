"""One command for the whole Week 1 pipeline: generate -> Supabase -> HubSpot -> validate.

    python run_all.py                  # everything
    python run_all.py --skip-hubspot   # generate, load Supabase, validate
    python run_all.py --only-generate  # just regenerate the CSVs and answer key
"""
import argparse
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent / "src"


def run(script: str, *args: str) -> None:
    print(f"\n=== {script} {' '.join(args)}".rstrip() + " ===", flush=True)
    result = subprocess.run([sys.executable, str(SRC / script), *args])
    if result.returncode != 0:
        sys.exit(f"{script} failed (exit {result.returncode})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-supabase", action="store_true")
    ap.add_argument("--skip-hubspot", action="store_true")
    ap.add_argument("--only-generate", action="store_true")
    args = ap.parse_args()

    run("generate_data.py")
    if args.only_generate:
        return
    if not args.skip_supabase:
        run("load_supabase.py")
    if not args.skip_hubspot:
        run("load_hubspot.py")
    validate_args = ["--source", "csv"] if args.skip_supabase else []
    run("validate.py", *validate_args, *(["--no-hubspot"] if args.skip_hubspot else []))


if __name__ == "__main__":
    main()
