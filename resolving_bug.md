# Resolving bugs

Work log of the bug-fix loop started on 2026-11-19. One entry per bug: what it is, how to trigger it by hand,
what was changed, and which test now guards it. Every entry was committed together with its fix.

**Final state (2026-11-19, late evening):** 29 entries. Local suite after all fixes: **809 tests, 805 pass, 4 known
bugs left on purpose** (2 Group Wise pre-open, 2 two-factor), 0 failures. Production suite: 1092 tests; 52 of the 70 known-bug marks were removed on 2026-11-23 after the fixes went to testapp (17 remain)
(marks that still wait for a deploy or a server switch), every failure of the full run followed up (see PRODUCTION RUN).
Nothing was pushed or deployed. What still needs you: deploy; set the two server switches (entry 25); decide L1 to
L3 and N1; delete the leftover production test data (PRODUCTION RUN, note 2).

Test runs this log is based on:
- Local suite, headless, 2026-11-19 18:27: 772 tests, 13 failures, 3 errors, 24 expected failures, 1 unexpected success.
- Production suite (ipoutility.in), headless, run id `111918270623D`: 1091 tests, 992 passed, 65 known bugs
  confirmed, 16 skipped, 8 failures, 10 errors, 0 unexpected passes. See "PRODUCTION RUN" below.

All fixes are in the local code only. Nothing was deployed, so the production site still shows every bug
listed here until this code is released. The production tests for these bugs therefore keep their
`expectedFailure` mark; the local tests were turned into normal passing tests.

---

## NOT FIXED ON PURPOSE: two business-logic bugs

These two change how money / quantities are calculated. They need a business decision first, so the code was
left exactly as it is.

### A. Allotment double count
- **What:** both allotment checks (`update_database` in the old check, `_save_to_orders` in the allotment checker)
  write a PAN's TOTAL allotted quantity to EVERY application of that PAN. A PAN with a normal application and a
  shareholder application therefore gets the full quantity on both rows and is billed twice.
- **How to see it:** in one IPO place two BUY orders for the same group, put the same PAN on one application of
  each (one normal, one with the "Shareholder Application" remark), run the allotment check with a registrar
  result of e.g. 1 lot for that PAN. Both applications show the 1 lot; Billing counts 2 lots.
- **Why not fixed:** a rule is needed for how to split the quantity between the two applications.

### B. Group Wise dashboard: ledger of pre-open IPOs
- **What:** on the Group Wise dashboard the row cells include the ledger entries of IPOs that are priced at
  pre-open, but the footer / annotation does not treat them the same way, so row figures and totals disagree.
  The local tests `test_footer_totals_do_not_change_with_the_zero_due_switch` and
  `test_footer_total_and_due_leave_out_the_orders_of_pre_open_ipos` (test_groupwise_playwright.py) stay marked
  as known bugs.
- **How to see it:** give an IPO a pre-open price, place an order in it for a group, add a ledger entry for that
  group and IPO, open Group Wise: compare the group's row with the footer Total / Due Amount, then toggle
  "Show Zero Due" and watch the footer change.
- **Why not fixed:** which side is right (rows or footer) is a business decision.

---

## LISTED ONLY: fixes that would change how the app behaves

Not applied (as agreed). Each needs a decision because existing links, scripts or habits would stop working.

| # | Bug | Why it changes behaviour |
|---|-----|--------------------------|
| L1 | `/DeleteGroup/<id>`, `/DeleteClient/<id>`, `/delete/<ipo>`, `/DeleteOrder/...` delete on a plain GET, so a link or `<img src>` on any web page can delete a logged-in broker's data. | The fix is POST-only deletes with a CSRF token. Every delete button / link in the templates is a GET link today and would have to become a form or a `fetch()` POST. | **FIXED 2026-11-24: see entry 33 (POST only). Waiting for the deploy.**
| L2 | Two-factor login: the 5-wrong-codes limit is kept in the browser session, so starting a new login resets it; and the same authenticator code is accepted twice within its 30 seconds. (Local tests `test_the_attempt_limit_cannot_be_reset_by_starting_a_new_login`, `test_an_authenticator_code_can_only_be_used_once` stay marked as known bugs.) | A real fix must remember, per ACCOUNT, the failed attempts and the last used code. That needs new database columns on the user table (migrations are not in git and production is MySQL, so the server needs a schema change), and it introduces an account lock-out: after 5 wrong codes the broker cannot log in for some minutes, even with the right code. Both need your go-ahead. To see it: enable 2FA on a test account, log in with the password, type 5 wrong codes, go back to /login, log in again: you get 5 fresh tries. | **DECISION (2026-11-24): keep as known bugs; not fixed.** Reconfirmed after a second round of options. If it is ever done: (a) with no model change, count failures per account in Django's FileBasedCache (keys `2fa:fail:<id>`, `2fa:lock:<id>`, `2fa:level:<id>`, `2fa:used:<id>:<window>` for the reuse bug), lock after 10 failures in a row for 3 min, then 10, then 30; check the lock before the code; count backup codes too; or (b) three new user columns (`two_factor_failures`, `two_factor_locked_until`, `two_factor_last_step`) with a migration; plus an optional nginx `limit_req` on `/verify-2fa/` and `/verify-backup-code/`. The production run on testapp confirms the code replay is still accepted. **UPDATE 2026-11-25 (2): the attempt limit is now FIXED: 5 wrong codes (authenticator or backup, counted together per account as small rows in the existing `django_session` table, no schema or settings change) lock the account's code check and its login for a flat 60 seconds; a right code clears the count. Local tests and production tests turned into normal tests (plus lock tests); the production tests wait out the minute before switching 2FA off. Needs deploy: `home/two_factor_views.py`, `home/views.py` (loginUser), (no settings change). UPDATE 2026-11-25: reusing a code within its 30-second window is allowed by decision, so it is no longer a bug; its tests (`test_an_authenticator_code_can_only_be_used_once`, local and production) were removed. Only the attempt limit (a new login resets the count) stays a known bug.**
| L3 | On production the user name is not case-sensitive at login: `TESTING` logs in as `testing` (MySQL compares text without case; the local SQLite database does not). Production test `auth` "TESTING logs in as testing". | Making the login case-sensitive would lock out every broker who is used to typing their name with capitals, and making local behave like production means changing how user names are compared everywhere (sign-up duplicates, admin). Decide which rule you want. To see it: on ipoutility.in log in with your user name in capitals. | **FIXED 2026-11-24: see entry 32 (exact name at login, no other spelling at signup). Waiting for the deploy.**
| L4 | Old allotment check and Allotment Checker write a PAN's TOTAL quantity on every application of that PAN: see "NOT FIXED ON PURPOSE" A at the top. | Business rule needed. |

### Found while fixing, not fixed (need a decision)

| # | What | Why not fixed |
|---|------|---------------|
| N1 | A **Customer** login gets "Server Error (500)" on the Application BUY / SELL Order page: `templates/OrderDetailsUnified.html` (lines 3198-3199) links to a URL named `place_order_customer`, which does not exist in `home/urls.py`. To see it: create a user in the "Customer" group with `Broker_id` and `Group_id` set, log in, open `/<ipo>/OrderDetail/BUY/All/All/All`. | The page the link should go to (order entry for customers) does not exist. Either that page has to be built or the two buttons hidden for customers; that is a product decision. |

---

## PRODUCTION RUN (run id `111918270623D`, about 2 h 50 min)

Reports: `test_cases/reports/prod_report_111918270623D.html` (and `.json`).

**The 65 confirmed known bugs** are the production copies of the bugs in this file. They stay marked as known
bugs in `test_cases/prod/` because the fixes are not deployed. After a deploy, run the production suite again:
every fixed one shows as an "unexpected pass", and its `@unittest.expectedFailure` line can then be removed.
Which entry fixes which production module: 3 (public, securitymore), 5 (security, idor, pages, setup, billing,
public), 6 (oldallotment, security), 7 and 8 (allotmentmore, allotment), 9 (authmore), 10 to 12 (sharelinks,
sharelinks2, idor), 13 to 15 (backup), 16 and 17 (idor, accounting), 18 (security, securitymore, public),
19 (billingpage), 20 (orders, setup, accounting), 21 (setup), 22 (pages), 23 and 24 (billing, accounting),
25 (public, ui, security, sharelinks; needs the server switch). Still open on purpose: L1 (GET deletes),
L2 (two-factor, twofactor module), L3 (user name case, auth), A and B (top of this file), and
`/accounting/` redirecting to `/accounts/login/` (already fixed in the code by `LOGIN_URL`, waiting for a deploy).

**The 18 failures / errors, all followed up** (each was re-run on production by itself with the runner's new
`-k` option, runs `1119220558380` and later):

