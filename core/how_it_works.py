"""What the How it works pages show. Limits, counts and the example paper come from the real code, and nothing is saved."""
import datetime
import json
import random
from collections import Counter
from dataclasses import dataclass, field

from django.conf import settings
from django.db.models import Count, Q

from academics.models import Subject
from attendance.enrolment import POSES, SAME_PERSON
from attendance.face_store import NUMBERS_PER_FACE
from attendance.live import FAILED, FAILURES_BEFORE_HELP
from attendance.liveness import FRAMES_TO_LOCK, SECONDS_PER_STEP
from papers.models import Question, QuestionPaper
from papers.paper_generator import TRIES, PatternError, difficulty_targets, generate
from papers.services import APPROVED, PaperError, pick_questions, questions_to_pick_from

EVALUATION = settings.BASE_DIR / "docs" / "evaluation"


@dataclass(frozen=True)
class Source:
    """The code behind a step. A test checks that it exists, so the page can't go out of date."""

    path: str
    name: str
    calls: str = ""  # the part of the function that this step is about

    @property
    def label(self) -> str:
        is_class = self.name[0].isupper() and "." not in self.name
        return self.name if is_class else f"{self.name}()"


@dataclass
class Step:
    key: str
    title: str
    text: str
    sources: list[Source]
    points: list[str] = field(default_factory=list)


# ---------- Face attendance ----------


def face_steps() -> list[Step]:
    engine, live, liveness, services = (
        f"attendance/{name}.py" for name in ("face_engine", "live", "liveness", "services")
    )
    *first, last = POSES
    return [
        Step(
            "consent", "Ask for consent",
            "No face is registered before the student's consent is written down. Then the camera takes "
            f"{len(POSES)} samples: {', '.join(first)} and {last}. Only encrypted numbers are kept, never a photo.",
            [Source(services, "require_consent"), Source(services, "register_face"), Source("attendance/face_store.py", "save")],
        ),
        Step(
            "picture", "Take a camera picture",
            "During attendance the browser sends about 6 small pictures a second. "
            "The server opens each one in memory only, so no picture is ever saved.",
            [Source("static/js/camera.js", "Camera.takePicture"), Source("attendance/camera.py", "read_picture")],
        ),
        Step(
            "find", "Find the face",
            "A small model called YuNet puts a box around the face and marks five points: the eyes, the nose and the "
            "corners of the mouth. A face that is too small gets “Come closer to the camera”.",
            [Source(engine, "FaceEngine.faces", calls="detect"), Source(live, "look")],
        ),
        Step(
            "line-up", "Line it up",
            "The five points show how the head is tilted. The face is turned and resized, "
            "so the eyes, nose and mouth are always in the same places.",
            [Source(engine, "FaceEngine.faces", calls="alignCrop")],
        ),
        Step(
            "numbers", f"Turn it into {NUMBERS_PER_FACE} numbers",
            f"A second model called SFace describes the lined-up face with {NUMBERS_PER_FACE} numbers. "
            "Two pictures of the same person give similar numbers. From here on, the picture isn't needed.",
            [Source(engine, "FaceEngine.faces", calls="feature")],
        ),
        Step(
            "compare", "Compare it with the class",
            "The numbers are compared only with the registered students of this class. The best score must reach "
            f"{settings.FACE_MATCH_THRESHOLD:.2f} and be {settings.FACE_MATCH_MARGIN:.2f} ahead of the next student, "
            f"in {FRAMES_TO_LOCK} pictures in a row.",
            [Source("attendance/gallery.py", "class_gallery"), Source(engine, "match"), Source(liveness, "LivenessCheck.see")],
        ),
        Step(
            "turn", "Ask for a head turn",
            f"The screen asks for a turn to the left or right, picked at random, within {SECONDS_PER_STEP} seconds. "
            "A printed photo held in front of the camera can't do that.",
            [Source(live, "one_by_one"), Source(liveness, "LivenessCheck.see")],
        ),
        Step(
            "turned-match", "Check the turned face too",
            "The turned face is compared with the left and right samples of the same student, and must reach "
            f"{settings.FACE_TURN_THRESHOLD:.2f}. Without this, someone could show a photo of the student and then turn their own head.",
            [Source(live, "turn_match"), Source(liveness, "LivenessCheck.see")],
        ),
        Step(
            "present", "Mark the student present",
            "The student looks back at the camera and is marked present once, with the time and the score. "
            "When the session is closed, everyone without a mark becomes absent.",
            [Source(services, "mark_by_face"), Source(services, "close_session")],
        ),
        Step(
            "failed", "When a check fails",
            f"Nobody is marked, and the screen says why. After {FAILURES_BEFORE_HELP} failed checks in a row it asks the "
            "Admin to mark this student by hand. These are the reasons it can give:",
            [Source(live, "one_by_one"), Source(services, "mark_by_hand")],
            points=list(FAILED.values()),
        ),
    ]


