"""Named settings of the query algorithms, in one place."""

from collections.abc import Mapping
from typing import Literal

# For each solver run of a course plan; at the limit, the solver returns its best plan so far.
COURSE_PLAN_TIME_LIMIT_SECONDS = 10.0

# Scores that differ only by floating-point error rank as ties.
GAP_SCORE_DECIMALS = 9

GapFactor = Literal["unlocked_gaps", "role_specificity", "skill_relatedness", "sdfe_priority"]

# Equal weights, because no data exists to fit them (ADR-0007).
GAP_FACTOR_WEIGHTS: Mapping[GapFactor, float] = {
    "unlocked_gaps": 1.0,
    "role_specificity": 1.0,
    "skill_relatedness": 1.0,
    "sdfe_priority": 1.0,
}