| Module | Test | Cause | State now |
|---|---|---|---|
| allotmentmore | `test_my_orders_download_is_one_row_per_application_with_the_results` | Same as entry 2: the test did not open the "My Orders" tile. | test fixed, passes on production |
| allotmentmore | `test_a_batch_of_only_invalid_pans_never_calls_the_api`, `test_an_invalid_pan_is_not_sent_to_the_registrar_and_is_reported` | The tests read `data`; the answer's key is `rows`. They also showed a real bug: invalid PANs cost quota (entry 27). | tests fixed, pass; the quota part is the new known-bug test `test_an_invalid_pan_costs_no_quota` until deployed |
| allotmentmore | `test_order_pans_lists_each_pan_...`, `test_order_pans_pending_scope_...`, `test_a_pan_that_was_not_found_leaves_the_order_untouched` | The fixture put one PAN on two plain applications, which the site refuses; and one check used a download URL that does not answer CSV. | fixture and checks fixed, pass |
| allotmentmore | `test_the_check_button_needs_a_registrar_and_an_ipo` | The message is a SweetAlert popup; the test looked elsewhere. | test fixed, passes |
| billingpage | `test_kostak_amounts_follow_the_formula` | The fixture sent the allotted quantity before the PAN field; the site dropped the quantity. Real bug, entry 28. | fixture sends the PAN first, passes |
| backup | `test_the_backup_of_a_mainboard_ipo_holds_every_order_and_application` | Same fixture problem (entry 28), then a wrong expected count (4 PANs, the fixture has 3). | test fixed, passes |
| backup | `test_the_accounting_backup_names_a_deleted_ipo_or_group` | Picked a ledger row left by the earlier run. | test fixed (this run's row only), passes |
| backup | `test_the_search_box_narrows_the_list` | Follow-on of the 5-minute All-IPOs timeout before it. | passes on its own |
| backup | `test_the_all_ipos_backup_is_a_zip_with_one_workbook_per_ipo` | `/AllIpoBackup` answers **500 on production**: the app bug of entry 13. | marked as a known bug until deployed |
| groupsetup | `test_renaming_keeps_the_groups_orders_clients_and_ledger` | Counted ledger rows of the earlier run. | test fixed (this run's rows only), passes |
| groupwise | `test_single_ipo_column_toggle` | Real bug, entry 29: hiding one IPO column hides all IPOs with the same first 12 characters (all test IPOs). | marked as a known bug until deployed |
| groupwise | `test_multiple_ipo_modal_shows_the_jv_entry_the_ipo_rows_and_live_totals` | Timing in the full run. | passes on its own, unchanged |
| iposetup | `test_page_size_all_shows_every_ipo` | The "All" page took over 250 s once (read timeout). | passes on its own (122 s); see note 1 |
| iposetup | `test_the_excel_download_has_full_ipo_names`, `test_the_excel_download_lists_every_ipo_on_the_page` | In a 1280px window the IPO action buttons cover the Download button, so a mouse click never reached it (worth a look in the page layout). | test clicks the button directly, passes |

So the production suite now stands at 1092 tests with 70 known-bug marks (67 + invalid-PAN quota, column toggle,
All-IPOs backup), and every other test has passed on production at least once after its fix. A complete
production run was not repeated (about three hours); the fixed tests were run one by one.

Note 1: IPO Setup with page size "All" and many IPOs is slow on production (minutes). Not a wrong result, but
worth a look: the page builds one delete popup per IPO.
Note 2: leftover test data of run `1119151001761` is still on the `testing` account because the site refuses to
delete IPOs / groups that still have ledger collections: `ZZ_TEST_1119151001761_BKPSME`, `_POSSME`, `_STATSME`
(IPOs) and `_BKPONE`, `_BKPTWO`, `_POSONE`, `_STATALPHA`, `_STATBETA` (groups). Please delete them by hand
(delete their Accounting entries first); until then the Group Wise tests see extra columns.


---

**Decisions of 2026-11-24:** (L2) the two-factor attempt limit and code reuse stay known bugs. (Server switches) `IPO_HTTPS_ONLY` and `DJANGO_DEBUG` stay OFF on testapp for now, so about 8 production known-bug tests (secure cookies, HSTS, caching, debug pages, https share links) keep failing as expected.

**Decision of 2026-11-24 (Group Wise footer and JV):** the footer Total still adds the orders of pre-open IPOs (the rows leave them out), and the footer Due follows it; this stays a **known bug** (local test `test_footer_total_and_due_leave_out_the_orders_of_pre_open_ipos` and its production twin keep their marks). Also discussed and not changed: a JV entry is saved with no IPO (`_create_single_transaction`: `ipo=None` when JV is ticked), so it shows in the JV column and in the group's Collection and Due, never inside one IPO's cell. Letting a JV entry carry an IPO would be a new feature that changes how the JV column, the group Collection and the footer are built.

## STATUS LIST

| # | Bug / error | Status | Commit subject |
|---|-------------|--------|----------------|
| 1 | Test harness: in-process tests fail with "AsyncToSync" after a browser page ran | fixed (test code) | Tests: close the shared browser before in-process API tests |
| 2 | Test: allotment checker "My Orders" download test did not open the My Orders tile | fixed (test code) | Tests: open the My Orders tile in the allotment download test |
| 3 | Trades page crashes (500) for a visitor who is not logged in | fixed | Trades: send logged-out visitors to the login page instead of a 500 |
| 4 | A logged-in user with no role crashes every page (500) | fixed | Roles: answer 403 instead of crashing for a user who is in no role group |
| 5 | Edit / delete / API URLs crash (500) for an id that is unknown, another broker's, or not a number | fixed | Answer 404 instead of 500 for unknown, foreign or malformed record ids |
| 6 | Old allotment check: four requests crash with 500 (logged-out POSTs, missing PAN scope, no allotment access) | fixed | Old allotment check: answer 401/400/403/redirect instead of four 500 crashes |
| 7 | Allotment Checker crashes (500) when the IPO id is blank or not a number | fixed | Allotment checker: treat a blank or non-numeric IPO id as 'Select a valid IPO' |
| 8 | Allotment Checker looks up and charges quota for a null value (it becomes the PAN 'NONE') | fixed | Allotment checker: drop null and non-text lookup values instead of charging for them |
| 9 | Change password accepts a blank or one-character password | fixed | Change password: refuse a blank or shorter-than-6 new password |
| 10 | Share link creation: 500 on bad / missing expiry and on group 'All'; a link can point at another broker's IPO | fixed | Share links: validate expiry, group and IPO ownership when a link is created |
| 11 | Share link guest (or Customer login) can write PANs onto, and clear, applications of OTHER groups | fixed | Share links: limit guest and customer saves and clears to their own group |
| 12 | Share link page contains the names of the broker's other groups and their clients' PANs | fixed | Share links: keep other groups' names and PANs out of the guest page |
| 13 | Backup: an IPO name with '/' cannot be backed up (500); the all-IPOs zip packs a copy of itself and uses a folder shared by all brokers | fixed | Backup: build the workbooks and the zip in memory instead of in shared files |
| 14 | Back Up list: an IPO name is rendered as HTML (stored XSS), and page size 100 / All still shows only 50 rows | fixed | Back Up list: escape the IPO name and fix the page-size radix |
| 15 | Accounting Backup lists deleted ledger entries exactly like live ones | fixed | Accounting backup: mark soft-deleted ledger entries with a Status column |
| 16 | Ledger: a broker can book an entry on another broker's IPO / group id (their names then show in the ledger) | fixed | Ledger: refuse other brokers' IPO and group ids; hide deleted entries from the entries API |
| 17 | Ledger entries API returns entries the broker deleted | fixed | Ledger: refuse other brokers' IPO and group ids; hide deleted entries from the entries API |
| 18 | Twelve data-changing endpoints are exempt from CSRF protection; the Tally update needs no login | fixed | CSRF: remove all twelve csrf_exempt exemptions and require a login for the Tally update |
| 19 | Groupwise export sends an Excel file but declares it as text/csv | fixed | Groupwise export: declare the Excel content type for the .xlsx download |
| 20 | Stored XSS: names, remarks and addresses are inserted unescaped into the hand-built tables of almost every page | fixed | Escape user text in every hand-built HTML table, tooltip and script block (stored XSS) |
| 21 | Setup forms: over-long text, a blank Retail lot size or an unknown group answers 500 instead of a message | fixed | Setup forms: validate text length, the Retail lot size and the client's group |
| 22 | A page size that is not a positive number crashes eight list pages (500) | fixed | List pages: fall back to the default page size instead of crashing on a bad value |
| 23 | Firm allotment with a quantity that is not a number crashes (500) | fixed | Firm allotment: refuse a non-numeric or negative quantity; add-transaction GET opens the real page |
| 24 | Opening /add-transaction/ in the browser answers 500 | fixed | Firm allotment: refuse a non-numeric or negative quantity; add-transaction GET opens the real page |
| 25 | Production runs without Secure cookies, HSTS, https share links or no-store, and with DEBUG on | fixed behind a server switch (off by default) | Settings: opt-in HTTPS hardening (IPO_HTTPS_ONLY) and a DJANGO_DEBUG switch |
| 26 | BUY / SELL pre-selects the group of the newest order of ANY broker | fixed | BUY / SELL: take the default group from the broker's own latest order |
| 27 | Allotment Checker charges a quota unit for a mistyped PAN that is never looked up | fixed | Allotment checker: charge quota only for the PANs that are sent to the registrar |
| 28 | Application save drops the allotted quantity (and demat / application number) when they arrive before the PAN field | fixed | Application save: keep a row's fields whatever order they arrive in |
| 29 | Group Wise: hiding one IPO column also hides every IPO whose name starts with the same 12 characters | fixed | Group Wise: remember hidden columns by the full IPO name |
| 30 | Group Wise: the footer changed with the search box and the Show Zero Due switch | Fixed | Footer JV, Collection and Due add up every group of the broker |
| 31 | Group Setup: the e-mail field's pattern is rejected by the browser (console error) | Fixed | Escape the hyphen in the pattern of the Email input |
| 32 | User name case: login must match the registered name exactly; signup refuses any other spelling | Fixed | Exact-name check at login; second case-insensitive check at the last signup step |
| 33 | Delete group, client, IPO, order (and the two delete-all URLs) ran on a plain GET | Fixed | The six delete views accept POST only; the buttons send a POST with the CSRF token |
| 34 | Allotment Checker: the 'Search PAN or name' box did not filter the results | Fixed locally; needs deploy | templates/allotment_checker.html |
| 35 | Order Detail 'Update All' (update_pann) failed with 500 InterfaceError on testapp | Fixed locally; needs deploy | home/views.py |

---

## ENTRIES

### 1. Test harness: in-process tests fail after a browser page ran (13 failures, 2 errors, 1 false "unexpected success")

**What it is.** Not an app bug. Playwright's sync API keeps an asyncio event loop running in the main thread
while the shared browser is open. The `security`, `auth`, `share_links`, `privacy` and `old_allotment` pages call
the views in that same thread through Django's test client. Views that use `async_to_sync` (old allotment check,
bulk share links, the PAN save used by share links) then raise "You cannot use AsyncToSync in the same thread as
an async event loop" and answer 500. It only happens when a browser page ran earlier in the same process, so the
pages passed when run alone and failed in the full pipeline:
`test_each_registrar_name_calls_its_own_scraper` (10 registrars), `test_the_scraper_gets_the_user_ipo_...`,
`test_bulk_generate_*` (2), `test_generating_again_keeps_one_link_per_group`,
`test_a_guest_can_fill_in_a_pan_on_their_own_groups_application`, and the false "unexpected success" of
`test_a_guest_cannot_fill_in_pans_on_another_groups_applications` (the save crashed, so nothing was written).

**How to trigger it by hand.**
1. `git stash` / check out the commit before this fix.
2. Run `.venv/bin/python run_tests.py privacy old_allotment --headless --no-pause`.
3. `old_allotment` reports 10 failures and 1 error ("Server Error (500)").
4. Run `.venv/bin/python run_tests.py old_allotment --headless --no-pause` alone: everything passes.

**Fix.** `test_cases/base.py`: `ApiTestCase.setUpClass` closes the shared browser (which stops Playwright's
event loop) before the in-process tests start. A later browser page launches it again through `get_page()`.

**Guard.** The five pages together: `.venv/bin/python run_tests.py security auth share_links privacy old_allotment --headless --no-pause`
(175 tests, OK).

### 2. Test: the "My Orders" download test never opened the My Orders tile (1 error)

**What it is.** Not an app bug. Commit `6d2796c` made "Paste PANs" the tile that is open when the Allotment
Checker loads; before that it was "My Orders". The test
`test_my_orders_download_is_one_row_per_application_with_the_results` still selected an IPO in the My Orders
panel without opening it, and timed out on the hidden `<select>`.

**How to trigger it by hand.**
1. Open `/allotment-checker`. The "Paste PANs" tile is the active one.
2. The "IPO in IPO Utility" dropdown is not on screen until you click the "My Orders" tile.

**Fix.** `test_cases/test_allotment_checker_playwright.py`: the test clicks the "My Orders" tile and waits for the
dropdown before using it.

**Guard.** The same test (passes again).

### 3. Trades page crashes (500) for a visitor who is not logged in

**What it is.** `trades_page` (`/trades`) had no login / role decorator. Its first line reads
`request.user.groups.all()[0]`; for a visitor without a session that list is empty, so the page raised an
IndexError and answered "Server Error (500)" (on production, with DEBUG on, the full debug page).
Production tests that show it: `public` "trades without a session", `securitymore` "/trades without a session".

**How to trigger it by hand.**
1. Open a private / incognito window (no login).
2. Go to `http://127.0.0.1:8000/trades` (or `https://ipoutility.in/trades`).
3. Before the fix: "Server Error (500)". After the fix: you land on the login page with
   "Your session is expired. Please log in again."

**Fix.** `home/views.py`: `trades_page` now has `@allowed_users(allowed_roles=['Broker', 'Customer'])`, the same
check the other pages use. Both roles stay allowed because the view already serves both.

**Guard.** `test_security_playwright.py`: `test_logged_out_visitors_are_sent_to_login_from_the_trades_page`
(now a normal test, GET and POST) and the new `test_the_trades_page_still_opens_for_a_logged_in_broker`.

### 4. A logged-in user with no role crashes every page (500)

**What it is.** The `allowed_users` decorator (`home/decorators.py`) that guards almost every page read the role
with `request.user.groups.all()[0].name`. A user who is in neither the "Broker" nor the "Customer" group (an
account created in the admin without a role, or one whose role was removed) has an empty list there, so every
page raised IndexError and answered "Server Error (500)".

**How to trigger it by hand.**
1. In the Django admin (or shell with `DB_ENGINE=sqlite`) create a user and do not put it in any group
   (or remove the groups of a spare test user).
2. Log in as that user.
3. Open `/IPOSETUP` (or `/GroupSetup`, `/ClientSetup`, `/trades`, `/GroupWiseDashboard`, `/BackUp`).
4. Before the fix: "Server Error (500)". After the fix: "You are not authorized to view this page" (403).

**Fix.** `home/decorators.py`: the decorator uses `groups.first()` and treats "no role" as a role that is in no
allowed list, so the normal 403 answer is used. A 403 (not a redirect to /login) because the user is logged in;
a redirect would loop.

**Guard.** `test_security_playwright.py`: `test_a_user_without_any_role_is_refused_not_shown_an_error_page`
(was the known-bug test; now checks six pages for 403).

### 5. Edit / delete / API URLs crash (500) for an id that is unknown, another broker's, or not a number

**What it is.** Views load rows with `Model.objects.get(id=<id from URL>, user=request.user)`. For an id that
does not exist, or belongs to another broker, that raises `DoesNotExist`; for text such as `abc` it raises
`ValueError`. Neither was handled, so the visitor got "Server Error (500)" (the Django debug page with settings
names on production, where DEBUG is on). Only IPO ids were covered (by `UnknownIpoAs404Middleware`).
Affected: `/EditClient/<id>`, `/EditGroup/<id>`, `/ClientSetup/<id>`, `/<ipo>/EditOrder/<id>/...`,
`/DeleteClient/<id>`, `/DeleteGroup/<id>`, `/api/get-group-dues/<id>/`, `/<ipo>/download-csv/...`,
`/edit/abc`, FirmAllotment / AddClient with an unknown group name.
Production tests that show it: `security` (edit pages 500, malformed id), `idor`, `pages` (get-group-dues),
`setup` (DeleteGroup / DeleteClient / AddClient unknown), `billing` (FirmAllotment unknown group), `public` (/edit/abc).

**How to trigger it by hand.**
1. Log in as a broker.
2. Open `/EditClient/99999999` (an id that does not exist). Also try `/EditGroup/99999999`,
   `/DeleteGroup/99999999`, `/edit/abc`, `/api/get-group-dues/99999999/`.
3. Before the fix: "Server Error (500)". After: "Not Found" (404); the API answers
   `{"status": "error", "message": "Group not found."}` with 404.
4. Second broker: log in as another broker and open the first broker's `/EditClient/<their client id>`: 404, no data.

**Fix.**
- `home/middleware.py` (`UnknownIpoAs404Middleware`): any unhandled model `DoesNotExist`, and the ORM's
  "Field 'id' expected a number" ValueError, become a 404. Other ValueErrors still surface as 500.
- `home/views.py` `get_group_dues`: its own `except Exception` hid the error from the middleware, so it now
  answers 404 JSON for an unknown group.
- `home/views.py` `export` / `Group_wise_export` (CSV downloads): the share-link fallback read
  `request.session['link_owner_<ipo>']` and raised KeyError for a broker without such a link; now 404.

**Guard.** `test_security_playwright.py`: `test_a_client_group_or_order_of_another_broker_is_a_404_not_a_server_error`
(was the known-bug test), plus new `test_an_id_that_does_not_exist_is_a_404_not_a_server_error` and
`test_an_id_that_is_not_a_number_is_a_404_not_a_server_error`.

### 6. Old allotment check: four requests crash with 500 (logged-out POSTs, missing PAN scope, no allotment access)

**What it is.** Four crashes in the old allotment check on the Order Detail page (all in `home/views.py`):
1. `get_pancards` (`/get_pancards/<ipo>/BUY/...`): a POST without a session filtered on `user=AnonymousUser` -> 500.
2. `get_pancards`: a POST without `Pannocheck`, or with a value other than `All Record` / `Pending`, never built
   the query (`entry` unassigned) -> UnboundLocalError, 500.
3. `get_options` (`/get-options/`): for a broker without allotment access the view returned `None`, which Django
   reports as a 500. Without a known `ipo_register` it crashed on `None.get(...)` (production test `security`:
   "GET /get-options/ without parameters").
4. `IPO_Allotment` (`/<ipo>/BUY/IPO_Allotment/...`): a visitor's POST crashed on `CustomUser.objects.get(username=AnonymousUser)`.

**How to trigger it by hand.**
1. Logged out: open the login page, press F12 and paste this in the Console:
   `fetch('/get_pancards/1/BUY/All/All/All', {method:'POST', headers:{'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body:new URLSearchParams({Pannocheck:'All Record'})}).then(r=>console.log(r.status))`
   Before: 500. After: 401 `{"error": "User not authenticated"}`.
2. Logged in as a broker, same `fetch` in the console of any page but with `body:new URLSearchParams({})`.
   Before: 500. After: 400 `{"error": "Pannocheck must be 'All Record' or 'Pending'."}`.
3. Logged in as a broker whose "Allotment access" is off (admin -> user -> untick Allotment_access), open
   `/get-options/?ipo_register=Linkin`. Before: 500. After: 403 "Allotment check is not enabled for this account."
   With access on, open `/get-options/` (no parameter). Before: 500. After: `[]`.
4. Logged out, run the `fetch` of step 1 against `/1/BUY/IPO_Allotment/All/All/All`. Before: 500. After: redirect to `/login`.

**Fix.** `get_pancards` checks the login first (401 JSON, as it already did for GET) and rejects an unknown scope
with 400; `get_options` answers 403 JSON without access and an empty list without a known registrar;
`IPO_Allotment` redirects logged-out visitors to `/login` before doing anything.

**Guard.** `test_old_allotment_playwright.py`: the four known-bug tests are normal tests now
(`test_the_pan_list_answers_400_for_a_missing_or_unknown_pan_scope`,
`test_a_logged_out_post_to_the_pan_list_is_refused_cleanly`,
`test_the_registrar_dropdown_options_answer_clearly_without_allotment_access`,
`test_a_logged_out_post_to_the_allotment_check_is_refused_cleanly`) plus the new
`test_the_registrar_dropdown_options_are_empty_without_a_known_registrar`.

### 7. Allotment Checker crashes (500) when the IPO id is blank or not a number

**What it is.** `/allotment-checker/order-pans` (the "My Orders" tile) passed `local_ipo_id` from the form
straight into `.filter(id=...)`. Blank (the "Select IPO" placeholder) or text such as `abc` made the ORM raise
ValueError -> HTTP 500. The same id inside `update_orders` of `/allotment-checker/check` had the same problem,
and an `update_orders` that was not an object crashed on `.get`.

**How to trigger it by hand.**
1. Log in as a broker with allotment access and open `/allotment-checker`.
2. Press F12 and paste in the Console:
   `fetch('/allotment-checker/order-pans', {method:'POST', headers:{'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body:new URLSearchParams({local_ipo_id:'abc'})}).then(r=>r.text()).then(console.log)`
3. Before the fix: a "Server Error (500)" page. After: `{"success": false, "message": "Select a valid IPO."}` (400).
4. Repeat with `local_ipo_id:''`.

**Fix.** `home/allotment_checker_views.py`: new helper `_own_ipo_id(user, raw_id)` turns the raw value into the
id of the user's own IPO or `None`; both views use it. `update_orders` is only read when it is an object.

**Guard.** `test_allotment_checker_playwright.py`: `test_order_pans_answers_400_for_an_ipo_id_that_is_not_a_number`
(was the known-bug test, now four bad values) and the new
`test_a_check_with_a_malformed_update_orders_still_answers_and_saves_nothing`.

### 8. Allotment Checker looks up and charges quota for a null value (it becomes the PAN 'NONE')

**What it is.** `/allotment-checker/check` receives `values` as a JSON list. `_normalize_values` ran `str()` on
every item, so `null` became the text `None` -> PAN `NONE`, `true` became `TRUE`, a nested list became its text.
Those were counted against the broker's daily allotment quota and (for non-PAN searches) sent to the registrar.
Found by the production test `allotment` "null values are dropped like blanks".

**How to trigger it by hand.**
1. Log in as a broker with allotment access, open `/allotment-checker`, note "remaining" quota.
2. Choose a registrar and IPO on the page, then paste in the F12 Console (replace registrar / ipo_id / ipo_name
   with the values of the selected IPO; see the Network tab of a normal check):
   `fetch('/allotment-checker/check', {method:'POST', headers:{'Content-Type':'application/json','X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body: JSON.stringify({registrar:'bigshare', ipo_id:'X', ipo_name:'X', search_type:'pan', values:[null]})}).then(r=>r.text()).then(console.log)`
3. Before the fix: the request is accepted, one quota unit is used and a row for "NONE" comes back.
   After: `{"success": false, "message": "No lookup values to check."}` (400), quota unchanged.

**Fix.** `home/allotment_checker_views.py` `_normalize_values`: only text and plain numbers are lookup values;
null, booleans, lists and objects are dropped like blanks.

**Guard.** `test_allotment_checker_playwright.py`: new `test_null_and_non_text_values_are_dropped_like_blanks`
and `test_a_null_next_to_a_real_pan_costs_only_the_real_pan`.

### 9. Change password accepts a blank or one-character password

**What it is.** Both change-password views (`Changepassword` at `/ChangeUserpassword`, used by the navbar and
profile forms, and the older `ChangePassword` at `/ChangePassword`) only checked that "New" and "Confirm" are
equal. Two blank fields are equal, so the account was saved with an EMPTY password; a one-character password was
accepted too. The `required` attribute on the inputs is browser-only. (Two local known-bug tests, and
`authmore` on production, where the tests are switched off unless `PROD_ALLOW_PASSWORD_CHANGE=1`.)

**How to trigger it by hand.** Use a throw-away local account.
1. Log in, press F12 and paste in the Console:
   `fetch('/ChangeUserpassword', {method:'POST', headers:{'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body:new URLSearchParams({NewPassword:'', ConfirmPassword:''})}).then(r=>console.log(r.status))`
2. Log out. Before the fix: you can no longer log in with the old password (the password is now empty).
   After the fix: the old password still works.
3. Through the form: click the user name -> change password, type `1` in both fields, Submit.
   Before: accepted. After: red message "Password must be at least 6 characters." and nothing changes.

**Fix.** `home/views.py`: new `_new_password_error()` (minimum 6 characters, the same minimum the sign-up page
uses) is checked by both views before anything is saved. No maximum was added, so existing longer passwords and
habits are unaffected.

**Guard.** `test_auth_playwright.py`: `test_an_empty_new_password_is_refused` and
`test_a_very_short_new_password_is_refused` (were known-bug tests; now both URLs) and the new
`test_a_six_character_password_is_accepted`.

### 10. Share link creation: 500 on bad / missing expiry and on group 'All'; a link can point at another broker's IPO

**What it is.** `generate_shared_link` (`POST /generate-shared-link/`) trusted its three form fields:
- `expiry_at` missing -> TypeError, not `YYYY-MM-DDTHH:MM` -> ValueError: HTTP 500.
- `group_name=All` passed the group check with no group, and the insert failed (a link needs a group): HTTP 500.
- `ipo_id` was stored unchecked, so a broker could create a link pointing at another broker's IPO.
`bulk_generate_links` (`POST /bulk-generate-links/<ipo>/`) also used the IPO id from the URL unchecked.
Production tests that show it: `sharelinks` (bad expiry, missing expiry, group All, foreign IPO), `idor`
("/generate-shared-link/ accepts another broker's IPO and group").

**How to trigger it by hand.** Log in as a broker, open any page, press F12, paste in the Console
(replace `1` with one of your IPO ids and `MY GROUP` with one of your group names):
1. Bad expiry: `$.post('/generate-shared-link/', {ipo_id:1, group_name:'MY GROUP', expiry_at:'tomorrow', csrfmiddlewaretoken: document.cookie.match(/csrftoken=([^;]+)/)[1]}).always(r=>console.log(r.status, r.responseText || r))`
   Before: 500. After: 400 "Choose a valid expiry date and time."
2. Same without `expiry_at`. Before: 500. After: the same 400.
3. `group_name:'All'` with a good expiry (`'2031-01-01T10:00'`). Before: 500. After: 400 "Choose one group. Use
   Bulk Generate to create links for all groups."
4. `ipo_id` of an IPO that belongs to another broker (log in as that broker first to read an id).
   Before: `status: success` and a link. After: 404 "IPO not found".

**Fix.** `home/views.py`: `generate_shared_link` validates the expiry, checks the IPO belongs to the broker and
refuses "All" with a message; `bulk_generate_links` checks the IPO first (404).
Note: the answer for `group_name=All` is a refusal, not a link "for all groups": the table needs one group per
link, and Bulk Generate already makes one link per group.

**Guard.** `test_share_links_playwright.py`: new
`test_a_link_with_a_missing_or_unreadable_expiry_is_refused_with_a_message`,
`test_a_link_cannot_be_created_for_another_brokers_ipo`,
`test_a_single_link_for_all_groups_is_refused_with_a_message`, `test_bulk_generate_refuses_another_brokers_ipo`.

### 11. Share link guest (or Customer login) can write PANs onto, and clear, applications of OTHER groups

**What it is.** A share link is for ONE group of one IPO, but the session only remembered the link's owner (the
broker). `Update_pann` (PAN save) takes the row ids from the form field names (`PAN_<row id>_...`) and
`ClearSelectedRecords` from `row_ids[]`; both only checked "row belongs to that broker". So a client holding
group ONE's link could put a PAN / allotment on any application of group TWO, or wipe its PAN, allotted quantity,
demat and application number. A Customer login had the same gap. Also, a link that had expired or been deleted
kept working for saves as long as the browser session lived.
Production tests: `sharelinks2` "guest cannot fill in pans on another group's applications" and
"guest cannot clear applications outside their link".