def face_drawing() -> dict:
    """Where the parts of the drawing sit that depend on a limit or a count. The scores in it are examples."""
    looks = {"front": 0, "left": -7, "right": 7}  # a mirror picture, like the one on the live page
    bar, turned_bar = 160, 140  # as wide as a score of 1
    limit, turn_limit = settings.FACE_MATCH_THRESHOLD, settings.FACE_TURN_THRESHOLD
    middle = (len(POSES) - 1) / 2
    return {
        "samples": [(round(360 + (number - middle) * 40), looks[pose]) for number, pose in enumerate(POSES)],
        "scores": [(74 + 38 * row, round(score * bar)) for row, score in enumerate((0.74, 0.21, 0.13, 0.08))],
        "limit": limit, "limit_x": round(292 + limit * bar, 1),
        "rows_of_three": [268 + 24 * number for number in range(FRAMES_TO_LOCK)],
        "turned_scores": [(104, round(0.66 * turned_bar), -5), (172, round(0.31 * turned_bar), 5)],
        "turn_limit": turn_limit, "turn_x": round(320 + turn_limit * turned_bar, 1),
        "attempts": [round(360 + (number - (FAILURES_BEFORE_HELP - 1) / 2) * 52) for number in range(FAILURES_BEFORE_HELP)],
    }


# ---------- Question paper ----------

SECTIONS = [
    {"name": "A", "type": "Short", "count": 5, "marks_each": 2},
    {"name": "B", "type": "Long", "count": 2, "marks_each": 5},
    {"name": "C", "type": "Long", "count": 1, "marks_each": 10},
]
DIFFICULTY = {"Easy": 40, "Medium": 40, "Hard": 20}
UNITS_USED = 3
PAPERS_SKIPPED = 2
MOST_TILES = 14  # in each unit. The questions a step talks about always show


@dataclass
class Example:
    """One paper that was drawn from the real question bank for this page and is thrown away after it."""

    paper: QuestionPaper  # never saved
    rows: list[dict]  # one per unit, with a tile for each question
    sections: list[dict]
    targets: list[dict]
    total: int
    in_units: int
    skipped: int
    recent_papers: int

    @property
    def subject(self) -> Subject:
        return self.paper.subject

    @property
    def total_marks(self) -> int:
        return self.paper.total_marks

    @property
    def units(self) -> list[int]:
        return self.paper.pattern_json["units"]

    @property
    def units_text(self) -> str:
        return " and ".join(filter(None, [", ".join(map(str, self.units[:-1])), str(self.units[-1])]))

    @property
    def left(self) -> int:
        return self.in_units - self.skipped

    @property
    def question_count(self) -> int:
        return sum(section["count"] for section in self.sections)

    @property
    def tries(self) -> int:
        return TRIES


def example_paper() -> Example | None:
    """From the first subject with enough questions, or None. Subjects with approved papers come first."""
    subjects = Subject.objects.filter(questions__isnull=False).annotate(
        approved=Count("question_papers", filter=Q(question_papers__status=APPROVED), distinct=True)
    )
    for subject in subjects.select_related("course").order_by("-approved", "subject_code", "pk").distinct():
        active = Question.objects.filter(subject=subject, status="Active").order_by("unit_number")
        units = list(active.values_list("unit_number", flat=True).distinct())[:UNITS_USED]
        paper = QuestionPaper(
            subject=subject, exam_name="First internal test", exam_date=datetime.date.today(), duration=60,
            total_marks=sum(section["count"] * section["marks_each"] for section in SECTIONS),
            pattern_json={
                "sections": SECTIONS, "units": units, "difficulty": DIFFICULTY, "skip_recent_papers": PAPERS_SKIPPED,
            },
        )
        try:
            return describe_example(paper)
        except (PaperError, PatternError):
            continue
    return None


