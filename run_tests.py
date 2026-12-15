#!/usr/bin/env python
"""
Master runner for the Playwright E2E suite.

    python run_tests.py                 # every page, one after another, in one browser
    python run_tests.py buy             # only the BUY page
    python run_tests.py sell orders     # any subset; always executed in pipeline order
    python run_tests.py --headless      # no visible window, no pause at the end
    python run_tests.py --failfast      # stop at the first failing page
    python run_tests.py --parallel      # run independent page groups at the same time (headless)
    python run_tests.py --html-report   # also write test_cases/reports/test_report_<[dd-mm-yyyy] [hh-mm-ss]>.html
    python run_tests.py --target prod --yes-prod [module ...]   # the production suite (see test_cases/prod/runner.py)
    python run_tests.py                 # in a terminal, with no arguments: a menu asks what to run (see test_cases/menu.py)
    python run_tests.py -i              # the same menu, also when other arguments are given (they are ignored)

Sequential mode: all selected pages run inside ONE `manage.py test` process, which is what lets
them share a single test database and a single browser window: BUY's data is still there for SELL,
and BUY + SELL data is still there for the Orders page. The browser stays open after the last page
until you press Enter.

Parallel mode: the pages are split into GROUPS that do not need each other's data. Each group runs
in its own process with its own in-memory test database, live server and headless browser, so the
whole suite takes about as long as the slowest group instead of the sum of all pages. Pages that
hand data to each other (BUY -> SELL -> Orders, Group-Wise -> Accounting) stay in the same group.

To add a page, create test_cases/test_<page>_playwright.py, append "<page>" to PIPELINE and put it
in one of the GROUPS.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "test_cases" / "reports"

# Pipeline order matters: later pages reuse the data earlier ones created.
PIPELINE = ["buy", "sell", "orders", "order_detail", "billing", "status", "groupwise", "accounting", "positions", "trades",
            "ipo_setup", "client_setup", "group_setup", "backup", "allotment_checker",
            "security", "auth", "share_links", "privacy", "old_allotment", "dashboard", "home", "validation"]

# Parallel groups (each in pipeline order), balanced on the measured run times (~27 min sequential):
#   - buy -> sell -> orders share data and must stay together;
#   - trades also checks the orders the BUY / SELL pages placed, so its group runs buy -> sell first too
#     (~2 min each; every group has its own database, and the report keeps one copy of each test);
#   - order_detail seeds its own data when run without the BUY/SELL pages;
#   - accounting checks the ledger entries groupwise's payment modals create (and has a fallback).
GROUPS = [
    ["buy", "sell", "orders"],                         # ~5 min
    ["order_detail"],                                  # ~5 min
    ["buy", "sell", "trades", "positions"],            # ~8 min
    ["groupwise", "accounting", "billing"],            # ~5.5 min
    ["group_setup", "status"],                         # ~4.5 min
    ["client_setup", "ipo_setup", "backup", "allotment_checker"],   # ~5 min
    ["security", "auth", "share_links", "privacy", "old_allotment", "dashboard", "home", "validation"],   # ~2 min (no browser except privacy; own users and rows)
]


def base_env(args):
    env = os.environ.copy()
    env["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
    env.setdefault("DB_ENGINE", "sqlite")   # never create a test DB on the remote MySQL server
    if args.headless:
        env["PW_HEADLESS"] = "1"
    if args.no_pause:
        env["PW_NO_PAUSE"] = "1"
    return env


def test_cmd(pages, args, report_json=None):
    cmd = [sys.executable, "manage.py", "test", *[f"test_cases.test_{p}_playwright" for p in pages], "-v", "0"]
    if args.failfast:
        cmd.append("--failfast")
    if report_json is not None:
        cmd.append("--testrunner=test_cases.report_runner.ReportRunner")
    return cmd


def write_html(report_json, html):
    subprocess.call([sys.executable, str(ROOT / "test_cases" / "report_html.py"), str(report_json), str(html)])


def run_sequential(selected, args, stamp):
    env = base_env(args)
    env["PW_LAST_PAGE"] = selected[-1]      # only the last page keeps the browser open
    report_json = None
    if args.html_report:
        report_json = REPORTS / f"run_{stamp}.json"
        env["PW_REPORT_JSON"] = str(report_json)
        env["PW_PIPELINE"] = ",".join(selected)

    print(f"Running pipeline: {' -> '.join(selected)}\n", flush=True)
    code = subprocess.call(test_cmd(selected, args, report_json), cwd=ROOT, env=env)

    if report_json is not None:
        if report_json.exists():
            write_html(report_json, REPORTS / f"test_report_{stamp}.html")
        else:
            print("No result data was written - the test process stopped before finishing.", flush=True)
    return code


def _stream(proc, label, lock):
    """Print a group's output line by line, prefixed with its group number."""
    for raw in iter(proc.stdout.readline, b""):
        line = raw.decode("utf-8", "replace").rstrip("\n")
        with lock:
            print(f"[{label}] {line}", flush=True)
    proc.stdout.close()