**How to trigger it by hand.**
1. As a broker: one IPO, two groups (ONE, TWO), a BUY order for each, so each has an application row without PAN.
2. On Application BUY Order note the row id of a group TWO application (inspect the PAN input: its name is
   `PAN_<row id>_<rate>_...`).
3. Generate a share link for group ONE, open it in a private window (you are now a guest).
4. In that window press F12 and paste (replace `<ipo>` and `<row id>`):
   `fetch('/<ipo>/BUY/update_pann/ONE/Kostak/RETAIL', {method:'POST', headers:{'X-Requested-With':'XMLHttpRequest','X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body:new URLSearchParams({'PAN_<row id>_450.0_____':'ABCDE1234F'})}).then(r=>r.text()).then(console.log)`
5. Back as the broker, look at group TWO's application. Before the fix: it has PAN ABCDE1234F. After: unchanged.
6. Clear: same window,
   `fetch('/clear-selected-records/', {method:'POST', headers:{'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body:new URLSearchParams({IPOid:'<ipo>', 'row_ids[]':'<row id>'})}).then(r=>r.text()).then(console.log)`
   Before: "Successfully cleared 1 records." After: 404 "No records found matching your selection."

**Fix.** `home/views.py`:
- new `_guest_link_group_id()` re-reads the link from the session (must exist, be for this IPO, not expired) and
  returns its group; `resolve_shared_link` now also stores `access_link_<ipo>`;