def describe_example(paper: QuestionPaper) -> Example:
    pattern = paper.pattern_json
    fitting, used = questions_to_pick_from(paper)
    best = pick_questions(paper)
    # One of the many papers that generate_balanced compares, to show what the balancing changes.
    first = generate(
        [question for question in fitting if question.pk not in used],
        SECTIONS, DIFFICULTY, paper.total_marks, random.SystemRandom(),
    )
    slots = {question.pk: number for number, (_, question) in enumerate(best, start=1)}
    first_ids = {question.pk for _, question in first}
    fitting_ids = {question.pk for question in fitting}
    everything = Question.objects.filter(subject=paper.subject).order_by("unit_number", "marks", "pk")

    rows = {}
    for question in everything:
        row = rows.setdefault(question.unit_number, {
            "unit": question.unit_number, "is_chosen": question.unit_number in pattern["units"], "tiles": [], "hidden": 0,
        })
        state = "off" if question.pk not in fitting_ids else "recent" if question.pk in used else "fits"
        needed = state == "recent" or question.pk in slots or question.pk in first_ids
        if not needed and len(row["tiles"]) >= MOST_TILES:
            row["hidden"] += 1
            continue
        row["tiles"].append({
            "id": question.pk, "level": question.difficulty, "state": state,
            "is_first": question.pk in first_ids, "slot": slots.get(question.pk, 0),
        })
    for name, drawn in (("first_marks", first), ("best_marks", best)):
        marks = Counter()
        for _, question in drawn:
            marks[question.unit_number] += question.marks
        for unit, row in rows.items():
            row[name] = marks[unit]

    targets = difficulty_targets(sum(section["count"] for section in SECTIONS), DIFFICULTY)
    return Example(
        paper=paper,
        rows=[rows[unit] for unit in sorted(rows)],
        sections=[
            section | {
                "marks": section["count"] * section["marks_each"],
                "questions": [question for name, question in best if name == section["name"]],
            }
            for section in SECTIONS
        ],
        targets=[{"name": level, "percent": DIFFICULTY[level], "count": count} for level, count in targets.items()],
        total=everything.count(),
        in_units=len(fitting),
        skipped=len(used & fitting_ids),
        recent_papers=min(paper.subject.approved, PAPERS_SKIPPED),
    )


