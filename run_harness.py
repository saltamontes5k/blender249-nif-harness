#!/usr/bin/env python3
"""Headless test harness for the Blender 2.49b NIF Scripts fix repository.

Runs Blender 2.49b in background mode for each test case (see blender/run_case.py)
and verifies the produced .kf/.nif files with PyFFI 2.2.3 (verify/verify_cases.py).

Usage:
    python run_harness.py                    # fast synthetic cases
    python run_harness.py --full [--assets DIR]
                                             # + real creature round trip / manager
                                             #   (DIR holds skeleton.nif + idle.kf)
    python run_harness.py --only synthetic_basic synthetic_manager
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "verify"))
import verify_cases  # noqa: E402

FAST_CASES = [
    "synthetic_basic",
    "synthetic_offset",
    "synthetic_clip",
    "synthetic_names",
    "synthetic_signscale",
    "synthetic_oldheader",
    "synthetic_batch",
    "synthetic_manager",
    "synthetic_geometry_gate",
    "prepare_fixture",
    "import_merged",
    "import_direct",
]
FULL_CASES = ["creature_roundtrip", "creature_manager"]

DEFAULT_BLENDER = os.environ.get("BLENDER249", r"D:\Blender\Bin\Blender\blender.exe")


def detect_base_blend(blender):
    """Blender 2.49 background mode needs a loadable .blend (the distributed
    default .B.blend) so that object selection APIs work."""
    p = Path(blender).resolve()
    cands = [
        p.parent.parent.parent / "User" / "Blender" / "en" / ".B.blend",
        p.parent / ".blender" / "default.blend",
        p.parent / "default.blend",
    ]
    for c in cands:
        if c.is_file():
            return str(c)
    return ""


def detect_pyffi():
    env = os.environ.get("PYFFI_VENDOR")
    if env and os.path.isdir(env):
        return env
    for c in (
        HERE / "vendor" / "pyffi",
        HERE.parent / "pyffi",
    ):
        if c.is_dir():
            return str(c)
    return ""


def run_blender_case(blender, base_blend, repo, case, out_root, outdir,
                     fixture_dir="", assets=""):
    env = dict(os.environ)
    env["NIF_CASE"] = case
    env["NIF_OUTDIR"] = str(outdir)
    env["NIF_REPO"] = str(repo) if repo else ""
    env["NIF_FIXTURE_DIR"] = str(fixture_dir) if fixture_dir else ""
    env["NIF_ASSETS"] = str(assets) if assets else ""
    cmd = [str(blender), "-b", str(base_blend), "-P", str(HERE / "blender" / "run_case.py")]
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, env=env, cwd=str(HERE), capture_output=True,
                              timeout=600)
    except subprocess.TimeoutExpired:
        return False, "TIMEOUT after 600s", ""
    elapsed = time.time() - t0
    stdout = proc.stdout.decode("utf-8", "replace")
    stderr = proc.stderr.decode("utf-8", "replace")
    log = stdout + "\n--- stderr ---\n" + stderr
    try:
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "blender.log").write_text(log, encoding="utf-8")
    except OSError:
        pass
    ok = (proc.returncode == 0 and ("CASE_OK " + case) in stdout)
    detail = "exit=%s %.1fs" % (proc.returncode, elapsed)
    return ok, detail, log


def tail(log, n=12):
    lines = [l for l in log.splitlines() if l.strip()]
    return "\n".join("    " + l for l in lines[-n:])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--blender", default=DEFAULT_BLENDER,
                    help="Blender 2.49b executable (default: %(default)s)")
    ap.add_argument("--base-blend", default="",
                    help="loadable default .blend for background mode "
                         "(default: auto-detect Blender 2.49 User/Blender/en/.B.blend)")
    ap.add_argument("--repo", default=str(HERE.parent / "blender-2.49b-oblivion-creature-nif-export-fix"),
                    help="NIF scripts fix repo (default: sibling checkout)")
    ap.add_argument("--no-repo-override", action="store_true",
                    help="use the scripts deployed inside the Blender install "
                         "instead of --repo")
    ap.add_argument("--out", default=str(HERE / "out"))
    ap.add_argument("--pyffi", default=detect_pyffi(),
                    help="PyFFI 2.2.3 package directory (default: auto-detect)")
    ap.add_argument("--assets", default="",
                    help="folder with skeleton.nif + idle.kf for --full cases "
                         "(e.g. <Oblivion>/Data/Meshes/Creatures/<creature>)")
    ap.add_argument("--full", action="store_true", help="also run the slow real-asset cases")
    ap.add_argument("--only", nargs="+", default=[], help="run only these cases")
    ap.add_argument("--keep", action="store_true", help="keep previous output files")
    args = ap.parse_args(argv)

    blender = args.blender
    if not os.path.isfile(blender):
        print("ERROR: Blender 2.49b executable not found: %s" % blender)
        return 2
    base_blend = args.base_blend or detect_base_blend(blender)
    if not base_blend or not os.path.isfile(base_blend):
        print("ERROR: no loadable base .blend found for background mode. "
              "Pass --base-blend <file.blend> (e.g. Blender 2.49's User/Blender/en/.B.blend).")
        return 2
    repo = "" if args.no_repo_override else args.repo
    if repo and not os.path.isdir(repo):
        print("ERROR: NIF scripts repo not found: %s" % repo)
        return 2
    if not args.pyffi or not os.path.isdir(args.pyffi):
        print("NOTE: no PyFFI vendor dir configured/found; trying installed pyffi")
        args.pyffi = None
    try:
        verify_cases.setup_pyffi(args.pyffi)
    except Exception as e:
        print("ERROR: cannot import PyFFI: %s" % e)
        return 2
    out_root = Path(args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    print("Blender: %s" % blender)
    print("Base blend: %s" % base_blend)
    print("Scripts: %s" % (repo or "(deployed in Blender install)"))
    print("Output: %s" % out_root)

    cases = list(args.only) if args.only else (FAST_CASES + (FULL_CASES if args.full else []))
    # expand 'import_cases' pseudo-case into its two blender runs
    if "import_cases" in cases:
        idx = cases.index("import_cases")
        cases[idx:idx + 1] = ["import_merged", "import_direct"]

    results = []
    fixture_dir = str(out_root / "prepare_fixture")
    for case in cases:
        outdir = out_root / case
        if outdir.exists() and not args.keep:
            shutil.rmtree(outdir, ignore_errors=True)
        outdir.mkdir(parents=True, exist_ok=True)
        if case in FULL_CASES:
            have_assets = bool(args.assets) and all(
                os.path.isfile(os.path.join(args.assets, name))
                for name in ("skeleton.nif", "idle.kf"))
            if not have_assets:
                results.append((case, None, "skipped: pass --assets <folder with "
                                "skeleton.nif and idle.kf> to run this case"))
                continue
        ok, detail, log = run_blender_case(
            blender, base_blend, repo, case, out_root, outdir,
            fixture_dir=fixture_dir, assets=args.assets)
        if not ok:
            results.append((case, False, "blender run failed (%s)\n%s" % (detail, tail(log))))
            continue
        # verify
        try:
            if case == "import_direct":
                # combined verification against import_merged under out_root
                errs = verify_cases.VERIFIERS["import_direct"](str(out_root), repo, args.assets)
            else:
                errs = verify_cases.VERIFIERS[case](str(outdir), repo, args.assets)
        except Exception as e:
            import traceback
            errs = ["verifier exception: %s\n%s" % (e, traceback.format_exc())]
        if errs:
            results.append((case, False, "verification failed (%s)\n%s"
                            % (detail, "\n".join("    " + x for x in errs[:15]))))
        else:
            results.append((case, True, detail))

    failed = 0
    skipped = 0
    print("\n=== Results ===")
    for case, ok, detail in results:
        if ok is None:
            skipped += 1
            print("SKIP  %-26s %s" % (case, detail))
        elif ok:
            print("PASS  %-26s %s" % (case, detail))
        else:
            failed += 1
            print("FAIL  %-26s %s" % (case, detail))
    print("\n%d case(s), %d failed, %d skipped" % (len(results), failed, skipped))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
