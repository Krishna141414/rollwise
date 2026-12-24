"""How often the face matching is wrong at a given limit."""
import numpy as np


def error_rates(same, different, limit: float) -> tuple[float | None, float | None]:
    """Wrong matches (different people accepted) and missed matches (the same person refused), in percent.
    None when there is nothing to measure."""
    same, different = np.asarray(same), np.asarray(different)
    wrong = 100 * float((different >= limit).mean()) if different.size else None
    missed = 100 * float((same < limit).mean()) if same.size else None
    return wrong, missed