- `Update_pann` drops every posted row that is not an application of that group in that IPO (the caller's own
  rows in the same submit are still saved); a Customer login is limited to its `Group_id` the same way;
- `ClearSelectedRecords` filters the rows by that group and IPO.
Brokers are not restricted (checked with the 51 Order Detail page tests).

**Guard.** `test_share_links_playwright.py`: `test_a_guest_cannot_fill_in_pans_on_another_groups_applications`
and `test_a_guest_cannot_clear_applications_outside_their_link` (were known-bug tests), plus new
`test_a_mixed_save_keeps_the_guests_own_row_and_drops_the_foreign_one`,
`test_a_guest_cannot_save_after_the_link_has_expired_or_was_deleted`,
`test_a_customer_login_cannot_fill_in_pans_on_another_groups_applications`,
`test_a_guest_can_clear_an_application_of_their_own_group`.

### 12. Share link page contains the names of the broker's other groups and their clients' PANs

**What it is.** The Application page opened through a share link (one group) printed two blocks of script data
built from ALL groups of the IPO: `serverExistingPans` (every PAN already used in the IPO, for the duplicate
warning) and the group list of the share popup (`group_names_list` / `Panding_Pan_GroupList`: group names and
e-mail addresses). A client could read them with "View page source".
Production test: `sharelinks2` "the link page does not contain other groups' names or PANs".

