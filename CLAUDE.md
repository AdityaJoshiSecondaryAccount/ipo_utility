# IPO Utility

Django app for IPO brokers: orders (BUY / SELL: Kostak, Subject To, Premium, Call, Put), the applications
(PANs) behind them, allotment, billing, group-wise dashboard, accounting, backups.
Runs two ways from the same code: a web app (ipoutility.in, MySQL) and a desktop EXE (PyInstaller,
encrypted SQLite). See `IMPORTANT_DOCS/EXE_VS_WEB_SYNCHRONIZATION_GUIDE.md`.

The current plan and pending work are in `plan.md` (root). Read it before starting a task.

## Database: be careful
- Web mode WITHOUT `DB_ENGINE=sqlite` connects to the **remote MySQL server** (`userproject/settings.py`).
  Never run `manage.py` commands (migrate, shell, runserver) locally without `DB_ENGINE=sqlite`.
- Local / EXE / tests use SQLCipher (encrypted SQLite) through `userproject.db_backend`.
- SQLite does not enforce `max_length` or character sets; production MySQL does. Code that writes
  user input must validate against the model fields (see `_model_field_errors` in `home/views.py`).
- `home/migrations/*` is gitignored: a fresh checkout or git worktree has no migrations. Copy them from 
  the main working tree (e.g. `0003_auto_20261102_1753.py`).

## Layout
- `home/views.py`: almost every page (~20k lines). BUY order entry `def BUY`, SELL `def sell`,
  PAN CSV upload `OrderDetail_upload`, old allotment check `IPO_Allotment` / `update_database`.
- `home/allotment_checker_views.py` + `home/allotment_api_client.py`: the /allotment-checker page and the
  external registrar API (api.ipoutility.in).
- `home/models.py`: `CustomUser` (broker limits, allotment access), `CurrentIpoName`, `GroupDetail`,
  `ClientDetail` (holds the PAN), `Order`, `OrderDetail` (one application; `OrderDetailPANNo` -> ClientDetail).
- `templates/`: one template per page; much of the page logic is inline JS (e.g. `allotment_checker.html`
  uses SheetJS `static/JS/xlsx.full.min.js` 0.18.5 for Excel).
- `test_cases/`: Playwright E2E tests, one file per page (`test_<page>_playwright.py`).
- `IMPORTANT_DOCS/`: developer rules, release steps, `TEST_CASES_GUIDE.md` (every test listed).

## Commands
- Menu: `.venv/bin/python run_tests.py` (no arguments, in a terminal; or `-i`) asks local or production, which
  pages / modules, headless, HTML report, and shows the command before it starts (`test_cases/menu.py`).
- Tests (always SQLite, never MySQL): `.venv/bin/python run_tests.py <page ...> --headless --no-pause`
  - pages: buy sell orders order_detail billing status groupwise accounting positions trades
    ipo_setup client_setup group_setup backup allotment_checker
    security auth share_links privacy old_allotment dashboard home validation   (the first six need no browser, except `privacy`'s two UI tests; `home`, the browser part of `validation` and the last class of `dashboard` need one)
  - `--parallel` runs page groups at once; `--html-report` writes `test_cases/reports/`.
  - sell needs buy, orders needs buy + sell (the runner keeps pipeline order).
- Production site (real requests, dedicated account, no mocks): `.venv/bin/python run_tests.py --target prod --yes-prod [module ...]`
  (modules: public auth security setup orders billing accounting pages sharelinks allotment ui entry idor twofactor orderspage trades orderdetail accountingpage groupwise sharelinks2 groupsetup iposetup clientsetup billingpage statuspage positions privacy backup authmore securitymore allotmentmore oldallotment allotmentall allotmentpage dashboard home profile twofactorui; `--sweep` removes leftover `ZZ_TEST_` data; opt-in env switches in `PROD_TESTING.md`).
  Credentials live in the git-ignored `.env.prod.test`. Rules and safety: `IMPORTANT_DOCS/PROD_TESTING.md`. Never run it without the user's go-ahead.
- One test: `DJANGO_ALLOW_ASYNC_UNSAFE=true DB_ENGINE=sqlite PW_HEADLESS=1 PW_NO_PAUSE=1 .venv/bin/python manage.py test test_cases.test_<page>_playwright.<Class>.<test_name>`

## Rules
- Commit only when asked in that moment; never push. Branch: `development` (the only branch).
- Preserve line endings: many files (e.g. most templates) are CRLF. Edit them without converting
  (Python: `open(..., newline='')`).
- SME IPOs are discontinued; Accounting Restore was removed.
- Errors on pages that submit with `fetch()` must come back as `JsonResponse({'status': 'error', 'message': ...}, status=400)`,
  not `messages` + `redirect` (the redirect is followed by fetch and the message is lost).
- External services (registrar API) are faked in tests with `unittest.mock` (the live server runs in-process).

## Tests
- Every test has a one-line docstring and a sentence-like name; known app bugs use
  `@unittest.expectedFailure` with a docstring starting `KNOWN APP BUG:`.
- Expected values come from the DB or `test_cases/oracle.py`, never copied from the screen.
- When adding or changing tests, update `IMPORTANT_DOCS/TEST_CASES_GUIDE.md` (tables and counts); a new page
  also goes into `PIPELINE` and `GROUPS` in `run_tests.py`.
- A test for a bug fix should fail on the old code: check it in a git worktree at `HEAD`.

## Known open problems
- Allotment double count: both allotment checks write a PAN's TOTAL allotted quantity to every application
  of that PAN (`update_database`, `_save_to_orders`), so a PAN with a normal + shareholder application is
  billed twice. Not fixed yet (on hold).
- `resolving_bug.md` (root) lists the bugs fixed on 2026-11-19 with manual steps, the ones left open on purpose
  (GET deletes, two-factor limits, user-name case, Group Wise pre-open ledger) and the server switches
  `IPO_HTTPS_ONLY` / `DJANGO_DEBUG` that still have to be set on the website.
