import random
from collections import Counter, defaultdict
from functools import lru_cache

LEVELS = ("Easy", "Medium", "Hard")
# How many valid papers are compared to find one that shares the marks well over the units.
TRIES = 200


class PatternError(ValueError):
    """Raised with a message that is safe to show to the Admin."""


def difficulty_targets(total, percent):
    """Turn {"Easy": 30, ...} into whole question counts that add up to total."""
    if sum(percent.get(l, 0) for l in LEVELS) != 100:
        raise PatternError("Difficulty percentages must add up to 100.")
    raw = {l: total * percent.get(l, 0) / 100 for l in LEVELS}
    out = {l: int(raw[l]) for l in LEVELS}
    by_remainder = sorted(LEVELS, key=lambda l: raw[l] - out[l], reverse=True)
    for l in by_remainder[: total - sum(out.values())]:
        out[l] += 1
    return out


def splits(need, easy, medium, hard):
    """Every way to fill one pool with e/m/h questions."""
    return [
        (e, m, need - e - m)
        for e in range(min(need, easy) + 1)
        for m in range(min(need - e, medium) + 1)
        if need - e - m <= hard
    ]


@lru_cache(maxsize=10_000)
def ways(sizes, e, m, h):
    """How many valid ways exist to fill these pools with exactly e/m/h questions."""
    if min(e, m, h) < 0:
        return 0
    if not sizes:
        return int((e, m, h) == (0, 0, 0))
    return sum(ways(sizes[1:], e - a, m - b, h - c) for a, b, c in splits(*sizes[0]))


def generate(questions, sections, percent, total_marks, rng=None):
    """
    questions: active questions already filtered by subject and unit;
               each has .id .question_type .marks .difficulty
    sections:  [{"name": "A", "type": "Short", "count": 5, "marks_each": 2}, ...]
    returns    [(section_name, question), ...] in paper order
    """
    rng = rng or random.SystemRandom()
    planned = sum(s["count"] * s["marks_each"] for s in sections)
    if planned != total_marks:
        raise PatternError(f"Sections add up to {planned} marks, but the paper is set to {total_marks}.")

    # Sections with the same type and marks share one pool, so nothing repeats.
    pools = defaultdict(lambda: {l: [] for l in LEVELS})
    for q in questions:
        pools[(q.question_type, q.marks)][q.difficulty].append(q)
    need = defaultdict(int)
    for s in sections:
        need[(s["type"], s["marks_each"])] += s["count"]
    for (qtype, marks), n in need.items():
        have = sum(len(v) for v in pools[(qtype, marks)].values())
        if have < n:
            raise PatternError(f"Need {n} {qtype} questions of {marks} marks, but only {have} are available.")

    target = difficulty_targets(sum(need.values()), percent)
    keys = list(need)

    # What each pool needs and has. The counting only depends on this, so its answers can be kept.
    sizes = tuple((need[key], *(len(pools[key][l]) for l in LEVELS)) for key in keys)

    left = tuple(target[l] for l in LEVELS)
    if not ways(sizes, *left):
        raise PatternError(
            "The question bank cannot match this difficulty mix "
            f"({target['Easy']} Easy, {target['Medium']} Medium, {target['Hard']} Hard). "
            "Add more questions or change the percentages.")

    picked = {}
    for i, key in enumerate(keys):
        options = splits(*sizes[i])
        weights = [ways(sizes[i + 1:], *(x - y for x, y in zip(left, o))) for o in options]
        choice = rng.choices(options, weights=weights)[0]
        left = tuple(x - y for x, y in zip(left, choice))
        chosen = []
        for level, n in zip(LEVELS, choice):
            chosen += rng.sample(pools[key][level], n)
        rng.shuffle(chosen)
        picked[key] = chosen

    return [(s["name"], picked[(s["type"], s["marks_each"])].pop())
            for s in sections for _ in range(s["count"])]


def generate_balanced(questions, sections, percent, total_marks, units, rng=None):
    """The best of many papers from generate(). It chooses only among valid ones, so every rule there still holds."""
    questions, rng = list(questions), rng or random.SystemRandom()
    papers = (generate(questions, sections, percent, total_marks, rng) for _ in range(TRIES))
    return min(papers, key=lambda paper: balance(paper, units))


def balance(paper, units):
    """Lower is better: first the fewest chosen units left out, then the most equal marks."""
    marks = Counter()
    for _, question in paper:
        marks[question.unit_number] += question.marks
    return len(set(units) - set(marks)), sum(total ** 2 for total in marks.values())
