# Progress

**The project is finished. All phases, 0 to 11, are done.**

Phase 4 had two parts. Both are tested with a real camera and two people, see the camera tests in its log.

| Part | Steps in `BUILD_PROMPT.md` | What |
|---|---|---|
| A | 1 to 9 | Face engine, consent, enrolment, encrypted embeddings, sessions, live attendance with liveness and group mode, recognised and unrecognised list, close session, manual correction |
| B | 10 to 15 | Attendance Excel upload, daily and subject views, percentage and low attendance, student pages, `calibrate_faces`, classes needed, `evaluate_faces`, demo sessions |

## Next step

None. The last full test run was 958 passed, on 25 December 2026. Only documents, pictures and a licence note changed after it.

## Decisions

- The ten planning files (`CLAUDE.md`, `BUILD_PROMPT.md` and every `.md` in `docs/` except this one) stay private, and so does `docs/EXPLAIN.md`, the owner's notes on which file does what. They are listed in `.git/info/exclude`, which is not part of the repo, so a new clone doesn't have them or the exclude list.
- When a phase needs a browser check, the server is started and checked first, and only the link and what to look at are handed over. No `.env` edits or setup commands are asked for.
- Phase 8 charts use the `dataviz` skill, with our palette and the rules in `docs/DESIGN_SYSTEM.md` section 7.
- Design Auditor replaces SlopScan in Phase 10.
- The Admin can reset a student's password on the student page: it asks first, shows the new temporary password once, forces a change at the next login, clears a login lockout, ends open sessions and writes an audit row without the password. The login page says "Forgot your password? Ask the college office."
- The list of tools not used moved to `docs/TOOLS_NOT_USED.md`, which is private.
- Excel import: when a roll number or email appears twice in one file, every copy is refused, because the file doesn't say which one is right.
- Temporary passwords are never stored in readable form. They are on the page that made them, or in the file downloaded from it, and nowhere else.

## Notes for later phases

- **All screens:** the shared parts are tags in `core/templatetags/ui.py` (`{% load ui %}`), and `/styleguide/` shows each one. Form fields use `{{ form.name.as_field_group }}`. Pages extend `base.html`, and need both the `title` and the `heading` block.
- **All screens:** the sidebar pages are in `core/navigation.py`. A wrong URL name there is an error on every page.
- **Tables:** give a column the class `col-more` to move it behind a button on phones.
- **Forms:** `ui.js` blocks a second click on every POST form until the next page loads. A POST that answers with a file download never loads a page, so its button would stay busy. Use a link for downloads, or handle that case.
- **Reports:** a new report is one `Report` class (`core/reports.py`) with its filters, columns and `load()`, plus one line in `core/urls.py`. The screen, Excel and PDF come from that.
- **Long words:** `ui.js` marks every element with a word of 20 letters or more as `long-word`, and `app.css` breaks only those. A rule for all words would also split amounts and dates.
- **Editing in two tabs:** `RefusesOldPage` in `core/forms.py` refuses a page that was opened before somebody else saved. Students and questions use it. The page has to send `form.seen` as a hidden input.
- **Audit log:** `record_changes` in `core/services.py` records only what is different. A new detail in `record_audit` needs a label in `core/audit_log.py`. Without one it stays hidden, and a test fails.
- **Large numbers of rows:** SQLite takes 32,766 values in one query, so lists for the whole college use a subquery and never a list of ids (`every_account` in `fees/services.py`).
- **Templates:** Django calls a class that it is given. Set `do_not_call_in_templates = True` on it, as `Report` does.
- **How it works:** the steps are in `core/how_it_works.py`, each with its real file and function. A test looks each one up, so renaming a function there fails the test until the step is changed too. `static/js/walk.js` plays the steps, `walk-face.js` and `walk-paper.js` have the movement for each one, and the names must match the keys in Python.
- **Guided tour:** the stops are in `core/tour.py`, and `static/js/tour.js` plays them. It exists only with `DEMO_MODE=True` and for the Admin. Never add a page with the camera (`session_live`, `face_register`). A stop whose part isn't on the page is skipped, with a line in the console.
- **DEBUG=False:** `runserver` then serves no static files. `runserver --insecure` does, and is enough for checking on this computer.
- **New computer:** `setup.bat` does everything once and never overwrites an existing `.env` or database. `run.bat` starts the app and says when setup is missing. Both files need CRLF line ends.
- **Pages after logging out:** `NothingToGoBackToMiddleware` in `accounts/middleware.py` sends `no-store` for every page of a logged-in user. New views need nothing extra.
- **A new address** is checked by `core/tests/test_doors.py` by itself: login needed, 403 for a student, GET refused where data changes. It fails until the new address is in one of its lists.
- **A required list with nothing in it:** `ADD_FIRST` in `core/templatetags/ui.py` says what has to be added first, with a link.
- **Forms:** Django's own "This field is required." still shows unless a form sets its own text. Add the `PlainErrors` mixin from `core/forms.py` to a new form for short wording.
- **Phase 4:** `CSRF_COOKIE_HTTPONLY` is on, so `camera.js` can't read the CSRF cookie. It must read the token from the page.
- **Phase 4:** a student marked Absent when a session closes is stored as Manual, with no confidence score.
- **Phase 4, limits to check on real cameras:** match 0.50 and turn match 0.45 come from dataset tests (see the Phase 4 log). Margin 0.05, head turn 0.25, too dark below 40 and blurry below 45 are starting values. They were only tried on drawn faces and test pictures. The light and blur limits are in `attendance/camera.py`.
- **Attendance:** unrecognised faces are a time and a score, kept in memory until the session closes or the server restarts. They are never in the database.
- **Attendance:** in one-by-one mode, faces under 80 px wide in a 640 px picture count as people in the background.
- **Camera pages:** `static/js/camera.js` opens the camera and sends the pictures, `face-scan.js` draws the brackets, and `live.js` and `register.js` are one page each. Playwright's own small browser has no camera, so tests need a pretend one or an installed Chrome with a fake device.
- **Phases 4 and 7, Excel:** subclass `ExcelImport` (`core/excel.py`) for the columns and row checks, and `ExcelImportView` and `TemplateDownloadView` (`core/import_views.py`) for the pages. `students/excel_import.py` is the example. `unique` names the columns that must be unique together, with the message for each, for example roll number, subject and semester for results. `attendance/excel_import.py` is the example for several columns. List Roll Number and Subject Code in `code_columns`.
- **Phases 4 to 7:** `AcademicYearField`, `current_academic_year`, `grouped_courses` and `semester_choices` are in `academics/forms.py`.
- **Results:** every rule is in `results/services.py`. Pages, the Excel upload, `seed_demo` and the Phase 8 reports must go through it. `summarise` gives passed, credits and failed codes. A percentage is cut to two decimals and never rounded up.
- **Results:** the subject form refuses maximum marks below marks already given. After a change of maximum marks, pass marks or credits, saved results keep the old values until the Admin saves the grade rules page, which shows first what changes. The form says so.
- **Results, not built:** adding one result by hand (only by upload), and a grade point average. The requirements don't ask for them.
- **Feedback:** use `rating_summary()` in `feedback/services.py` for the average on the Phase 8 dashboard. It counts only the latest rating of each student.
- **Phase 8:** audit rows are written but have no page yet. It belongs to Reports.
- **Passwords:** temporary passwords use a lighter hash (20,000 rounds), because the full one takes 0.3 seconds each and an import can have 2,000 students. Django stores the student's own password with the full strength.

