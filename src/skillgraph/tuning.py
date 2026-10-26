"""Named settings of the algorithms and of the natural-language layer, in one place."""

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

# Chosen on the dev questions for accuracy, latency and cost (ADR-0010).
PARSE_MODEL = "anthropic:claude-haiku-5-5"

# After this many clarifications for one question, the system stops asking (ADR-0011).
MAX_CLARIFICATIONS = 2

# The threshold below was tuned on this version; a new version needs it tuned again (ADR-0009).
DECISION_MODEL = "jev-1.14.0"

# A choice is a match from this probability, tuned on the dev questions, not on replies (ADR-0009).
MATCH_PROBABILITY = 0.8

# A clarification offers only the candidates at least this probable.
CANDIDATE_PROBABILITY = 0.1

# Jev accepts at most 255 options in one choice question; one of them is "no match".
MAX_CANDIDATES = 254

# Generous, because a timeout only makes the system ask the learner instead.
DECISION_TIMEOUT_SECONDS = 30.0
