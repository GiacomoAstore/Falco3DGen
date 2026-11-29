import math
from typing import Sequence

import numpy as np


def leg_gait_phase_offset(
    gait: str,
    row_index: int,
    side_index: int,
    order_index: int,
    total_legs: int,
) -> float:
    normalized_gait = gait.strip().lower()
    if normalized_gait == "wave":
        return 2.0 * math.pi * order_index / max(total_legs, 1)
    if normalized_gait in ("tripod", "trot"):
        return math.pi if (row_index + side_index) % 2 == 0 else 0.0
    if normalized_gait == "alternate":
        return math.pi * side_index
    raise ValueError(f"Unsupported leg gait: {gait}")


def leg_branch_exclusion_mask(branch_distances: Sequence[Sequence[float]], threshold: float) -> np.ndarray:
    distances = np.asarray(branch_distances, dtype=np.float64)
    if distances.ndim != 2:
        raise ValueError("branch_distances must be a two-dimensional array.")
    if threshold < 0:
        raise ValueError("threshold must be non-negative.")
    if distances.shape[1] < 2:
        return np.zeros(distances.shape, dtype=bool)

    nearest_branch = np.argmin(distances, axis=1)
    near_any_branch = np.min(distances, axis=1) <= threshold
    return near_any_branch[:, None] & (
        np.arange(distances.shape[1])[None, :] != nearest_branch[:, None]
    )