- **Attendance percentages:** `attendance/summaries.py` has them all. Only closed sessions count, and only for students with a mark in them. The percentage is cut to one decimal and never rounded up, so 74.96 can't look like 75. Phase 8 should use these functions for its charts and reports.
- **Demo sessions:** they have fixed dates, 9 November to 18 December 2026. `seed_demo` needs an Admin first, otherwise it skips them and says so.
- **Backups:** `private/backups/` has the database before the demo sessions (`db-2026-12-24-before-demo-sessions.sqlite3`), before the demo fees (`db-2026-12-24-before-demo-fees.sqlite3`), before the demo questions (`db-2026-12-24-before-demo-questions.sqlite3`) and before the demo results (`db-2026-12-24-before-demo-results.sqlite3`). They are not in git.
- **Money:** `core/money.py` has `rupees()` (Indian grouping, refuses a float) and the template filter is `rupees`. Add amounts up in Python, because SQLite adds decimals as floats.
- **Fees:** every rule is in `fees/services.py`. Pages, reports and `seed_demo` must go through it. `describe_fee` gives paid, pending, status, instalments and overdue for one fee. `every_account` does the same for many fees, and `add_up` adds them.
- **Fees:** Paid, Partial and Pending are stored. Overdue is not, because it changes with the date, so it is shown beside the status.
- **Fees:** a recorded payment can't be changed or cancelled in the app. The requirements don't ask for it.
- **PDF:** `core/pdf.py` has the fonts, colours and mark for Phases 6 to 8. `fees/receipt.py` is the example. The font has the ₹ sign. Hindi letters print unjoined, and other Indian scripts are missing from it, so `printed_text` (`core/forms.py`) refuses both in names. Use it for every new field that is printed.
- **Demo fees:** fixed dates, 12 November 2026 to 28 February 2027. A fee that is pending now becomes overdue after its date.

- **Forms:** `{% button %}` stops with an error when it gets an empty `href`, so a Cancel link can't turn into a submit button. A variable from `{% url … as x %}` exists only inside its own block. `core/tests/test_cancel.py` opens every page with a form. A new page with an id in its address must be added to its `records`.
- **Rows that can be added and removed:** `static/js/rows.js`, used for instalments and paper sections.
- **Papers:** every rule is in `papers/services.py`, and the random choice is in `papers/paper_generator.py`. An approved paper is shown and printed from its own copy (`approved_copy`), never from the question bank.
- **Papers, fonts:** signs that Noto Sans lacks, such as ⋈ ≤ ≥ ≠ ∈ √, are printed with Noto Sans Math (OFL, the licence is beside the font). The question form still refuses a sign that neither font has, and says which one. Hindi is refused too, because ReportLab doesn't join its letters.
- **Papers, limits:** there is no "answer any five" choice and no PDF of a draft. The requirements don't ask for them.

## Phase log

### Phase 11: README and push

- `README.md`: what the app does, a preview, setup on Windows, logins, how face attendance and question papers work, an architecture diagram, tests, face accuracy, privacy, limits and licences.
- `docs/screenshots/` has nine pictures, 609 KB together. They come from a separate copy with its own database and made-up data. The only face is the drawing from "How it works".
- Each licence was read at its source. Bootstrap, Bootstrap Icons and Chart.js in `static/vendor` are the same files as the published ones. The npm package of GSAP has no licence file, so `static/vendor/gsap/LICENSE.md` has its copyright line, a link to its terms and what they ask for.
- The README was followed in a new folder, from the ZIP file on GitHub to an Admin login and a student login. Steps 1 to 6 of `setup.bat` took six minutes on a slow connection (97 seconds in Phase 10), and the demo data about one minute. The student had to choose a new password first, and got 403 on an Admin page.
- Fixed in the README after that: the student logins stand in the middle of the output and are gone when the window closes, so it says to write them down first. It also explains the "Port 8000 is already in use" message and has the measured times.
- Port 8000 was in use during the test, so the copy ran on port 8124. The Windows warnings for a downloaded `.bat` file are described but were not triggered in this test.


### Phase 10: check everything

All of it on separate test databases with made-up data. Camera results are the ones from the camera test below.

**First start on another computer**

- `setup.bat` was run in a new clone in a folder with a space in its path: 97 seconds, then `run.bat` opened the login page. A second run kept `.env`, the data and the password. Without Python 3.12, without internet, or with registered faces but no `.env`, it stops with a clear message.

**Every requirement**