**How to trigger it by hand.**
1. As a broker: one IPO, groups ONE and TWO, each with a BUY order and a PAN filled in.
2. Generate a share link for group ONE and open it in a private window.
3. Press Ctrl+U (view source) and search for the PAN of group TWO's client, then for the name of group TWO.
4. Before the fix: both are found (in `let serverExistingPans = {...}` and in `groupData = JSON.parse(...)`).
   After: neither is found; group ONE's own PAN is still there.

**Fix.** `home/views.py` `OrderDetailFunction`: for a share-link guest (the link's group) and a Customer login
(their group) both data blocks are filtered to that one group. Brokers still get everything.
Side effect, on purpose: in the guest's browser a PAN that duplicates another group's PAN is no longer flagged
by the instant warning (that warning was the leak); the broker's own page still shows it.

**Guard.** `test_share_links_playwright.py`: `test_the_link_page_does_not_contain_other_groups_names_or_pans`
(was the known-bug test) and the new `test_the_broker_still_gets_every_groups_pans_for_the_duplicate_check`.
Also recorded above: N1 (Customer login 500 on this page, found while testing this) and L2 (2FA limits, listed only).

### 13. Backup: an IPO name with '/' cannot be backed up (500); the all-IPOs zip packs a copy of itself and uses a folder shared by all brokers

**What it is.** Two known bugs with one cause: the backups were written to disk first.
- `Backup` (`/<ipo>/Backup/`) wrote `<user>-<IPO name>-<time>.xlsx` into the server's working folder. An IPO
  named `A/B LTD` turned that into a path into a folder that does not exist -> HTTP 500.
- `AllIpoBackup` (`/AllIpoBackup`) wrote every workbook under the fixed folder `path/to/common/folder`, created
  the zip inside that same folder and filled it by walking the whole folder. The walk picked up the half-written
  zip, so every backup contained a broken copy of itself. Worse, the folder is shared: two brokers pressing
  "All IPOs Backup" at the same moment could get each other's workbooks in their zip (found while fixing).
Production tests: `backup` "IPO name with a slash", "the zip holds only the workbooks".

**How to trigger it by hand.**
1. IPO Setup: add an IPO named `TEST A/B`.
2. Back Up page: click the download button of that IPO. Before the fix: "Server Error (500)". After: a workbook
   named `TEST A-B <date> .xlsx` downloads.
3. Click "All IPOs Backup", open the zip. Before: next to the `.xlsx` files there is a `backup_files-....zip`
   entry inside the zip (it cannot be opened). After: only `.xlsx` files.
4. Before the fix a folder `path/to/common` was left behind in the project folder after each backup; now none.

**Fix.** `home/views.py`: both views build the workbook(s) in memory (`BytesIO`); `AllIpoBackup` adds each
workbook straight to an in-memory zip. Nothing is written to disk, so there is no shared folder and nothing to
clean up. New `_backup_safe_name()` replaces `/` and `\` in the IPO name by `-` for file names; names without a
slash are unchanged. (The empty leftover folder `path/to/common` in the project root was removed.)

**Guard.** `test_backup_playwright.py`: `test_an_ipo_name_with_a_slash_can_be_backed_up` and
`test_the_all_ipos_zip_holds_only_the_workbooks` (were known-bug tests), plus new
`test_the_all_ipos_backup_uses_no_shared_folder_on_the_server`.

### 14. Back Up list: an IPO name is rendered as HTML (stored XSS), and page size 100 / All still shows only 50 rows

**What it is.** Two bugs on the Back Up page (`/BackUp`):
1. The list is built in `BackUp` (`home/views.py`) as a raw HTML string printed with `|safe`. The IPO name went
   in unescaped, so markup in a name was rendered; `<img src=x onerror=alert(1)>` as a name runs script.
2. `templates/Backup.html` set the table length with `parseInt(pageLength, 50)`. The second argument is the
   number base; 50 is invalid, so the result was always NaN and DataTables used its default of 50 rows. The page
   hides the DataTables pager, so with "100" or "All" chosen the IPOs after the 50th could not be reached.

**How to trigger it by hand.**
1. IPO Setup: add an IPO named `TEST <i>SLANTED</i> IPO`. Open Back Up. Before the fix: the word SLANTED is in
   italics (the tags were executed). After: the name is shown exactly as typed, tags visible as text.
2. Have more than 50 IPOs (e.g. add 55 small ones). On Back Up choose page size "100". Before: the footer says
   "Showing 1 to 55 of 55 Rows" but only 50 rows are in the table and there is no next-page button. After: all
   55 rows are listed. Same with "All".

**Fix.** `home/views.py` `BackUp`: `escape(row.IPOName)`. `templates/Backup.html`: `parseInt(pageLength, 10) || 50`.

**Guard.** `test_backup_playwright.py`: `test_an_ipo_name_is_shown_as_text_not_html` and
`test_a_bigger_page_size_shows_every_ipo_on_screen` (were known-bug tests).

### 15. Accounting Backup lists deleted ledger entries exactly like live ones

**What it is.** Deleting an entry on the Accounting page is a soft delete (`is_deleted=True`, it can be
restored). `AccountingBackup` (`/AccountingBackup/`) exported every row of the ledger with no sign of that, so a
deleted payment looked like a live one and anyone adding up the "Accounting" sheet got a wrong balance.
Production test: `backup` "a deleted ledger entry is not backed up as a live one".

**How to trigger it by hand.**
1. Accounting page: add a payment (e.g. credit 999, remark `DELETE ME`) and delete it again.
2. Back Up page: click "Accounting Backup" and open the workbook, sheet "Accounting".
3. Before the fix: the `DELETE ME` row is there, identical in form to every other row.
   After: the sheet has a 7th column "Status"; the row says `Deleted`, live rows say `Active`.

**Fix.** `home/views.py` `AccountingBackup`: new last column "Status" (`Active` / `Deleted`). The rows are kept
because a backup should not lose restorable data, and the first six columns keep their positions.
Note: the layout of the sheet changes by this one added column.

**Guard.** `test_backup_playwright.py`: `test_a_deleted_ledger_entry_is_not_backed_up_as_a_live_one` (was the
known-bug test) and the header / "Active" checks in `test_the_accounting_backup_holds_the_ledger_and_its_audit_log`.

### 16. Ledger: a broker can book an entry on another broker's IPO / group id (their names then show in the ledger)

**What it is.** The four older ledger forms (`/save_transaction/`, `/save_transaction_group/`,
`/ipo_transaction/`, `/ipo_transaction1 /`) stored `ipo_id` / `group_id` / `jv_group_id` exactly as sent. A broker
who sent another broker's id got an entry in their own ledger pointing at that broker's IPO / group; the ledger
lists then showed the other broker's IPO and group NAMES. (The newer forms already check this.)
Production test: `idor` "save_transaction trusts group_id / ipo_id".

**How to trigger it by hand.** Needs two broker accounts, A and B.
1. As B, note the id of one of B's groups (Group Setup -> Edit, the number in the URL `/EditGroup/<id>`).
2. As A, open Accounting, press F12 and paste (replace `<B group id>`):
   `fetch('/save_transaction/', {method:'POST', headers:{'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body:new URLSearchParams({ipo_id:'', group_id:'<B group id>', amount_type:'credit', amount:'1', remark:'probe', jv_group_id:'<B group id>', jv_remark:'probe'})}).then(r=>console.log(r.status))`
3. Reload Accounting. Before the fix: a new JV entry shows B's group name. After: red message "Invalid group."
   and no entry.

**Fix.** `home/views.py`: new `_ledger_target_error()` (built on the existing `_get_owned_ipo` /
`_get_owned_group`) is called by the four views before anything is created; a foreign or unknown id gives
"Invalid IPO." / "Invalid group." and a redirect back. Blank ids stay allowed (a JV entry has no IPO).

**Guard.** `test_security_playwright.py`: `test_a_ledger_entry_cannot_point_at_another_brokers_group` (was the
known-bug test; now all four URLs) and the control `test_the_older_ledger_form_still_books_the_brokers_own_group`.
Group Wise + Accounting page tests (85) still pass, so the payment popups are unaffected.

### 17. Ledger entries API returns entries the broker deleted

**What it is.** `/get-accounting-entries/` (JSON list of the ledger) had no `is_deleted` filter and sends no
"deleted" flag, so a payment deleted on the Accounting page (a soft delete) was still returned as a normal entry.
Production test: `accounting` "deleted entries are not listed".

**How to trigger it by hand.**
1. Accounting: add a payment with remark `GONE`, then delete it.
2. Open `/get-accounting-entries/` in the browser.
3. Before the fix: the JSON contains the `GONE` entry. After: it does not; live entries are still listed.

**Fix.** `home/views.py` `get_accounting_entries`: the query filters `is_deleted=False`, like every other
ledger total in the app.

**Guard.** `test_security_playwright.py`: new `test_a_deleted_ledger_entry_is_not_in_the_entries_list`.
(Committed together with entry 16: same file, same area.)

### 18. Twelve data-changing endpoints are exempt from CSRF protection; the Tally update needs no login

**What it is.** Twelve views carried `@csrf_exempt`: `BulkDeleteOrders`, `update_telly_status`,
`soft_delete_accounting`, `restore_accounting`, `place_order_view` (BUY / SELL order entry), the Telegram OTP and
"send status" endpoints, `generate_group_share_image` and `Share_AppDetails`. An exempt view accepts a POST from
any website while the broker is logged in, so a page on another site could delete orders, delete or restore
ledger entries, change Tally or place orders with the broker's session. `update_telly_status` also had no login
check at all: a POST without a session was answered 200.
Production tests: `security` "several JSON endpoints are csrf_exempt", `securitymore` (the four endpoints),
`public` "POST /update-telly-status/ without a session".

**How to trigger it by hand.**
1. Log in as a broker in one tab. Note an IPO id that has orders and one order id (Orders page).
2. Save this as `csrf.html` on your computer and open it in the SAME browser (replace `<ipo>` and `<order id>`):
   `<script>fetch('http://127.0.0.1:8000/<ipo>/BulkDeleteOrders/', {method:'POST', credentials:'include', mode:'no-cors', body: JSON.stringify({order_ids:[<order id>]})})</script>`
3. Reload the Orders page. Before the fix: the order is gone (another "site" deleted it). After: the order is
   still there; the request was refused with 403 (CSRF).
4. Login check: in a private window (logged out) run in the Console
   `fetch('/update-telly-status/', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'}).then(r=>console.log(r.status))`
   Before: 200. After: 403 from the browser (no token) and 401 when a valid token is sent without a session.

**Fix.**
- `home/views.py`: all twelve `@csrf_exempt` decorators removed (none is left in the app); `update_telly_status`
  answers 401 without a session.
- Every page that calls these endpoints already sent the `X-CSRFToken` header, except two, which now do:
  `templates/accounting.html` (delete entry) and `templates/OrderDetailsUnified.html` (share records).
- Checked with the browser tests of BUY, SELL, Orders, Trades, Status, Positions, Accounting and Group Wise.
Note for integrations: anything OUTSIDE the app that posted to these URLs without a CSRF token (a script, a bot)
will now get 403. Nothing like that exists in this repository.

**Guard.** `test_security_playwright.py`: `test_no_data_changing_endpoint_is_exempt_from_csrf_protection`
(was the known-bug test; now scans every URL of the project), new
`test_the_formerly_exempt_endpoints_refuse_a_post_without_a_csrf_token` and `test_the_tally_update_needs_a_login`.

### 19. Groupwise export sends an Excel file but declares it as text/csv

**What it is.** `/download-Groupwise` (`exportGroupwise`) writes an `.xlsx` workbook and names it
`GroupWiseDashboard.xlsx`, but the response header said `Content-Type: text/csv`. A client that trusts the
declared type opens the binary workbook as text. (The route is kept on purpose for future use.)
Production test: `billingpage` "groupwise export declares an Excel content type".

**How to trigger it by hand.**
1. Log in, press F12, open the Network tab, then open `/download-Groupwise`.
2. Click the request and look at Response Headers -> Content-Type.
3. Before the fix: `text/csv`. After: `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`.

**Fix.** `home/views.py` `exportGroupwise`: the response is created with the Excel content type.

**Guard.** `test_billing_playwright.py`: `test_groupwise_export_declares_an_excel_content_type` (was the
known-bug test; also checks the file name and that the body is a real workbook).

### 20. Stored XSS: names, remarks and addresses are inserted unescaped into the hand-built tables of almost every page

**What it is.** Most list pages build their table in `home/views.py` as a text string (`html_table += f"..."`)
and print it with `|safe`, so Django's automatic escaping does not apply. Group names, client names, IPO names,
remarks, addresses, e-mail, mobile, demat and application numbers were inserted as typed. Markup in any of them
ran in the broker's browser, and a quote broke the attribute it was placed in (e.g. the client-name input on the
Application page lost everything after an apostrophe: `O'Brien` became `O`).
Places found: Client Setup list, Group Setup list, IPO Setup (remark, delete popup), Orders list (group, remark),
Application BUY / SELL (group, client name, demat, application number, remark, the PAN input's name), Client
Wise Billing (group, PAN, remark), Status (group links, remark tooltip), Positions, Group Wise dashboard (group
and IPO names), Accounting (IPO, group, remark inside its text box), Trades (IPO, group, remark), the delete
popups, and two script blocks of the Application page (`JSON.parse('...')` of the group list,
`serverExistingPans`).
Production tests: `orders` "a remark with markup is escaped", `setup` "markup in the client name is escaped",
`accounting` "a remark cannot break out of its text box".

**How to trigger it by hand.**
1. Group Setup: add a group named `TEST <i>X</i>` with address `<b>BOLD</b>`.
   Before the fix: the list shows an italic X and bold BOLD. After: the tags are shown as text.
2. Client Setup: add a client named `O'Brien <u>U</u>` in that group. Before: underlined U in the list.
3. Place a BUY order for that group with remark `<script>alert(1)</script>` and open Orders.
   Before: an alert box pops up. After: the remark is shown as text.
4. Open Application BUY Order for the IPO, give the application that client's PAN and save. Before: the client
   name box shows only `O`. After: the full name.
5. Accounting: add a payment with remark `</textarea><b>OUT</b>`. Before: the bold word OUT appears outside the
   remark box. After: it stays inside the box as text.

**Fix.**
- `home/views.py`: about 85 insertions are now wrapped in `escape()` (text and attribute values) or `escapejs()`
  (values inside an inline JavaScript call such as `ondblclick="sendPostRequest('...')"`). The old "safe_remark"
  helpers (which only replaced quotes) use `escape()` too. A comment at the import explains the rule.
- `templates/OrderDetailsUnified.html`: the two `JSON.parse('{{ ...|safe }}')` use `|escapejs`;
  `existing_pans` is written with `<` as `<`.
- Text without special characters is rendered exactly as before; `&`, `<`, `>`, `"`, `'` now show as themselves
  instead of being interpreted.

**Guard.** `test_security_playwright.py`: new
`test_markup_and_quotes_in_names_and_remarks_are_escaped_on_every_page` (one IPO / group / client / order /
application / ledger entry with markup and both quotes in every free-text field, checked on 21 pages), plus the
full local suite.

### 21. Setup forms: over-long text, a blank Retail lot size or an unknown group answers 500 instead of a message

**What it is.** Three kinds of 500 on the IPO / Group / Client setup forms (found by the production suite, module
`setup`; nine known-bug tests there):
1. Text longer than its database column: IPO name (100), IPO remark (500), group name (100), group address (500),
   client name (100), Client-ID/DP-ID (100). Production MySQL rejects it ("Data too long") and the page answered
   500. Locally SQLite stored it silently, which is why no local test saw it.
2. A blank Retail lot size passed the number check and then crashed the save (`float('')`).
3. Add Client with a group name that does not exist (stale page, renamed group) raised DoesNotExist.

**How to trigger it by hand.**
1. Group Setup -> Add Group. The Group Name box may limit typing, so use the Console (F12):
   `fetch('/AddGroup', {method:'POST', headers:{'X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body:new URLSearchParams({GroupName:'G'.repeat(101)})}).then(r=>console.log(r.status))`
   then reload Group Setup. On production before the fix: status 500. After (and locally): red message
   "Group name can be at most 100 characters (you entered 101)." and no group. Same idea for `/AddIPO` (`name`,
   `Remark`) and `/AddClient` (`Name`, `ClientIdDpId`).
2. IPO Setup -> Add IPO with the Retail lot size left empty (remove the `required` attribute with the inspector,
   or post with the Console). Before: 500. After: "Retail lot size is required."
3. Open Client Setup in two tabs. In tab 1 rename a group. In tab 2 (not reloaded) add a client and choose the old
   group name. Before: 500. After: "Group not found. Please choose a group from the list."

**Fix.** `home/views.py`: new `_form_length_errors()` checks each free-text field against the model's own
`max_length`; used by AddIPO, update (edit IPO), AddGroup, UpdateGroup, AddGroupFromPlaceOrder, AddClient and
UpdateClient. `_ipo_number_errors` treats the Retail lot size as required. AddClient looks the group up with a
message instead of `.get()`. The quick "add group" box on BUY / SELL now applies the Group Setup name rules too
(no comma / slash), because the page it redirects to puts the name in the URL.

**Guard.** `test_security_playwright.py`: new
`test_text_longer_than_its_column_is_refused_with_a_message_on_every_setup_form` (9 form / field pairs),
`test_text_exactly_as_long_as_its_column_is_still_accepted`,
`test_an_ipo_without_a_retail_lot_size_is_refused_with_a_message`,
`test_a_client_for_a_group_that_does_not_exist_is_refused_with_a_message`. IPO / Group / Client Setup and BUY
page tests (154) still pass.

### 22. A page size that is not a positive number crashes eight list pages (500)

**What it is.** The list pages read their rows-per-page value from the request (it is also remembered in the
session) and pass it straight to Django's `Paginator`. `abc`, `1.5`, `0` or `-1` made the paginator raise and the
page answered 500. Affected: IPO Setup, Client Setup, Group Setup, Orders, Status, Group Wise dashboard, Back Up,
Trades. Production test: `pages` "a bad page size does not crash the server" (Group Wise).

**How to trigger it by hand.**
1. Log in and open `/GroupWiseDashboard?GWD_page_size=abc` (also try `0` and `-1`).
2. Before the fix: "Server Error (500)". After: the page opens with the default 50 rows.
3. Other pages take the size from their dropdown (a POST); to try them, edit the dropdown with the inspector
   (change an `<option value="100">` to `value="abc"`), then select it.

**Fix.** `home/views.py`: new `_rows_per_page()` turns the value into a positive whole number or the default 50;
all twelve `Paginator(..., page_size)` calls use it. "All" is unchanged (handled before the paginator).

**Guard.** `test_security_playwright.py`: new
`test_a_page_size_that_is_not_a_positive_number_does_not_crash_any_list_page` (10 pages x 5 bad values).

### 23. Firm allotment with a quantity that is not a number crashes (500)

**What it is.** The "Firm Allotment" form on Application BUY / SELL (`FirmAllotment`,
`/<ipo>/<BUY|SELL>/FirmAllotment/...`) wrote the typed quantity straight into the number column. Text such as
`abc` raised an unhandled error (500); a negative number would have been saved and billed.
Production test: `billing` "a text allotment does not crash the server". (The second test there, "unknown group",
is covered by entry 5: it now answers 404.)

**How to trigger it by hand.**
1. Open Application BUY Order of an IPO that has applications.
2. Use the Firm Allotment box; the input is numeric, so change it with the inspector to `type="text"` (or post
   with the Console), type `abc` and submit.
3. Before the fix: "Server Error (500)". After: red message "Allotted quantity must be a number (0 or more)." and
   no application changes. A normal number still sets every application; an empty box still clears them.

**Fix.** `home/views.py` `FirmAllotment`: the quantity is checked (a finite number, 0 or more) before any update.

**Guard.** `test_security_playwright.py`: new `test_a_firm_allotment_that_is_not_a_number_is_refused_with_a_message`.

### 24. Opening /add-transaction/ in the browser answers 500

**What it is.** `/add-transaction/` is the URL the payment form posts to. A plain visit (GET) rendered the template
`accounting/Accounting.html`, which does not exist (the page is `templates/accounting.html`), so it answered 500.
`/add_transaction_group/` rendered the Group Wise template without the data its real view prepares.
Production test: `accounting` "a GET on add-transaction opens the accounting page".

**How to trigger it by hand.**
1. Log in and type `/add-transaction/` in the address bar.
2. Before the fix: "Server Error (500)". After: you land on the Accounting page. `/add_transaction_group/` lands
   on the Group Wise dashboard.

**Fix.** `home/views.py`: both views redirect a GET to the real page (`accounting` / `GroupWiseDashboard`).

**Guard.** `test_security_playwright.py`: new
`test_opening_the_add_transaction_urls_in_the_browser_leads_to_the_real_pages`.
(Committed together with entry 23.)

### 25. Production runs without Secure cookies, HSTS, https share links or no-store, and with DEBUG on

**What it is.** Six production findings that are all server configuration (`userproject/settings.py`):
- the `sessionid` and `csrftoken` cookies are not flagged Secure (`public`, `ui`);
- no `Strict-Transport-Security` header (`security`);
- broker pages are sent without `Cache-Control: no-store` (`security`);
- share links come back as `http://ipoutility.in/...` because Django does not know it is behind an https proxy
  (`sharelinks` "the generated link uses https");
- `DEBUG = True` was hard-coded: a 404 or an error shows Django's debug page with the URL list and setting names
  (`public`, `security`).

**How to see it by hand (on the live site).**
1. Log in on https://ipoutility.in, press F12 -> Application -> Cookies: `sessionid` has no tick under "Secure".
2. Network tab, click any page request: no `strict-transport-security` and no `cache-control` response header.
3. Open `https://ipoutility.in/this-page-does-not-exist`: a yellow Django page "Using the URLconf defined in ...".
4. Generate a share link on Application BUY Order: it starts with `http://`.

**Fix (nothing changes until you switch it on).** These cannot simply be turned on in the code: local runs, the
tests and the desktop EXE use plain `http://127.0.0.1`, where a Secure cookie is never sent and nobody could log
in. So:
- `IPO_HTTPS_ONLY=1` (environment or `.env` on the web server; ignored in EXE mode) turns on Secure session and
  CSRF cookies, HSTS for one year, trust in the proxy's `X-Forwarded-Proto: https` header (https share links) and
  the new `home.middleware.NoStoreMiddleware` (`Cache-Control: no-store, private` on logged-in pages).
- `DJANGO_DEBUG=false` turns DEBUG off. The default stays `true`, exactly as before.

**What you have to do on the server** (this is the one fix that needs action besides deploying):
1. Make sure nginx / Cloudflare sends `X-Forwarded-Proto https` to Django (nginx:
   `proxy_set_header X-Forwarded-Proto $scheme;`).
2. Add `IPO_HTTPS_ONLY=1` and `DJANGO_DEBUG=false` to the server's `.env`, restart, log in again.
3. With DEBUG off Django no longer serves static files itself; the site already uses WhiteNoise / `STATIC_ROOT`
   for that, but check the pages still have their styles after the restart (run `collectstatic` if not).

**Guard.** `test_security_playwright.py`: new
`test_the_https_hardening_is_off_by_default_and_in_the_desktop_app`,
`test_the_https_hardening_switch_turns_on_secure_cookies_hsts_and_no_store`,
`test_the_no_store_middleware_marks_logged_in_pages_only`.

### 26. BUY / SELL pre-selects the group of the newest order of ANY broker

**What it is.** (Listed under "Known open problems" in CLAUDE.md and plan.md.) When the BUY or SELL page opens
without a group in the URL, the pre-selected group was `Order.objects.latest('id').OrderGroup.GroupName`: the
newest order in the whole database, whoever placed it. On the shared web server that is usually another broker's
order, so the page was handed another broker's group name: normally nothing got selected, and if both brokers
have a group of the same name, the wrong one was.

**How to trigger it by hand.** Needs two broker accounts, A and B.
1. As A place a BUY order for group `ALPHA` in one of A's IPOs.
2. As B place any order (it is now the newest order in the database).
3. As A open the BUY page of the IPO from step 1 (from IPO Setup, not straight after saving an order).
4. Before the fix: the Group dropdown shows "Select Group" (B's group name does not exist for A).
   After: `ALPHA` is pre-selected.

**Fix.** `home/views.py`: new `_default_order_group(user, IPOid)` used by both pages: the broker's newest order in
this IPO, else the broker's newest order in any IPO, else nothing.

**Guard.** `test_security_playwright.py`: new
`test_the_default_group_on_buy_and_sell_is_the_brokers_own_latest_order`. BUY, SELL and Orders page tests (125) pass.

### 27. Allotment Checker charges a quota unit for a mistyped PAN that is never looked up

**What it is.** In `/allotment-checker/check` the daily quota was consumed for every value of the batch BEFORE
the invalid PANs were taken out. A mistyped PAN (`BADPAN`) is answered on the spot as "Invalid PAN format" and
never reaches the registrar, but it still cost one unit. Found while correcting the production tests.

**How to trigger it by hand.**
1. Allotment Checker: note the "remaining" figure. Choose a registrar and IPO.
2. Paste `BADPAN` and `12345` (no valid PAN) and press Check.
3. Before the fix: remaining drops by 2. After: it does not change; both rows say "Invalid PAN format".

**Fix.** `home/allotment_checker_views.py`: the invalid PANs are separated first and the quota is charged for the
valid ones only.

**Guard.** `test_allotment_checker_playwright.py`: new `test_an_invalid_pan_costs_no_quota`. Production:
`allotmentmore` `test_an_invalid_pan_costs_no_quota` (known bug until deployed).

### 28. Application save drops the allotted quantity (and demat / application number) when they arrive before the PAN field

**What it is.** `Update_pann` collects the fields of one application row (`PAN_<id>...`, `allotedqty_<id>`,
`DematNo_<id>`, `Application_<id>`, `clientname_<id>`) into one dict per row. For the PAN field it assigned a
NEW dict, which threw away whatever had been collected for that row already. The page's own form lists the PAN
first, so normal use was fine; any request that lists another field first (a script, an import tool, a browser
extension reordering fields) lost those values while the answer still said "success". Found because the
production test fixtures sent the quantity first.

**How to trigger it by hand.**
1. Open Application BUY Order of an IPO with an application without PAN; note its row id (inspect the PAN input).
2. In the F12 Console (replace `<ipo>`, `<id>`, `<rate>` e.g. `450.0`):
   `fetch('/<ipo>/BUY/update_pann/All/All/All?page=1', {method:'POST', headers:{'X-Requested-With':'XMLHttpRequest','X-CSRFToken': document.cookie.match(/csrftoken=([^;]+)/)[1]}, body:new URLSearchParams([['allotedqty_<id>','10'],['PAN_<id>_<rate>_____','ABCDE1234F'],['clientname_<id>','TEST']])}).then(r=>r.text()).then(console.log)`
3. Reload. Before the fix: the PAN is saved, the allotted quantity is empty. After: both are saved.

**Fix.** `home/views.py` `Update_pann`: the PAN field updates the row's existing dict.

**Guard.** `test_security_playwright.py`: new
`test_an_application_save_keeps_every_field_whatever_order_they_arrive_in`.

### 29. Group Wise: hiding one IPO column also hides every IPO whose name starts with the same 12 characters

**What it is.** The Columns menu of the Group Wise dashboard remembers hidden columns by NAME (in the browser's
localStorage). An IPO header shows a cut name (`ABC INFRASTR...`), and that cut text was used as the name. Two IPOs
whose names start with the same 12 characters therefore had the same key: hiding one hid both, with all their
figures, as soon as the table was reloaded (search, paging, opening the page again), and the menu listed two
identical entries. The menu entry was also built by joining HTML strings with the IPO name in it.
Found through the production test `groupwise` `test_single_ipo_column_toggle` (all test IPOs share a prefix).

**How to trigger it by hand.**
1. Create two IPOs `TEST LONG NAME ONE` and `TEST LONG NAME TWO`, with one order each for the same group.
2. Open Group Wise Dashboard -> Columns. Before the fix both entries read `TEST LONG NA...`.
3. Click the first one, then type something in the search box (the table reloads).
4. Before the fix: both IPO columns are gone. After: only the one you clicked is hidden, and the menu shows the
   full names.

**Fix.** `templates/GroupWiseDashboard.html`: new `columnKey()` uses the full name from the header's title; the
menu, the saved list and the re-apply step all use it, and the menu entry is built with jQuery `.text()`.
Note: columns hidden before this change were saved under the cut name and will show again once; hide them again.

**Guard.** `test_groupwise_playwright.py`: new
`test_hiding_one_ipo_column_leaves_an_ipo_with_a_similar_name_alone`. The production test is marked as a known
bug until deployed.

### 30. Group Wise: the footer changed with the search box and the Show Zero Due switch

**What it is:** the footer of the Group Wise Dashboard (JV, Collection, Due Amount) was added up over the groups left on screen, after the search box and the "Show Zero Due Account" switch. Turning the switch off dropped the collection of the settled groups from the footer while the footer Total still counted all their orders, so the footer Due jumped although the hidden groups owe nothing. Searching for one group made the footer show only that group.

**Where:** `home/views.py`, `GroupWiseDashboard`, the footer block (`all_jv_sum`, `all_collection_sum`).

**How to reproduce (before the fix):**
1. Open Group Wise Dashboard with "Show Zero Due Account" ticked and write down the footer JV, Collection and Due Amount.
2. Untick "Show Zero Due Account": the footer figures change.
3. Type one group name in the search box: the footer changes again.

**Fix:** the footer sums over `all_groups` (every group of the broker) instead of `all_grpname` (the filtered list). The lookups it uses were already built over all groups. Comment in the code explains it.

**Tests:** `test_footer_totals_do_not_change_with_the_zero_due_switch` (was a known bug, now a normal test, local and production) and the new `test_footer_totals_do_not_change_with_the_search_box`. Both fail on the old code and pass now.

**Not fixed here:** the footer Total still counts the orders of pre-open IPOs (the second Group Wise bug at the top of this file).

### 31. Group Setup: the e-mail field's pattern is rejected by the browser (console error)

**What it is:** the Email input of the Add Group form has `pattern="[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$"`. Current browsers compile a pattern with the `v` flag, where an unescaped `-` at the end of a character class is a syntax error, so the browser logged "Pattern attribute value ... is not a valid regular expression" and the pattern was not applied (the server still checks the e-mail).

**Where:** `templates/GroupSetup.html`, the Email input of the ADD KOSTAK GROUP modal.

**How to reproduce (before the fix):**
1. Open Group Setup with the browser console open.
2. Click ADD KOSTAK GROUP, fill the name and an e-mail, click Submit Form.
3. The console shows the "not a valid regular expression" error.

**Fix:** `-` is escaped in both classes: `[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$`.

**Test:** `test_the_email_pattern_is_a_valid_regular_expression_for_the_browser` (local); it fails on the old template and passes now.

**Not reproduced locally:** the other two console errors seen on testapp (`/IPOSETUP` "Unexpected end of input", `/ClientSetup` "this.select is not a function"); opening the pages and the add modals locally, with plain and hostile names, raised no error. They may come from an older or incomplete template on testapp.

### 32. User name case: login must match the registered name exactly; signup refuses any other spelling

**What it is:** on the website (MySQL) the database compares user names without caring about case (and ignores trailing spaces), so a user registered as `SampleUser` could also log in as `sampleuser`. In the desktop app (SQLite) the same login failed. The wanted rule: the name is typed exactly as registered, and nobody can register another spelling of an existing name.

**Where:** `home/views.py`, `loginUser` and `verify_email_otp`.

**How to see it (before the fix, website):**
1. Register `SampleUser`.
2. Log out and log in with the user name `sampleuser` and the same password: it works.

**Fix:**
1. `loginUser`: after `authenticate()`, the user is accepted only if `user.username` equals the typed name exactly. Otherwise the normal "Username or Password is Incorrect" answer.
2. Signup already refused a name that differs from an existing one only by case (`username__iexact`). `verify_email_otp` (the last step, after the e-mail code) now checks again just before the account is made, so two people who started signing up at the same time cannot both get `SampleUser` / `sampleuser`.

**Tests (local):** `test_login_needs_the_name_exactly_even_if_the_database_ignores_case` (the login is mocked to behave like MySQL), `test_a_name_that_differs_only_by_case_is_refused_at_signup`, `test_the_last_signup_step_refuses_a_name_that_was_taken_in_the_meantime`. The first and third fail on the old code.

**Production:** `test_the_username_is_case_sensitive` stays a known bug on testapp until this is deployed. After the deploy and a re-run it shows as an unexpected success and its mark can go.

### 33. Delete group, client, IPO, order (and the two delete-all URLs) ran on a plain GET

**What it is:** `/DeleteGroup/<id>`, `/DeleteClient/<id>`, `/delete/<ipo id>`, `/DeleteOrder/...`, `/DeleteAllClient` and `/<ipo id>/DeleteAllOrders/` deleted data when they were opened as a plain GET. The Delete buttons simply sent the browser to that address, so any link or redirect on another web page could make a logged-in broker's browser delete a group, client, IPO or order. (Login cookies are `SameSite=Lax`, so an invisible `<img>` from another site does not carry the login, but a link the user clicks, or a page that redirects the browser, does.)

**Where:** `home/views.py` (`destroy`, `DeleteClient`, `DeleteAllClient`, `DeleteGroup`, `DeleteOrder`, `DeleteAllOrders`) and the pages that call them (`GroupSetup.html`, `IPOSETUP.html`, `GroupWiseDashboard.html`, `trades.html`, `Order.html`, `EditOrder.html`, `ClientSetup.html` and the Client Setup table built in the `ClientSetup` view).

**How to see it (before the fix):**
1. Create a group `ZZ_TEST_DELGET` in Group Setup and note its id.
2. In a new tab open `/DeleteGroup/<id>`: the group is gone, with no question and no POST.
3. Or put `<a href="http://localhost:8000/DeleteGroup/<id>">free gift</a>` in a local file, open it while logged in and click the link.

**Fix:**
1. The six views carry `@require_POST`: a GET answers 405 and deletes nothing. The login check still runs first.
2. `basic.html` has a small helper, `ipoPost(url, target)`, that submits a hidden form with the CSRF token. Every Delete button calls it instead of `window.location.href`, so the page still gets the same redirect and message as before. The "delete all clients" download goes into the hidden frame (`name="downloadIframe"`) with a POST. The "delete all orders" `fetch` sends a POST with the `X-CSRFToken` header.
3. The URLs did not change.

**Tests:** local `test_the_delete_urls_refuse_a_plain_get` (fails on the old code), `test_the_delete_urls_still_delete_on_a_post`; the existing tests that looked up unknown ids now POST. Production: `test_deleting_a_group_needs_a_post` is a normal test now, and the test helpers (cleanup, sweep) delete with POST, which works on old and new servers. The browser tests that click the Delete buttons exercise the new helper.

### 34. Allotment Checker: the 'Search PAN or name' box did not filter the results

**Found by:** the production browser test `test_duplicates_are_ignored_and_the_table_filters_and_searches` (3 rows stayed after typing a search).

**Bug:** `renderResults()` reads `#ac_filter_text` but nothing called it while typing, so the search box on /allotment-checker did nothing (it only took effect after a status card was clicked or a row opened).

**Fix:** one line, `el('ac_filter_text').addEventListener('input', renderResults);`, in `templates/allotment_checker.html`.

**Tests:** `test_typing_in_the_search_box_narrows_the_result_rows_at_once` and `test_the_search_box_and_a_status_card_work_together` (local browser suite, both fail on the old code); the production test above covers the deployed page.

**Manual check:** run a check with three PANs, type part of one PAN (or of an applicant name) in the search box: only the matching rows stay; clear the box and all come back.

**Needs deploy:** `templates/allotment_checker.html`.

### 35. Order Detail 'Update All' (update_pann) failed with 500 InterfaceError on testapp

**Found by:** the production dashboard test (its fixture saves allotments through the same request the Order Detail page's *Update All* button sends). testapp answered **HTTP 500, "InterfaceError at /<ipo id>/BUY/update_pann/All/All/All"**, on the first try and on a retry. The live site (ipoutility.in) did not show it.

**Cause (most likely, not reproduced on MySQL):** `Update_pann` (and the ten registrar allotment checks of the old allotment page) run `asyncio.run(...)`; their database calls go through `sync_to_async`, which runs in asgiref's own helper thread. Django only closes old or broken connections for the *request* thread (`request_started` / `request_finished`), so the helper thread's MySQL connection was never checked: once MySQL dropped it (idle timeout, a database restart) every later save failed with `InterfaceError: (0, '')` until the application was restarted. Local tests use SQLite and never see it. `CONN_MAX_AGE=60` (added 27 Oct, `userproject/settings.py`) keeps such a connection open longer, which makes it more likely; the live site probably differs in that setting, the installed `asgiref` / driver versions, or the database's idle timeout.

**Fix:** `run_async_with_fresh_db(coroutine)` in `home/views.py` runs `close_old_connections` before and after the work *in the same helper thread* (via `sync_to_async`), so Django drops a dead connection and reconnects, and honours `CONN_MAX_AGE`. Used for the PAN / allotment save (`process_data`) and the ten registrar checks.

**Tests (local, no browser, `test_old_allotment_playwright.py`):** the helper checks the connection before and after, in the helper thread and not the request thread; it still checks after an error; the Update All request refreshes twice and still saves the allotted quantity; a registrar check refreshes twice. All four fail on the old code.

**Manual check on testapp:** deploy `home/views.py`, restart, then Order Detail > type an allotted quantity > *Update All*: it saves. Run `run_tests.py --target prod --yes-prod dashboard` (the dashboard fixture is the failing request). To prove the cause, before deploying you can instead set `DB_CONN_MAX_AGE=0` and restart: if the save then works, it was the stale connection. If the 500 persists after the fix, send the error page's *Exception Location* and traceback (the dashboard test now prints them).

**Needs deploy:** `home/views.py`.
