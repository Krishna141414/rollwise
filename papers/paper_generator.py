import random
from collections import defaultdict
from functools import lru_cache

LEVELS = ("Easy", "Medium", "Hard")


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

    def splits(key):
        cap = {l: len(pools[key][l]) for l in LEVELS}
        for e in range(min(need[key], cap["Easy"]) + 1):
            for m in range(min(need[key] - e, cap["Medium"]) + 1):
                h = need[key] - e - m
                if h <= cap["Hard"]:
                    yield e, m, h

    @lru_cache(maxsize=None)
    def ways(i, e, m, h):
        """How many valid ways exist to fill pools i.. with exactly e/m/h left."""
        if min(e, m, h) < 0:
            return 0
        if i == len(keys):
            return int((e, m, h) == (0, 0, 0))
        return sum(ways(i + 1, e - a, m - b, h - c) for a, b, c in splits(keys[i]))

    left = tuple(target[l] for l in LEVELS)
    if not ways(0, *left):
        raise PatternError(
            "The question bank cannot match this difficulty mix "
            f"({target['Easy']} Easy, {target['Medium']} Medium, {target['Hard']} Hard). "
            "Add more questions or change the percentages.")

    picked = {}
    for i, key in enumerate(keys):
        options = list(splits(key))
        weights = [ways(i + 1, *(x - y for x, y in zip(left, o))) for o in options]
        choice = rng.choices(options, weights=weights)[0]
        left = tuple(x - y for x, y in zip(left, choice))
        chosen = []
        for level, n in zip(LEVELS, choice):
            chosen += rng.sample(pools[key][level], n)
        rng.shuffle(chosen)
        picked[key] = chosen

    return [(s["name"], picked[(s["type"], s["marks_each"])].pop())
            for s in sections for _ in range(s["count"])]