- All 165 IDs were tried in a browser, by a script that clicks and reads the pages, with the results looked at. The original document was read again line by line: nothing is missing. Its 16 tables and their columns are all in the database (`password_hash`, `created_date` and `status` of Users have Django's own names).

**Security**

- As a student with other people's ids, and logged out, on every address in the URL config: 403, 404 or the login page each time. Every action that changes data refuses GET and a missing CSRF token. Three deliberate mistakes in copies of the code were caught by the tests.
- 13 hostile files on each of the 3 uploads: all refused with a message. A very wide Excel file took too long before, and is refused now (at most 100 columns).
- 16,278 requests with odd values: no crash.
- Git history (85 commits at that time): no keys, databases, face data, real names or photos.
- **Fixed:** the Back button showed private pages after logging out. The style guide was open without the Admin login.
- `pip-audit`: one finding, CVE-2026-137940 in Pillow 13.0.0 (`ImageMath`). There is no fixed version yet, and the app never uses that part.
- `check --deploy` with `DEBUG=False`: W005, W008 and W021, all about HTTPS, which localhost doesn't have. The 403, 404 and 500 pages look right.

**Every screen**

- 68 pages at 1440 and 390 px, light and dark, all looked at. Also measured at 320, 360, 800, 1024, 1200, 1280 and 1366 px, with an empty database, and with 18 dialogs and 20 forms with errors open.
- **Fixed:** wide tables were cut off between 992 and 1199 px. Rows of the same student looked the same on phones and tablets. Long titles were cut after one line. On My fees the arrow that opens a row was cut off. In the dark theme the camera had no visible edge. An empty list in a form now says what to add first. The GSAP warning on the Question paper animation is gone.
- 52 cancels changed nothing in the database. Logging in, recording a payment and approving a paper work with the keyboard only.
- **2,000 students, slowest pages:** exam results PDF 2.7 s and Excel 1.4 s, pending fees PDF 1.1 s, fee collection PDF 1.0 s. On screen: exam results report 0.32 s, dashboard 0.27 s, grade rules 0.23 s. The live attendance page used one query for each student (341 for a class of 333) and now uses one for all.

**Design and code**

- Impeccable, Design Auditor and the Vercel guidelines, on the real pages in both themes. No contrast, label, id or focus problem on any page. **Fixed:** small links on the dashboard cards are easier to hit, long lines are shorter, a hidden heading on phones is back for screen readers, table headers have a scope, and two clumsy messages have clear words.
- **Removed:** `fonttools`, two unused imports, one unused style. Every template, script, address and style that is left is in use.

**Independent check (Reality Checker) and what came after it**

It was stopped early to save the usage limit, and found no serious problem. Its three points were real. Each was tried first on a separate database, then fixed. The Python fixes started with a failing test. The two layout fixes started with a failing browser measurement, which is not part of the test suite.

- **Fixed, long words:** a 150-letter name or 100-letter department without spaces pushed columns out of view on many pages (33 on the list, some of them tables that only had to scroll), and in cards it ran off the screen. Now it wraps. Measured on 69 Admin and student pages at 390, 768, 1024, 1200, 1280, 1366 and 1440 px, with normal and with long data. Right after the fix, every text on the normal pages was in the same place as before.
- **Fixed, tour script:** the 403, 404 and 500 pages no longer load it. No script error on any of them in a browser, also in the middle of a tour.
- **Fixed, other scripts in PDFs:** names of students (form and Excel), departments, courses and subjects take English letters and accents only. The same goes for subject codes, fee types and payment references, which are printed too. Questions and paper titles refuse Hindi. Names that are already saved stay, and the rest of such a record can still be edited. The real database has no such names, questions or fee texts.
- **Fixed, audit log:** it already had student activated or deactivated, password reset, fees, payments, marks, grade rules, attendance corrections, consent, faces, papers and Excel uploads. New: a student's course or roll number, a subject's maximum or pass marks, and activating or deactivating a department, course or subject. These three can't be deleted in the app. Passwords are never logged.

Then its "not checked" list:

- **Report PDFs:** all four, with and without filters, compared word by word with the rows, and the main totals with plain SQL. Nothing is missing.
- **Departments, courses and subjects:** editing, deactivating and activating work, also with hand-made requests. Nothing is lost.
- **Login lock:** closed after 5 wrong tries, still closed after 14 minutes and open after 15. Tries during the lock don't make it longer. Other students are not affected.
- **Two tabs, fixed:** the second save silently undid the first one, even a mobile number that the student had just saved. Now it is refused with a message, for students and questions.
- **Swapping one question in a paper:** this feature doesn't exist, only "Regenerate". The requirements don't ask for it.
- **Found on the way, fixed:** on the payment page at 1024 px the pending amount was cut off, also with normal data.

**Not fixed, with the reason**

- Two tabs with the same department, course, subject or fee type: the last save still wins. Only students and questions were asked for.
- Changing a student's name, email, semester or section, and adding a student by hand, are not in the audit log.
- Between 768 and 1199 px some wide tables scroll sideways, and so does the mark sheet on phones. That is on purpose.
- HTTPS, HSTS and a Content-Security-Policy: they belong to a real server, and this runs on localhost.
- Very long names are cut after two lines in the title at 320 to 390 px. The full name is on the page.
- Impeccable says the title sizes on phones are close together (18 and 22 px). `DESIGN_SYSTEM.md` sets them.
- The Vercel guidelines want Title Case on buttons and a warning before leaving a changed form. We use sentence case, and the warning would be a new feature.

### Phase 9: How it works and the guided tour

- **First, five fixes to Phase 8:** no empty gaps on the Admin dashboard, with money by cash, UPI and bank in the Fees card. Whole rupees without ".00" on the dashboards only. The pass rate with a % sign. A clearer message for a wrong person in the audit log. Report tabs in one row on phones.
- **How it works** has three tabs, each with its own address: Face attendance (10 steps, with the turned face and the failed checks), Question paper (9 steps, with recent questions and the best of 200) and Face accuracy. A step can be linked too, for example `/manage/how-it-works/#compare`.
- **The question paper example is real.** The generator draws it when the page opens, and nothing is saved. A test compares every table before and after.
- **The order of the paper steps follows the code:** the totals are checked before anything is picked. `DESIGN_SYSTEM.md` section 6 lists them after it.
- **Time for each step** depends on its text, at least 5 seconds at Medium. `DESIGN_SYSTEM.md` says about 2 seconds, which is too fast to read.
- **Class test, now a command:** `python manage.py evaluate_class --data <folder> --dataset <name>` needs a folder with one folder of photos for each person, outside the project. It saves `docs/evaluation/class_test.json`, which holds only numbers.
- **The AT&T photos are not on this laptop.** So the command ran on Labeled Faces in the Wild (158 people with at least 10 photos). Strangers accepted out of 6,000: 41 at 0.45 and **14 at 0.50**. Registered students missed out of 3,000: 17 at 0.45 and 24 at 0.50. So "none accepted" is true for AT&T only, and 0.50 is not perfect. The page shows both results and says which one was noted by hand.
- Two of those photos match another person and none of their own folder. They may be in the wrong folder, but that could not be confirmed, so they still count.
- **Guided tour:** 17 stops on the real pages. It moves with links only, and the page behind it can't be used while it is open. In a browser all 17 stops were played from start to end at Slow, Medium and Fast. There were only GET requests, no form was sent, the camera was never asked for, and only the logins of the test itself changed the database.
- **An old crash fixed:** the coverage map failed in a college without subjects.
- **Checked in a browser** at 1440, 1024, 390 and 320 px, light and dark: both animations and the tour from start to end at all three speeds, 60 quick arrow presses, a new window size in the middle of a step, the Back button during the tour, keyboard only, reduced motion and without JavaScript. No console errors.
- 854 tests pass.

### Phase 8: dashboards and reports

- Both dashboards, four reports (attendance, fee collection, pending fees, exam results) on screen, as Excel and as PDF, and a read-only audit log under Reports.
- The tests for the numbers came first. Every dashboard and report figure is compared with a direct SQL query. 14 deliberate mistakes were put into copies of the code. 11 were caught at once. The other 3 (the overdue filter, a payment on the last day of a period, one query for each audit row) got new tests and are caught now.
- 807 tests pass.
- "Today" is the date in India. Without a session today, the card says so and shows the last day that had one.
- What is counted: attendance counts one mark for each student in each session, pass and fail count subject results. Both cards say so.
- Pass and fail: our green and red are too close for people who are colour-blind (the `dataviz` check gives 6.1 in light and 3.0 in dark, and 8 is the target). So Fail is striped, has its number beside it, and there is a table under each chart.
- The attendance report leaves out students without a class in the chosen period, and inactive students. The two fee reports include inactive students, because their money still counts.
- A wrong filter shows no report at all, and a download without rows leads back to the page with the reason.
- The audit log hides the match score and who a new face looked like, because both come from comparing faces.
- Speed with 2,000 students, 240,000 attendance marks and 4,000 fees in a separate database: dashboard 0.9 s, attendance report 0.7 s, the other reports 0.1 to 0.3 s, audit log under 0.1 s. Downloads of all rows take 0.5 to 2.6 s. The number of queries is the same as with 60 students.
- Checked in a browser at 1440, 820, 390 and 320 px, light and dark, by keyboard, without JavaScript and with reduced motion. Every report was opened as a PDF and as an Excel file.

### Phase 7: results and feedback

- **Built:** Excel upload with a preview of old and new marks, mark sheets by course and semester, a page for each student, changing marks with a reason, grade rules, the student's own results, and feedback with 1 to 5 stars.
- **Grades, tests first:** each boundary is tested exactly on it, 0.01 below and 0.01 above, with maximum marks of 100, 75 and 150. A pass that would land on the fail grade, or a percentage without a rule, stops with a message.
- **Deliberate mistakes:** 22 in the result, upload and feedback rules. Each was caught by a test.
- **Changing the grade rules** shows which saved results change, asks, works them out again and writes one audit record. If results change while the confirm page is open, it asks again.
- **Upload, tried in the browser:** a file with a new mark, a changed mark, a mark that was the same, NaN, an unknown roll number and 120 of 100 gave "3 results saved: 2 new, 1 changed, 1 already had these marks", with 3 rows refused and the reason for each. A row that already has a result is refused with the old marks, unless "Update existing marks" is ticked.
- **Feedback:** 50 posts from one student count once. A comment with HTML in it is shown as text.
- **Browser, on a separate database:** all new pages at 1440, 820, 390 and 320 px, light and dark. No sideways scrolling, no console errors, no text below 4.5:1. Cancel on every new form changes nothing. A student gets 403 on the Admin pages, also by POST, and 405 for a POST to their own results.
- **Found by looking, and fixed:** yellow cells in the mark sheet (a class name that Bootstrap uses too), empty stars that looked chosen, and tables too wide at 320 px.
- **Demo data:** 336 results for semesters 1 and 2, 21 of them fails, and 35 feedback entries from 30 students (average 3.7). A comparison of every table before and after: only results, feedback and the migration record changed. The second run changed nothing.
- **Tests:** 732 passed (attendance 241, students, academics and accounts 115, core 74, fees 93, papers 97, results 97, feedback 15).

### Phase 6, three fixes

- **Units are balanced:** the generator makes up to 200 valid papers and keeps the one that leaves out the fewest chosen units and shares the marks most evenly. Over 200 papers, chosen units left out went from 49 to 0, and the biggest share of one unit from 74% to 30%.
- **Maths signs:** printed with a second font. The page was opened and looked at.
- **Delete a draft:** with a confirm step and an audit record. Its questions are free again. An approved paper can't be deleted, also not by a direct POST.

### Phase 6: question bank and question papers

- **First, a bug:** Cancel sent the form on the pay, terms, assign, structure, student and session pages. The tests failed first. In the browser, Cancel is now a link on all of them and sends nothing.
- **Built:** question bank with filters, coverage map, paper form in four steps with live totals, generator from `ARCHITECTURE.md` section 5, preview, regenerate, approval, PDF and the list of past papers. Extras E-7, E-8 and E-9.
- **Locked after approval:** the wording of a question was changed after approval, and the page and the PDF stayed the same (same SHA-256). Thirteen deliberate mistakes in the rules were each caught by a test.
- **PDFs opened and looked at:** 36 questions on 3 pages with CO and BL, and one without tags that has a question over 3 pages. This found two faults, both fixed with a test: the column names were printed twice when a section started a page, and a section heading could stay alone at the foot of a page.
- **Browser, on a separate database:** 9 pages at 1440, 1024, 820, 390 and 320 px, light and dark at 1440 and 390. No sideways scrolling and no console errors. Also without scripts, with reduced motion and with the keyboard. A student gets 403 on all of them. Lowest contrast on the coverage map 5.94:1.
- **Demo data:** 126 questions for CS301 and CS302, with one gap (CS301, unit 5, Hard). In a comparison before and after, only the questions and the migration record were new.
- **Tests:** 596 passed (attendance 241, students, academics and accounts 115, core 69, fees and papers 171).

### Phase 5: fees

- **Built:** course-wise fee structures, assigning to one student or a whole course and semester, concession, instalments, payments by Cash, UPI or Bank, receipt PDF, payment history, lists by status, the student's fee page with receipt download, and a fee section on the Admin's student page.
- **Money rules, tests first:** all amounts are `Decimal`. Six deliberate mistakes in `fees/services.py` were each caught by a test.
- **Two payments at the same moment:** tested with threads on a real SQLite file, up to ten at once. They stop exactly at the balance. With the transaction mode changed to `DEFERRED` all four tests fail, so they do prove it. A form sent from an old tab is refused as well.
- **A test that sometimes failed:** "database is locked" came from the test's own new file, when all threads switched it to WAL at once (76 errors in 600 threads, none once the file is in WAL). `db.sqlite3` is already in WAL. After the fix the tests passed 18 times in a row.
- **Receipts opened and looked at:** ₹1,25,000.00 and ₹1,00,000.50, a 78-letter name, a whole and a part instalment. A receipt keeps the numbers of its day, even if the concession changes later.
- **Browser, on a separate database:** 11 pages at 1440, 820, 390 and 320 px, light and dark at 1440 and 390. No sideways scrolling and no console errors. A student gets 403 on Admin fee pages and 404 on another student's receipt.
- **Demo data:** 12 structures, 120 fees, 72 instalments and 84 payments. A comparison before and after showed the same sessions, marks, consents, faces and users.
- **Tests:** 512 passed (attendance 241, students, academics and accounts 115, core 63, fees 93).

### Phase 4, closed: the two face limits

Both are **dataset tests, not camera tests**. The results are the owner's. Since Phase 9 `evaluate_class` can repeat the first one, but the AT&T photos are not on this laptop, so these numbers were never made by it. See the Phase 9 log.

| Test | At the lower limit | At the limit we use |
|---|---|---|
| Strangers against a registered class of 20 (AT&T faces, 30 random splits, 6,000 tries) | 0.45: 98 accepted | **0.50: none accepted**, and no registered person missed |
| Turned faces in the liveness check | 0.363: other people scored up to 0.39, so some passed | **0.45**: above every other person, and below the honest turns, which scored 0.60 or more |

- `FACE_MATCH_THRESHOLD` stays 0.50. `FACE_TURN_THRESHOLD` went from 0.363 to 0.45 in `.env`, `.env.example`, the docs and the tests.
- An older clone has to change its own `.env`.

### Phase 4, Part B

- Attendance Excel: upload, check, preview, confirm. The same student, subject and date twice in one file is refused with the other row number, and so is a mark that already exists. Uploading a saved file again refused all 32 rows.
- Daily view, subject view with a page for each class, percentages, the low attendance list, and the student's own pages. The Admin's student page shows the same percentages.
- "Classes needed" on the student's page, for each subject and overall. 20 of 32 gives 16. Checked against counting one class at a time for every case up to 40 classes at five limits.
- `seed_demo` adds 540 closed sessions with 3,600 marks. 12 of the 60 students are below 75%. A second run adds nothing. In the real database every older row and every face file was compared before and after: unchanged.
- `calibrate_faces` on the 2 registered faces, 5 samples each: different people score 0.262 at most. The same person looking straight scores 0.363 to 0.888, and 2 of those 6 pairs are below 0.50. The live check compares with all five samples and takes the best, so one weak sample matters less there.
- `evaluate_faces` on the public LFW photos (243.6 MB, kept outside the project): 7,701 photos, a face found in all of them, 3,000 pairs of the same person and 3,000 of different people.

| Match limit | Wrong matches | Missed matches |
|---|---|---|
| 0.363 (OpenCV's value) | 0.10% | 1.47% |
| 0.40 | 0.03% | 2.43% |
| 0.45 | 0.00% | 4.33% |
| **0.50 (ours)** | **0.00%** | **7.67%** |

- LFW alone makes 0.45 look safe: it misses fewer people, with still no wrong match in 3,000 pairs. The class test above shows it isn't. LFW compares two photos of mostly public figures, while attendance compares a face with a whole class, so wrong matches will be more common than in this table.
- The progress steps of the registration page are all shown as done once a face is registered.
- `pytest -q`, run in four parts: 85, 156, 108 and 57 passed, 406 in total.
- Playwright with the demo data, 8 Admin pages and 2 student pages at 1440 and 390 px, most also at 320 and 820 px, in both themes: no sideways scroll and no console errors.


### Phase 4, camera test

| Test | Result |
|---|---|
| Person A, own laptop camera, glasses on | Match 0.71, turn match 0.60. Passed with no refused checks |
| Person A again in the same session | "Already marked" works |
| A photo on a phone screen | Refused |
| Group mode, Person A and Person B registered in the same class | Both recognised and marked |
| Person B registered in another class | Not recognised and not marked, which is correct |
| Photo trick: a photo of Person B was shown, then Person A turned their own head | Person B was not marked. Person A was marked as themselves, which is correct |

- The limits during this test: match 0.50, margin 0.05, turn match 0.363, head turn 0.25. The turn match is 0.45 since then.
- The last three were done on 24 December 2026, with the turn match at 0.45. FACE-6, FACE-9 and E-1 are closed by them.
- Two people are too few to say how often people are mixed up. For that, see the dataset tests.
- **Found by the second test, and fixed:** a person from another class was refused without a reason, so it looked broken. The camera page now names the class and how many of its students have a registered face, with their names in a list that opens. Start session shows the same count, with a warning when it is 0. Under "Not recognised" it says that the person may be in another class or not registered. Faces are still compared with this class only, and nobody is told who a stranger looks like.

### Phase 4, liveness fix before the camera test

- The gap: a photo of one student locked, another person turned their own head, and the photo came back. It was marked present. The new tests showed this first, in 8 variants.
- Now the turned face has to match the locked student's own left and right samples, by `FACE_TURN_THRESHOLD` in `.env` (0.363 to start). A new clone needs this line, or the app doesn't start.
- The check also fails when a nearly straight face isn't the locked student for 2 frames, or when a face clearly matches someone else. It starts again when the face disappears or jumps, even for one frame.
- With `DEMO_MODE` on, the Recognised list shows the turn match beside the normal match. It is in memory only.
- Also in demo mode, "Refused checks" lists each failed check with the reason and its best turn match, or "no turn match" when the head was never fully turned. In memory only.
- The name label moved above the face. It covered the turn arrow at 320, 390, 820 and 1440 px, and covers it at none of them now.
- `pytest -q`, run in three parts: 163, 68 and 88 passed, 319 in total, 43 of them new.
- Browser, with drawn faces and the real models: the trick was refused 6 of 6 times, and the honest student passed. The turn limit was raised to 0.80 there, because drawn people reach 0.77 against each other. So 0.363 is **not proven** on real people yet.

### Phase 4, Part A

- Consent page first: without a recorded consent there is no camera on the page, and the server refuses pictures. Withdrawing deletes the face data at once.
- Registration takes five good samples (straight, left, right, straight, straight) and warns when the face looks like another student. Only the 128 numbers per sample are saved, encrypted. No picture is written to disk or to the log.
- Live attendance: one by one with a random head turn, or group mode, which says that liveness is not checked. Recognised and unrecognised lists, marking by hand, closing a session, and correcting a mark with a reason that goes to the audit log.
- Messages for: camera blocked, no camera, camera in use, camera unplugged, insecure address, too dark, too far, blurry, more than one face, face not recognised, server not reachable.
- Found and fixed in the browser: closing a session while a picture was on its way lost the "Session closed" message.
- `pytest -q`, run in three parts: 120, 68 and 88 passed, 276 in total.
- Playwright with drawn faces and a pretend camera, at 1440, 820, 390 and 320 px, in both themes and with reduced motion: no sideways scroll and no console errors. About 6 pictures a second. The match limit was raised to 0.90 for these runs, because drawn faces look alike.
- **Not tested, needs a real camera and real people:** how well it recognises people, wrong matches, glasses, dim light, the head turn of a live person, a photo on a phone screen, and the messages of a camera that is really blocked or in use on this laptop.

### Phase 3, three fixes before Phase 4

- Student import: a roll number that Excel shows as 0046 but stores as the number 46 is refused, with the advice to format the column as Text. The rows to fix keep the zeros. `ExcelImport.code_columns` names the columns this applies to.
- On phones the search box stays in sight, and the other filters open from a "Filters" button that shows how many are in use. `{% filter_bar form %}` now takes the form.
- Deactivating a student deletes their sessions, so activating them again doesn't bring an old login back.
- `pytest -q`: 156 passed, 11 of them new. Filters checked in the browser at 320, 390 and 1440 px.

### Phase 3

- Departments, courses and subjects: add, view, edit, deactivate. Subjects are filtered by course and semester.
- Students: add, search by name, roll number or course, filter, view, edit, activate, deactivate, reset password. Students see their profile and can change only mobile and email.
- Excel import: upload, check, preview, confirm, save. Nothing is saved before the confirm step, and the file is checked again then. The rows with a mistake can be downloaded with the reasons beside them.
- `seed_demo` adds 60 made-up students, 20 in each course, and prints one login per course once.
- Fixed a Phase 2 fault: page numbers under long tables always centred on page 1.
- `pytest -q`: 145 passed, 96 of them new.
- Eight files saved by Excel itself were uploaded in the browser: good, missing column, duplicate roll number, unknown course, bad email, empty cell, roll number 0012, and one with everything. Each bad row showed its reason and was not saved, and 0012 stayed 0012. The template also keeps 0012 when it is typed in Excel.
- Playwright at 1440 and 390 px in both themes, and most pages also at 320, 768 and 1024 px. Fixed on the way: the mistakes table was too wide on phones, and the one-time password page ran off the right edge there. Text contrast measured on the pages in all four combinations: all pass.
- Password reset checked with two browsers: the open session ended, the lockout was cleared, the student had to choose a new password, and the Back button didn't show the password again.

### Phase 2, changes after the look was approved

- Login page: a drawn class of eight students that the brackets mark present one by one. SVG with Web Animations, no library. It starts from the still picture, stops off screen, has a pause button, stays still with reduced motion and is hidden below 992 px. The form sits on the surface colour.
- Own short wording on login and change password (`accounts/forms.py`, `accounts/validators.py`). Weak-password errors now show under the new password, not under the repeat field, and the password can't be close to the person's name.
- Design review of login, style guide, page layout and error pages. Fixed: after a wrong login the cursor goes to the password, saved logins keep our field colours, select arrows and ticks follow the nearest theme, no stray scrollbar in tables, text selection uses the brand colour.
- `pytest -q`: 49 passed, 13 of them new.
- Playwright at 1440 and 390 px in both themes, login also at 320, 768, 992, 1024, 1280, 1366 and 1920 px. No sideways scroll and no console errors. Drawing measured at 60 frames per second.

### Phase 2

- `static/css/tokens.css` holds every colour, for both themes, and maps them onto Bootstrap. No other CSS file has a hex code.
- Contrast calculated for 88 pairs, including the hover and pressed shades: all pass (4.5 for text, 3 for outlines).
- Shell with sidebar, top bar and phone menu, 12 shared components, login page, style guide, theme switch, and own 403, 404, 500 and expired-form pages.
- `pytest -q`: 36 passed, 8 of them new.
- Playwright at 1440 and 390 px in both themes: login, wrong login, dashboard, phone menu, change password, account menu, 403 and style guide. No sideways scroll, also none at 320 px for login and style guide. The only console messages were the 403 and 404 pages opened on purpose.
- Also checked in the browser: the theme is set before the first paint and kept after a reload, System follows the computer, login and logout by keyboard only, Escape closes a modal, and no bracket movement with reduced motion.
- Last30days gave nothing usable: Reddit blocked it, and Hacker News returned unrelated political news.

### Phase 1

- 20 required and added tables, one initial migration per app, custom `User` model first.
- `pytest -q`: 28 passed. Covers TESTING 1, 3, 4, 5, 43, 44 and 45, the audit log, the seed command and the main database constraints.
- Checked in a real browser for both roles: first login forces a new password, each role lands on its own page, the other role's area gives 403, logout works.
- Every page needs a login unless it opts out (`LoginRequiredMiddleware`), so a forgotten role check can't expose a page to visitors.
- `seed_demo` first part: 7 grade rules, 3 departments, 3 courses, 36 subjects. Running it twice adds nothing.
- `run.bat`: tested by a real launch from another folder, with a missing `.venv`, with a failing migration, and with port 8000 already in use.

### Phase 0

- Python 3.12.10, Django 5.2.20, OpenCV 4.14.0. Exact versions are in `requirements.txt`.
- `download_models`: both SHA-256 values match, and OpenCV loads both models.
- `runserver`: Django's welcome page returns 200, and so does every file in `static/`.
- Noto Sans Regular and Bold both contain the rupee sign.
- `pytest -q`: 3 passed (right hash kept, wrong hash deleted, failed download leaves nothing).
- Front-end versions: Bootstrap 5.3.9, Bootstrap Icons 1.13.2, Chart.js 4.6.3, GSAP 3.15.1.
- `django-axes` is installed but not switched on. That is part of the Phase 1 login work.
- Tools: SlopScan is not installed. "Interface Skills" is covered by `better-interface` and related skills.

## Requirements

Tick an ID only after seeing it work. The number in brackets is the phase.

### Authentication

- [x] **AUTH-1** Admin Login (username, password). (1)
- [x] **AUTH-2** Admin Dashboard. (8)
- [x] **AUTH-3** Change Password. (1)
- [x] **AUTH-4** Logout. (1)

### Department, Course and Subject Management

- [x] **ACAD-1** Add / View / Update / Deactivate Department. (3)
- [x] **ACAD-2** Add / View / Update Course. (3)
- [x] **ACAD-3** Add / View / Update Subject. (3)
- [x] **ACAD-4** Assign Subjects to Courses and Semesters. (3)

### Student Management

- [x] **STU-1** Add Student. (3)
- [x] **STU-2** Upload Students through Excel. (3)
- [x] **STU-3** Validate Excel Records. (3)
- [x] **STU-4** View Registered Students. (3)
- [x] **STU-5** Search Students by Name, Roll Number or Course. (3)
- [x] **STU-6** View / Update Student Details. (3)
- [x] **STU-7** Activate / Deactivate Student. (3)

### Face Recognition Attendance Management

- [x] **FACE-1** Register Student Face using Camera. (4)
- [x] **FACE-2** Extract and Save Face Embeddings. (4)
- [x] **FACE-3** View Registered Student Faces. (4)
- [x] **FACE-4** Start Attendance Session by Subject and Section. (4)
- [x] **FACE-5** Capture Student Faces using Camera. (4)
- [x] **FACE-6** Recognize Registered Students. (4)
- [x] **FACE-7** Mark Attendance Automatically. (4)
- [x] **FACE-8** Prevent Duplicate Attendance in the Same Session. (4)
- [x] **FACE-9** View Recognized and Unrecognized Faces. (4)
- [x] **FACE-10** Manually Correct Attendance when Required. (4)
- [x] **FACE-11** Upload Existing Attendance through Excel. (4)
- [x] **FACE-12** View Daily and Subject-wise Attendance. (4)
- [x] **FACE-13** Calculate Attendance Percentage. (4)
- [x] **FACE-14** View Students with Low Attendance. (4)
- [x] **FACE-15** Generate Attendance Reports. (8)

### Fee Management

- [x] **FEE-1** Add / Update Course-wise Fee Structure. (5)
- [x] **FEE-2** Assign Fee Structure to Students. (5)
- [x] **FEE-3** View Student Fee Details. (5)
- [x] **FEE-4** Apply Fee Concession when Required. (5)
- [x] **FEE-5** Record Fee Payments. (5)
- [x] **FEE-6** Support Partial / Installment Payments. (5)
- [x] **FEE-7** View Payment History. (5)
- [x] **FEE-8** Automatically Calculate Pending Fees. (5)
- [x] **FEE-9** Generate Payment Receipt (PDF). (5)
- [x] **FEE-10** View Paid / Partially Paid / Pending Fees. (5)
- [x] **FEE-11** Generate Fee Collection and Pending Fee Reports. (8)

### Question Bank Management

- [x] **QB-1** Add Questions for Subjects. (6)
- [x] **QB-2** Specify Unit Number. (6)
- [x] **QB-3** Specify Question Type (Short / Long). (6)
- [x] **QB-4** Specify Difficulty (Easy / Medium / Hard). (6)
- [x] **QB-5** Specify Marks. (6)
- [x] **QB-6** View / Search Questions. (6)
- [x] **QB-7** Update / Delete Questions. (6)
- [x] **QB-8** Activate / Deactivate Questions. (6)

### Dynamic Question Paper Generation

- [x] **QP-1** Select Course, Semester and Subject. (6)
- [x] **QP-2** Enter Examination Name and Duration. (6)
- [x] **QP-3** Configure Total Marks. (6)
- [x] **QP-4** Configure Number of Questions and Marks per Section. (6)
- [x] **QP-5** Select Required Syllabus Units. (6)
- [x] **QP-6** Configure Difficulty Distribution. (6)
- [x] **QP-7** Generate Questions Randomly from Question Bank. (6)
- [x] **QP-8** Prevent Duplicate Questions in the Same Paper. (6)
- [x] **QP-9** Validate Total Marks and Question Availability. (6)
- [x] **QP-10** Preview Generated Question Paper. (6)
- [x] **QP-11** Regenerate Question Paper if Required. (6)
- [x] **QP-12** Approve Generated Question Paper. (6)
- [x] **QP-13** Download Question Paper as PDF. (6)
- [x] **QP-14** View Previously Generated Papers. (6)

### Examination Result Management

- [x] **RES-1** Upload Student Marks through Excel. (7)
- [x] **RES-2** Validate Student Roll Numbers and Subjects. (7)
- [x] **RES-3** View / Update Examination Marks. (7)
- [x] **RES-4** Calculate Internal + External Marks. (7)
- [x] **RES-5** Calculate Total Marks. (7)
- [x] **RES-6** Assign Grades Based on Configured Rules. (7)
- [x] **RES-7** Calculate Earned Academic Credits. (7)
- [x] **RES-8** Determine Pass / Fail Status. (7)
- [x] **RES-9** View Student-wise and Semester-wise Results. (7)
- [x] **RES-10** Generate Examination Reports. (8)

### Feedback Management

- [x] **FB-1** View Student Ratings. (7)
- [x] **FB-2** View Feedback Comments. (7)
- [x] **FB-3** View Average College Rating. (7)

### Dashboard and Reports

- [x] **DASH-1** Total Students. (8)
- [x] **DASH-2** Total Departments and Courses. (8)
- [x] **DASH-3** Daily Attendance Summary. (8)
- [x] **DASH-4** Low Attendance Students. (8)
- [x] **DASH-5** Total Fee Collection. (8)
- [x] **DASH-6** Pending Fee Amount. (8)
- [x] **DASH-7** Pass / Fail Statistics. (8)
- [x] **DASH-8** Generated Question Paper Count. (8)
- [x] **DASH-9** Average College Rating. (8)

### Authentication and Profile

- [x] **S-PRO-1** Login using Credentials Created by Admin. (1)
- [x] **S-PRO-2** View Student Dashboard. (8)
- [x] **S-PRO-3** View Personal and Academic Profile. (3)
- [x] **S-PRO-4** Update Permitted Contact Details. (3)
- [x] **S-PRO-5** Change Password. (1)
- [x] **S-PRO-6** Logout. (1)

### Attendance

- [x] **S-ATT-1** View Face Registration Status. (4)
- [x] **S-ATT-2** View Daily Attendance. (4)
- [x] **S-ATT-3** View Subject-wise Attendance. (4)
- [x] **S-ATT-4** View Overall Attendance Percentage. (4)
- [x] **S-ATT-5** View Attendance Shortage. (4)

### Fee Details

- [x] **S-FEE-1** View Assigned Fee Structure. (5)
- [x] **S-FEE-2** View Total Fees. (5)
- [x] **S-FEE-3** View Total Paid Amount. (5)
- [x] **S-FEE-4** View Pending Fee Balance. (5)
- [x] **S-FEE-5** View Installment Due Dates. (5)
- [x] **S-FEE-6** View Payment History. (5)
- [x] **S-FEE-7** Download Fee Payment Receipts. (5)

### Examination Results

- [x] **S-RES-1** View Internal Marks. (7)
- [x] **S-RES-2** View External Marks. (7)
- [x] **S-RES-3** View Total Marks. (7)
- [x] **S-RES-4** View Subject-wise Grades. (7)
- [x] **S-RES-5** View Earned Credits. (7)
- [x] **S-RES-6** View Pass / Fail Status. (7)
- [x] **S-RES-7** View Semester-wise Results. (7)

### College Ratings and Feedback

- [x] **S-FB-1** Submit College Rating (1–5 Stars). (7)
- [x] **S-FB-2** Submit Feedback Comments. (7)
- [x] **S-FB-3** View Own Submitted Feedback. (7)

### Face Recognition Attendance

- [x] **R-FACE-1** Admin registers the student's face. (4)
- [x] **R-FACE-2** System extracts and stores facial embeddings securely. (4)
- [x] **R-FACE-3** Admin starts a subject-wise attendance session. (4)
- [x] **R-FACE-4** Camera captures student faces. (4)
- [x] **R-FACE-5** Face recognition model compares detected faces with registered embeddings. (4)
- [x] **R-FACE-6** Successful matches are marked Present. (4)
- [x] **R-FACE-7** Duplicate attendance is prevented for the same session. (4)
- [x] **R-FACE-8** Unrecognized students use the manual verification process. (4)
- [x] **R-FACE-9** Attendance percentage is calculated automatically. (4)

### Fee Calculation

- [x] **R-FEE-1** Allow multiple payments against student fees. (5)
- [x] **R-FEE-2** Do not accept a payment exceeding the outstanding balance. (5)
- [x] **R-FEE-3** Generate a unique receipt number for each payment. (5)
- [x] **R-FEE-4** Automatically update fee payment status. (5)
- [x] **R-FEE-5** Identify overdue accounts using due dates. (5)

### Dynamic Question Paper Generation

- [x] **R-QP-1** Admin selects the subject and examination pattern. (6)
- [x] **R-QP-2** System retrieves eligible questions from the question bank. (6)
- [x] **R-QP-3** Questions are filtered by unit, type, difficulty and marks. (6)
- [x] **R-QP-4** The randomized algorithm selects questions without duplication. (6)
- [x] **R-QP-5** System validates question count, marks and configured distribution. (6)
- [x] **R-QP-6** Admin previews and approves the paper. (6)
- [x] **R-QP-7** Approved paper is exported as PDF. (6)

### Examination Grade Calculation

- [x] **R-GRD-1** Calculate Total Marks = Internal Marks + External Marks. (7)
- [x] **R-GRD-2** Determine Pass / Fail using configured pass criteria. (7)
- [x] **R-GRD-3** Assign grades based on the institution's grading rules. (7)
- [x] **R-GRD-4** Award academic credits for successfully passed subjects. (7)
- [x] **R-GRD-5** Show subject-wise results in the Student Dashboard. (7)

### Access and Security Rules

- [x] **R-SEC-1** Admin can manage academic, fee, attendance and examination records. (1, 4, 10)
- [x] **R-SEC-2** Students can view only their own records. (1, 4, 10)
- [x] **R-SEC-3** Students cannot modify attendance, fee payments or examination marks. (1, 4, 10)
- [x] **R-SEC-4** Only authorized Admin users can start recognition sessions or generate question papers. (1, 4, 10)
- [x] **R-SEC-5** Protect facial embeddings and restrict biometric access. (1, 4, 10)
- [x] **R-SEC-6** Obtain consent for facial enrollment and provide a non-biometric attendance alternative. (1, 4, 10)
- [x] **R-SEC-7** Use secure password hashing, input validation and role-based permissions. (1, 4, 10)
- [x] **R-SEC-8** Maintain basic audit records for manual attendance corrections and important administrative changes. (1, 4, 10)
- [x] **X-1** Create the Admin with `createsuperuser`. No hardcoded password (1)
- [x] **X-2** Record Cash, UPI and Bank payments by hand. No payment gateway (5)
- [x] **X-3** Use a rule-based random algorithm for papers, not a trained model (6)
- [x] **X-4** Show an error message when the question bank has too few matching questions (6)
- [x] **X-5** Basic charts with Chart.js (8)

### Excel uploads

- [x] **XL-1** Student details: Roll Number, Name, Email, Department, Course, Semester, Section (3)
- [x] **XL-2** Attendance: Roll Number, Subject Code, Date, Attendance Status (4)
- [x] **XL-3** Examination results: Roll Number, Subject Code, Semester, Internal Marks, External Marks (7)
- [x] **XL-4** All types: Check required columns, student identifiers, duplicate records, and valid marks or attendance values before importing (3, 4, 7)

### Extras

- [x] **E-1** Liveness check (random head turn) (4)
- [x] **E-2** How it works page (9)
- [x] **E-3** Guided demo tour (9)
- [x] **E-4** Dark mode (2)
- [x] **E-5** Face accuracy report: wrong matches against missed matches on a public dataset, and why our threshold was chosen (4)
- [x] **E-6** "Classes needed" calculator: how many classes in a row bring a student back to the limit (4)
- [x] **E-7** Course outcome (CO) and Bloom's level on each question, printed on the paper (6)
- [x] **E-8** Skip questions used in recent approved papers (6)
- [x] **E-9** Question bank coverage map: unit by difficulty (6)
