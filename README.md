# Rollwise

Rollwise is a web app for a college office. It takes attendance with a camera, keeps track of fees and makes question papers from a question bank. The office logs in as Admin and manages everything. Each student has a login too, and sees only their own records.

It is built with Django and runs on one Windows computer, without a cloud service or a paid API.

[Preview](#preview) · [Video](#video) · [Features](#features) · [Run it on Windows](#run-it-on-windows) · [Get a login](#get-a-login) · [Face attendance](#how-face-attendance-works) · [Question papers](#how-a-question-paper-is-made) · [Architecture](#architecture) · [Tests](#run-the-tests) · [Face accuracy](#face-accuracy) · [Privacy](#privacy) · [Limits](#known-limits) · [Credits](#credits-and-licences)

## Preview

Every name, mark and amount in these pictures is made up. The face is a drawing.

The Admin's dashboard, light and dark:

<img src="docs/screenshots/admin-dashboard-light.webp" alt="Admin dashboard in the light theme, with cards for today's attendance, fees, low attendance, pass and fail, and the average rating" width="49%"> <img src="docs/screenshots/admin-dashboard-dark.webp" alt="The same dashboard in the dark theme" width="49%">

The "How it works" page, which goes through face attendance step by step:

<img src="docs/screenshots/how-it-works-face.webp" alt="A drawn face next to four example match scores and the limit of 0.50, with the ten steps of face attendance listed on the right">

The student's dashboard, and the attendance page at phone size:

<img src="docs/screenshots/student-dashboard.webp" alt="Student dashboard with attendance, the next fee and the latest results" width="72%"> <img src="docs/screenshots/student-phone.webp" alt="The student's attendance page at phone size" width="24%">

A question paper and a fee receipt, both PDF files:

<img src="docs/screenshots/question-paper.webp" alt="First page of a question paper for Data Structures with two sections, marks, course outcomes and Bloom's levels" width="48%"> <img src="docs/screenshots/fee-receipt.webp" alt="Fee receipt with the amount received, the total fee, the concession and what is still pending" width="48%">

A mark sheet and the fee collection report:

<img src="docs/screenshots/results.webp" alt="Mark sheet of one course and semester with failed subjects in red" width="49%"> <img src="docs/screenshots/fee-report.webp" alt="Fee collection report with totals, filters and buttons for Excel and PDF" width="49%">

## Video

A full walkthrough of the code and the app: [watch the video on Google Drive](https://drive.google.com/file/d/13grfU6sYj6zkzJBr0Xih-wrCWtitkQNh/view?usp=sharing)

## Features

### For the Admin

- Departments, courses, subjects and students. Students can be added one by one or from an Excel file.
- Attendance with the camera, by hand or from an Excel file. There are daily and subject views, and a list of students below the limit (75%, set in `.env`).
- Fees for each course and semester, with concessions, instalments and overdue amounts. The Admin records payments made by cash, UPI or bank, and each one gets a PDF receipt.
- A question bank, a map that shows which units have too few questions, and question papers as PDF.
- Exam results from an Excel file, with totals, grades, credits and pass or fail. The grade rules can be changed.
- Feedback and ratings from students.
- Reports for attendance, fee collection, pending fees and exam results, on screen, as Excel and as PDF.
- An audit log of important changes, such as a corrected mark or a payment.
- A guided tour through the app, and a "How it works" page with animations.

### For the student

- Attendance for each day and subject, and how many classes in a row are needed to get back to the limit.
- Fees, due dates, payments and receipts.
- Results for each semester, with grades and credits.
- A star rating and comments for the college.
- A profile page. Students can change their own mobile number and email there.

## Run it on Windows

You need 64-bit Windows 10 or 11 and an internet connection for the setup. A camera is needed only for face attendance.

### 1. Install Python 3.12

Open the [Python 3.12.10 page](https://www.python.org/downloads/release/python-31210/), scroll down to "Files" and download "Windows installer (64-bit)", about 26 MB. Run it and choose "Install Now".

You can keep other Python versions. The setup looks for 3.12.

### 2. Download Rollwise

Download [the ZIP file](https://github.com/Krishna141414/rollwise/archive/refs/heads/main.zip), about 3 MB. Right-click it, choose "Extract All" and open the new `rollwise-main` folder until you see `setup.bat`. The setup doesn't work from inside the ZIP file.

If you use Git, this does the same:

```
git clone https://github.com/Krishna141414/rollwise.git
```

### 3. Run setup.bat

Double-click `setup.bat`. Depending on your settings, Windows may show the name without `.bat`.

Windows may warn you, because the file came from the internet and has no paid signature:

- "Open File - Security Warning": choose "Run".
- "Windows protected your PC": choose "More info", then "Run anyway".
- No button to run it: delete the extracted folder. Right-click the ZIP file, choose "Properties", tick "Unblock", choose "OK" and extract it again.

You can read both `.bat` files in Notepad before you run them.

A black window opens and shows seven steps:

| Step | What happens |
|---|---|
| 1 | Looks for Python 3.12 |
| 2 | Creates the `.venv` folder, so nothing is installed outside this folder |
| 3 | Downloads and installs the packages, about 85 MB. Nothing moves on the screen during this step |
| 4 | Creates `.env`, the settings file, with new random keys |
| 5 | Downloads the two face models, 37 MB, and checks that they are the right files |
| 6 | Creates an empty database |
| 7 | Asks for your Admin login, then offers the demo data |

Steps 1 to 6 take two minutes on a fast connection and about six on a slower one. The demo data in step 7 takes one to three minutes more, and the window is quiet for part of that time. [Get a login](#get-a-login) explains the questions in step 7.

At the end it says "Setup is done. Start the app with run.bat." If you added the demo data, scroll up and write down the student logins now, because they are not shown again. Then press any key to close the window.

If it stops early, the reason is on the screen. Fix it and run `setup.bat` again. It never overwrites an existing `.env` or database.

### 4. Run run.bat

Double-click `run.bat`. The browser opens the login page at <http://localhost:8000>. Keep the black window open while you use the app, and close it to stop.

Log in with the Admin username and password from step 7 of the setup.

If the window says "Port 8000 is already in use", the app may be running in another window. Open <http://localhost:8000> to see, or close the other program and run `run.bat` again.

## Get a login

No password comes with Rollwise. You choose the Admin's password yourself, and each student gets a random one.

### Admin

In step 7, `setup.bat` asks for a username, a name, an email address and a password. You type the password twice, and it stays invisible while you type. It needs at least 8 characters with a letter in it, and it can't be close to your name.

### Student

After that, `setup.bat` asks about the demo data: "Add it? Type y for yes, or press Enter for no:". Type `y` and press Enter. This runs the command `seed_demo`, which adds:

- 3 departments, 3 courses, 36 subjects and 60 made-up students
- 540 classes with attendance, 120 fees with 84 payments, 126 questions, 336 results and 35 feedback entries

In the middle of its output it prints one student login for each course, with a roll number and a random password on each line. **Write them down before you press any key.** The window closes then, and the passwords are not shown again.

To log in as a student, type the roll number as the username. The app asks for a new password at the first login.

To log in as both at the same time, use a private window of the browser for the student.

If you lose a student's password, log in as Admin, open "Students", choose the student and select "Reset password". The new temporary password is shown once.

If you said no to the demo data and want it later, close `run.bat`, open the project folder in File Explorer, type `cmd` in the address bar, press Enter and run:

```
.venv\Scripts\python.exe manage.py seed_demo
```

## How face attendance works

Registering a face, once for each student:

1. The Admin records that the student agrees. Without this the camera page doesn't open for them.
2. The camera takes five samples: straight, left, right, straight and straight.
3. Two ready-made models read each sample. YuNet finds the face, and SFace turns it into 128 numbers. The numbers are encrypted and saved. The picture is not.

Taking attendance:

1. The Admin starts a session for a subject and section.
2. The student looks at the camera. Their 128 numbers are compared with the registered students of this class only. The best score has to reach 0.50 and be 0.05 ahead of the next student, in three pictures in a row.
3. The screen asks for a head turn, left or right at random. The turned face has to match the same student.
4. The student looks back at the camera and is marked present, once per session.
5. When the Admin closes the session, everyone without a mark becomes absent. The Admin can correct a mark, with a reason.

There is also a group mode for several students at once. It skips the head turn.

Rollwise doesn't train a model of its own.

## How a question paper is made

Papers are rule-based and random. No AI writes or chooses the questions. They all come from the question bank that the Admin filled.

1. The Admin picks a subject and sets the exam name, the sections, the marks, the units and the share of easy, medium and hard questions.
2. The app takes the active questions of those units. It can leave out questions from recent approved papers.
3. It checks that the marks add up and that the bank has enough questions. If not, it says what is missing.
4. It picks at random, without repeating a question. It makes 200 valid papers and keeps the one that shares the marks best between the units.
5. The Admin looks at the draft, makes a new one if needed, and approves it.
6. An approved paper is locked and becomes a PDF. Later changes to a question don't reach it.

## Architecture

<img src="docs/architecture.webp" alt="The browsers of the Admin and the student talk to the views of one Django project. The views check the login, the role and the input, and call the services, where the rules are. The services use the face engine and the PDF and Excel tools, and save to the SQLite database and a private folder.">

Rollwise is one Django project that sends finished HTML pages. The camera page also sends small pictures while it is open and gets short JSON answers. Every rule about money, marks, attendance and papers is in a `services.py` file, so the pages, the Excel uploads and the demo data all follow the same rules.

### Tech stack

| Part | Used for it |
|---|---|
| Pages | HTML, CSS, JavaScript, Bootstrap 5.3, Bootstrap Icons |
| Charts and animation | Chart.js, GSAP |
| Server | Python 3.12, Django 5.2 LTS |
| Database | SQLite |
| Faces | OpenCV with the YuNet and SFace models |
| Excel | Pandas, OpenPyXL |
| PDF | ReportLab |
| Login | Django authentication, django-axes against password guessing |

### Folder structure

```
rollwise/
  setup.bat, run.bat   first setup, and starting the app
  config/              settings and the main list of addresses
  accounts/            users, login, roles
  academics/           departments, courses, subjects
  students/            student records
  attendance/          consent, faces, sessions, percentages
  fees/                fee structures, payments, receipts
  papers/              question bank, paper generator, paper PDF
  results/             marks, grade rules
  feedback/            ratings and comments
  core/                dashboards, reports, audit log, Excel and PDF helpers, tour
  templates/           HTML pages
  static/              CSS, JavaScript, fonts, libraries
  docs/                evaluation numbers, screenshots, progress log
  private/             made by the setup: face models, encrypted faces, PDFs (not in Git)
```

## Run the tests

Run `setup.bat` first. Then open the project folder in File Explorer, type `cmd` in the address bar, press Enter and run these two lines:

```
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

The tests use their own temporary database, so your data stays as it is.

## Face accuracy

Both tests ran on public photos from Labeled Faces in the Wild (LFW), with the same models and the limit of 0.50 that the app uses.

| Test | Wrong | Missed |
|---|---|---|
| Two photos compared, 3,000 pairs of the same person and 3,000 of different people | 0.00% of different people were taken for the same person | 7.67% of the same people were not recognised |
| A class of 20 registered people | 14 of 6,000 tries by strangers were accepted | 24 of 3,000 tries by registered people were missed |

A stranger can still be accepted now and then, so somebody should watch the screen. LFW has mostly photos of well-known people. Students in front of a laptop camera may give other numbers.

All numbers are in [docs/evaluation](docs/evaluation): [face_accuracy.json](docs/evaluation/face_accuracy.json) for the pairs and [class_test.json](docs/evaluation/class_test.json) for the class. The page "How it works" shows them as a chart.

## Privacy

- A face can only be registered after the student's consent is recorded.
- No photo is saved. Camera pictures stay in memory and are thrown away after the check.
- The face numbers are encrypted. The key is `FACE_KEY` in `.env`. Without it nobody can read them, and if it is lost, every student has to register again. Keep a copy of `.env` in a safe place.
- A student can withdraw consent at any time. The face data is deleted at once, and past attendance stays.
- A student who says no is marked by hand, and this counts the same.
- Students can open only their own records. The server checks this for every page.

`.env`, the database and the `private` folder are not in Git. Don't upload or share them.

## Known limits

- The head turn stops a photo held in front of the camera. It does not stop a video of the student turning their head, or a good mask. The Admin still has to look at who is standing there.
- Group mode has no head turn, so a photo could be marked there.
- Names of students, departments, courses and subjects must be in English letters (accents are fine). The PDF font can't print Hindi and other Indian scripts correctly.
- It is made for one computer and opens at `localhost`. Browsers block the camera on other addresses that have no HTTPS.
- Payments are only recorded. Rollwise can't collect money.
- A recorded payment can't be changed or cancelled.

## Credits and licences

Each licence text is next to its files, except for the face models, which the setup downloads.

| Part | By | Licence |
|---|---|---|
| [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), finds faces | Shiqi Yu, OpenCV Zoo | [MIT](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE) |
| [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface), compares faces | Yaoyao Zhong, OpenCV Zoo | [Apache 2.0](https://github.com/opencv/opencv_zoo/blob/main/models/face_recognition_sface/LICENSE) |
| [Bootstrap](https://getbootstrap.com) | The Bootstrap Authors | [MIT](static/vendor/bootstrap/LICENSE) |
| [Bootstrap Icons](https://icons.getbootstrap.com) | The Bootstrap Authors | [MIT](static/vendor/bootstrap-icons/LICENSE) |
| [Chart.js](https://www.chartjs.org) | Chart.js Contributors | [MIT](static/vendor/chartjs/LICENSE.md) |
| [GSAP](https://gsap.com) | GreenSock, Webflow | [Standard "no charge" licence](https://gsap.com/standard-license), with [our note](static/vendor/gsap/LICENSE.md) |
| [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) | The Bricolage Grotesque Project Authors | [SIL OFL 1.1](static/vendor/fonts/bricolage-grotesque/LICENSE) |
| [Figtree](https://github.com/erikdkennedy/figtree) | The Figtree Project Authors | [SIL OFL 1.1](static/vendor/fonts/figtree/LICENSE) |
| [Noto Sans](https://github.com/notofonts/latin-greek-cyrillic) in the PDFs | The Noto Project Authors | [SIL OFL 1.1](static/fonts-pdf/LICENSE_FONT) |
| [Noto Sans Math](https://github.com/notofonts/math) in the PDFs | The Noto Project Authors | [SIL OFL 1.1](static/fonts-pdf/LICENSE_FONT_MATH) |

The Python packages in `requirements.txt` are downloaded from PyPI and have their own licences.

The accuracy tests used [Labeled Faces in the Wild](https://www.kaggle.com/datasets/jessicali9530/lfw-dataset), a dataset by Gary B. Huang, Manu Ramesh, Tamara Berg and Erik Learned-Miller of the University of Massachusetts, Amherst. None of its photos are in this project.