def paper_steps(example: Example) -> list[Step]:
    generator, services = "papers/paper_generator.py", "papers/services.py"
    mix = ", ".join(f"{target['percent']}% {target['name'].lower()}" for target in example.targets)
    counts = ", ".join(f"{target['count']} {target['name'].lower()}" for target in example.targets)
    if example.skipped:
        skipped = f"{example.skipped} question{'s were' if example.skipped > 1 else ' was'} left out here."
    elif example.recent_papers:
        skipped = "None of them would have fitted this paper, so nothing is left out here."
    else:
        skipped = "This subject has no approved paper yet, so nothing is left out here."
    return [
        Step(
            "pattern", "Choose the pattern",
            f"The Admin chooses the sections, the units and the difficulty. This example is for {example.subject}: "
            f"{example.total_marks} marks from units {example.units_text}, {mix}.",
            [Source("papers/forms.py", "PaperForm"), Source("papers/views.py", "PaperFormView")],
        ),
        Step(
            "filter", "Filter the question bank",
            f"Only active questions of this subject from the chosen units stay. "
            f"That is {example.in_units} of the {example.total} questions.",
            [Source(services, "questions_to_pick_from")],
        ),
        Step(
            "skip", "Skip recent questions",
            f"Questions from the last {PAPERS_SKIPPED} approved papers are left out, so students don't see them again so soon. {skipped}",
            [Source(services, "recent_papers"), Source(services, "pick_questions")],
        ),
        Step(
            "totals", "Check the totals",
            f"The sections must add up to exactly {example.total_marks} marks, and each one needs enough questions of its type. "
            "If not, the Admin is told what is missing, and nothing is made.",
            [Source(generator, "generate")],
        ),
        Step(
            "difficulty", "Work out the difficulty",
            f"The percentages become whole questions: {counts}. "
            "Then it counts the ways to reach this mix. If there is none, it says so instead of coming close.",
            [Source(generator, "difficulty_targets"), Source(generator, "ways")],
        ),
        Step(
            "pick", "Pick at random",
            "The questions are drawn at random inside these rules, and never twice. No AI is involved. "
            "The marked ones are one valid paper, with its marks for each unit on the right.",
            [Source(generator, "generate")],
        ),
        Step(
            "balance", f"Keep the best of {example.tries}",
            f"It draws {example.tries} valid papers and keeps the one that shares the marks most evenly over the units. "
            "The marks on the right change to those of the best paper.",
            [Source(generator, "generate_balanced"), Source(generator, "balance")],
        ),
        Step(
            "preview", "Show the draft",
            "The questions go into their sections, and the Admin reads the whole paper. "
            "It is only a draft. Regenerate draws another one.",
            [Source(services, "save_draft"), Source(services, "paper_content"), Source(services, "regenerate_paper")],
        ),
        Step(
            "approve", "Approve it",
            "Approving locks the paper and makes the PDF. If a question was edited in the meantime and breaks the pattern, "
            "it refuses. Later edits can't change an approved paper.",
            [Source(services, "approve_paper"), Source(services, "problem_with"), Source("papers/paper_pdf.py", "build_paper")],
        ),
    ]


# ---------- Face accuracy ----------

# Tried by hand in Phase 4, before evaluate_class existed. docs/PROGRESS.md has the note, and a test compares the two.
NOTED_CLASS_TEST = {"dataset": "AT&T", "tries": 6000, "accepted_at_45": 98, "accepted_at_50": 0}
LIMITS_IN_TABLE = (0.3, 0.4, 0.45, 0.5, 0.55, 0.6)


def read_result(name: str) -> dict | None:
    """What a command saved, or None before its first run."""
    try:
        result = json.loads((EVALUATION / name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return result | {"measured_on": datetime.date.fromisoformat(result["measured_on"])}


def limit_text(limit: float) -> str:
    """Two decimals like everywhere else, and OpenCV's own 0.363 in full."""
    return f"{limit:.2f}" if round(limit, 2) == limit else str(limit)


def accuracy_numbers() -> dict:
    pairs, class_test = read_result("face_accuracy.json"), read_result("class_test.json")
    limit = settings.FACE_MATCH_THRESHOLD
    if pairs:
        chosen = [row for row in pairs["rates"] if row["limit"] in LIMITS_IN_TABLE]
        pairs["table"] = [
            row | {
                "wrong_pairs": round(row["wrong_match"] * pairs["different_pairs"] / 100),
                "missed_pairs": round(row["missed_match"] * pairs["same_pairs"] / 100),
                "limit_text": limit_text(row["limit"]), "is_ours": row["limit"] == limit, "is_opencv": row["limit"] == SAME_PERSON,
            }
            for row in sorted([*chosen, pairs["at_opencv_limit"]], key=lambda row: row["limit"])
        ]
        pairs["ours"] = next((row for row in pairs["table"] if row["is_ours"]), pairs["at_our_limit"])
        pairs["chart"] = {
            "limits": [row["limit"] for row in pairs["rates"]],
            "wrong": [row["wrong_match"] for row in pairs["rates"]],
            "missed": [row["missed_match"] for row in pairs["rates"]],
            "ours": limit, "opencv": SAME_PERSON,
        }
    if class_test:
        class_test["rates"] = [row | {"limit_text": limit_text(row["limit"]), "is_ours": row["limit"] == limit} for row in class_test["rates"]]
        class_test["ours"] = next((row for row in class_test["rates"] if row["is_ours"]), None)
    is_measured = bool(class_test) and NOTED_CLASS_TEST["dataset"] in class_test["dataset"]
    return {"pairs": pairs, "class_test": class_test, "noted": None if is_measured else NOTED_CLASS_TEST, "limit": limit}
