# Plan

Work items from Trello, in Trello order. Status: `todo` / `in progress` / `done`.
Update the status here when an item changes; add decisions under the item.

## 1. 30-day free trial with secure free sign-up (todo)
Self-service sign-up that gives a new broker a 30-day free trial.
- Security: email (or mobile) verification, strong passwords, rate limiting / captcha against fake sign-ups,
  one trial per person.
- When the trial ends: block access (or read-only) until the account is upgraded.
- Open questions: what is included in the trial (limits, allotment access)? What happens to the data after it ends?

## 2. Tutorial guide for IPO Utility (todo)
A guide for every page of the app, with documentation, plus a Q&A / FAQ section if possible.
- Open questions: in the app (help pages / tooltips / walkthrough) or a separate document? Screenshots or videos?

## 3. Terms and conditions + disclaimer (todo)
Add a Terms and Conditions page and a disclaimer.
- Open questions: who provides the text? Must users accept them at sign-up / first login (store the acceptance)? 
  Where is the disclaimer shown (footer, login page, reports)?

## 4. Application BUY / SELL Order Detail: narrower PAN column (todo)
On the Application BUY Order and Application SELL Order pages (`/<IPOid>/OrderDetail/BUY|SELL`,
`templates/OrderDetailsUnified.html`), make the PAN Number column only as wide as a PAN needs (10 characters),
not wider.

## 5. Filter by remark (todo)
Add a remark filter to the Application BUY Order and Application SELL Order pages, and to the Orders page if possible.
- Remarks are stored on `Order.remark` (JSON: tags such as "Shareholder Application" + free text).
- Open questions: filter by tag (dropdown), by text search, or both? Must the filter survive a PAN save / bulk upload
  like the other filters?

## 6. One-field date range filter on Accounting and Trades (in progress)
One flatpickr `mode: "range"` field in `templates/partials/date_filter_flatpickr.html`, shown as
`05/11/2026 to 29/11/2026`. Two hidden inputs keep the old names, so views and URLs are unchanged.
- Accounting's `date_from` is the NEWER date, so it passes `newest_first=True`; both pages pass `max_date='today'`.
- One date means that single day. Typing is a simple formatter; editing one part of a date in place was dropped.
- Remaining: try it in the browser and in the EXE, then commit.

## Other open work (from earlier sessions)
- Allotment double count (on hold): both allotment checks write a PAN's total allotted quantity to every
  application of that PAN, so billing counts it twice. Needs a rule for splitting between a normal and a
  shareholder application.
- BUY / SELL default group: done (2026-11-19, `resolving_bug.md` entry 26): the broker's own latest order, this IPO first.
- Bug-fix round of 2026-11-19: see `resolving_bug.md`. Left to do there: deploy, set `IPO_HTTPS_ONLY=1` and
  `DJANGO_DEBUG=false` on the server, decide L1-L3 and N1, fix the production-test problems in its triage table.
- Allotment checker download: `.xls` / `.xlsm` uploads use the same code but have no test.