def merge_reports(parts, selected, started, out_json):
    """One JSON for report_html.py: tests in pipeline order, wall-clock duration of the parallel run."""
    tests, metas = [], []
    for path in parts:
        if path.exists():
            data = json.loads(path.read_text())
            metas.append(data["meta"])
            tests.extend(data["tests"])
    if not metas:
        return False
    order = {p: i for i, p in enumerate(PIPELINE)}

    def page_of(test):
        name = test.get("id") or ""
        for page in PIPELINE:
            if f"test_{page}_playwright" in name:
                return order[page]
        return len(order)

    unique, seen = [], set()
    for test in tests:                            # buy / sell run in two groups: keep one copy of each test
        if test.get("id") in seen:
            continue
        seen.add(test.get("id"))
        unique.append(test)
    tests = unique
    tests.sort(key=page_of)                       # stable: keeps each page's own run order
    meta = dict(metas[0])
    finished = time.time()
    meta.update(started=started, finished=finished, duration=finished - started,
                generated=datetime.datetime.now().isoformat(timespec="seconds"),
                tests_run=len(tests),
                was_successful=all(m.get("was_successful") for m in metas) and len(metas) == len(parts),
                pipeline=selected, parallel_groups=len(parts),
                argv=sys.argv)
    out_json.write_text(json.dumps({"meta": meta, "tests": tests}, indent=1, default=str))
    return True


def run_parallel(selected, args, stamp):
    args.headless = True                     # several browsers at once: never visible windows
    args.no_pause = True
    groups = [[p for p in g if p in selected] for g in GROUPS]
    groups = [g for g in groups if g]
    # drop a group that another group already runs completely (e.g. only "buy sell" selected)
    groups = [g for i, g in enumerate(groups)
              if not any(set(g) <= set(other) and (set(g) < set(other) or j < i)
                         for j, other in enumerate(groups) if j != i)]
    leftover = [p for p in selected if not any(p in g for g in groups)]
    groups += [[p] for p in leftover]
    if args.workers:
        while len(groups) > args.workers:    # fewer workers: merge the two smallest groups
            groups.sort(key=len)
            groups = [groups[0] + groups[1]] + groups[2:]
        groups = [sorted(g, key=PIPELINE.index) for g in groups]

    print(f"Running {len(groups)} groups in parallel:", flush=True)
    for i, g in enumerate(groups, 1):
        print(f"  [{i}] {' -> '.join(g)}", flush=True)
    print(flush=True)

    started = time.time()
    lock = threading.Lock()
    procs, threads, parts = [], [], []
    for i, pages in enumerate(groups, 1):
        env = base_env(args)
        env["PW_LAST_PAGE"] = pages[-1]
        report_json = None
        if args.html_report:
            report_json = REPORTS / f"run_{stamp}_part{i}.json"
            env["PW_REPORT_JSON"] = str(report_json)
            env["PW_PIPELINE"] = ",".join(pages)
            parts.append(report_json)
        proc = subprocess.Popen(test_cmd(pages, args, report_json), cwd=ROOT, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        procs.append(proc)
        t = threading.Thread(target=_stream, args=(proc, i, lock), daemon=True)
        t.start()
        threads.append(t)

    codes = [p.wait() for p in procs]
    for t in threads:
        t.join()
    minutes = (time.time() - started) / 60
    print(f"\nAll groups finished in {minutes:.1f} min. Exit codes: {codes}", flush=True)

    if args.html_report:
        merged = REPORTS / f"run_{stamp}.json"
        if merge_reports(parts, selected, started, merged):
            for part in parts:
                part.unlink(missing_ok=True)
            write_html(merged, REPORTS / f"test_report_{stamp}.html")
        else:
            print("No result data was written - the test processes stopped before finishing.", flush=True)
    return 0 if all(c == 0 for c in codes) else 1


def main():
    # No arguments in a terminal (or -i): ask what to run. The menu turns the answers into ordinary arguments.
    if (len(sys.argv) == 1 and sys.stdin.isatty()) or any(a in ("-i", "--interactive") for a in sys.argv[1:]):
        from test_cases.menu import ask
        chosen = ask(PIPELINE)
        if chosen is None:
            sys.exit(0)
        sys.argv = [sys.argv[0]] + chosen
    if "--target" in sys.argv and sys.argv[sys.argv.index("--target") + 1:][:1] == ["prod"]:
        # the production suite: plain HTTP against the live site, no Django test database (see test_cases/prod/runner.py)
        i = sys.argv.index("--target")
        from test_cases.prod.runner import main as prod_main
        sys.exit(prod_main(sys.argv[1:i] + sys.argv[i + 2:]))
    parser = argparse.ArgumentParser(description="Run the Playwright E2E test pipeline.")
    parser.add_argument("pages", nargs="*", choices=PIPELINE, metavar="page",
                        help=f"pages to run ({', '.join(PIPELINE)}); default: all, in order")
    parser.add_argument("--headless", action="store_true", help="run without a visible browser")
    parser.add_argument("--no-pause", action="store_true", help="don't wait for Enter at the end")
    parser.add_argument("--failfast", action="store_true", help="stop at the first failure")
    parser.add_argument("--parallel", action="store_true",
                        help="run independent page groups at the same time (always headless)")
    parser.add_argument("--workers", type=int, default=0,
                        help="with --parallel: at most this many processes at once (default: one per group)")
    parser.add_argument("--html-report", action="store_true",
                        help="record every test in detail and write an HTML report to test_cases/reports/")
    args = parser.parse_args()

    selected = [p for p in PIPELINE if not args.pages or p in args.pages]
    stamp = datetime.datetime.now().strftime("[%d-%m-%Y] [%H-%M-%S]")      # in the report file names: [day-month-year] [hour-minute-second]
    if args.html_report:
        REPORTS.mkdir(parents=True, exist_ok=True)

    if args.parallel and len(selected) > 1:
        sys.exit(run_parallel(selected, args, stamp))
    sys.exit(run_sequential(selected, args, stamp))


if __name__ == "__main__":
    main()
