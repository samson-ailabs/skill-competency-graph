import math

import pytest
from builders import ROLE_ID, prerequisite, require

from skillgraph.domain import Difficulty, Prerequisite, RoleDemand, Skill
from skillgraph.queries.gaps import GapAnalysis, rank_gaps


def skill(
    skill_id: str, *, difficulty: Difficulty | None = None, is_sdfe_priority: bool | None = False
) -> Skill:
    return Skill(
        id=skill_id,
        name=f"Skill {skill_id}",
        difficulty=difficulty,
        is_sdfe_priority=is_sdfe_priority,
    )


def rank(
    skills: list[Skill],
    prerequisites: list[Prerequisite] | None = None,
    other_role_ids: dict[str, set[str]] | None = None,
    learner_skill_ids: list[str] | None = None,
) -> GapAnalysis:
    # Every skill is needed by the target role, plus any other roles that a test names.
    other_role_ids = other_role_ids or {}
    role_ids_by_skill = {}
    for gap_skill in skills:
        role_ids = {ROLE_ID} | other_role_ids.get(gap_skill.id, set())
        role_ids_by_skill[gap_skill.id] = frozenset(role_ids)

    return rank_gaps(
        learner_skill_ids or [],
        require(*role_ids_by_skill),
        prerequisites or [],
        skills,
        RoleDemand(role_ids_by_skill, total_roles=10),
    )


def get_factor_values(analysis: GapAnalysis, factor: str) -> dict[str, float]:
    values = {}
    for gap in analysis.gaps:
        for factor_score in gap.factors:
            if factor_score.factor == factor:
                values[gap.skill_id] = factor_score.value

    return values


def get_gap_ids(analysis: GapAnalysis) -> list[str]:
    return [gap.skill_id for gap in analysis.gaps]


def test_skills_that_the_learner_has_are_no_gaps() -> None:
    analysis = rank([skill("K1"), skill("K2")], learner_skill_ids=["K1"])

    assert get_gap_ids(analysis) == ["K2"]


def test_gap_unlocks_every_gap_on_its_hard_chain() -> None:
    prerequisites = [prerequisite("K1", "K2"), prerequisite("K2", "K3")]

    analysis = rank([skill("K1"), skill("K2"), skill("K3")], prerequisites)

    assert get_factor_values(analysis, "unlocked_gaps") == {"K1": 2, "K2": 1, "K3": 0}


def test_soft_prerequisite_unlocks_nothing() -> None:
    prerequisites = [prerequisite("K1", "K2", "soft"), prerequisite("K3", "K2")]

    analysis = rank([skill("K1"), skill("K2"), skill("K3")], prerequisites)

    assert get_factor_values(analysis, "unlocked_gaps")["K1"] == 0


def test_learner_skill_breaks_the_chain_it_is_on() -> None:
    prerequisites = [prerequisite("K1", "K2"), prerequisite("K2", "K3")]

    analysis = rank(
        [skill("K1"), skill("K2"), skill("K3")], prerequisites, learner_skill_ids=["K2"]
    )

    assert "unlocked_gaps" in analysis.factors_without_signal


def test_gap_lists_its_missing_hard_prerequisites() -> None:
    prerequisites = [prerequisite("K1", "K3"), prerequisite("K2", "K3"), prerequisite("K4", "K3")]

    analysis = rank([skill("K3"), skill("K4")], prerequisites, learner_skill_ids=["K4"])

    assert analysis.gaps[0].missing_prerequisite_ids == ("K1", "K2")


def test_skill_that_fewer_roles_need_is_more_specific_to_the_role() -> None:
    other_role_ids = {"K1": {"R1", "R2", "R3", "R4"}, "K2": {"R1"}}

    analysis = rank([skill("K1"), skill("K2")], other_role_ids=other_role_ids)

    assert get_factor_values(analysis, "role_specificity") == pytest.approx(
        {"K1": math.log(10 / 5), "K2": math.log(10 / 2)}
    )
    assert get_gap_ids(analysis) == ["K2", "K1"]


def test_skills_that_other_roles_need_together_are_more_related() -> None:
    # Other roles need K1 with K2; K3 goes with other skills.
    other_role_ids = {"K1": {"R1", "R2"}, "K2": {"R1", "R2"}, "K3": {"R3", "R4"}}

    analysis = rank([skill("K1"), skill("K2"), skill("K3")], other_role_ids=other_role_ids)

    assert get_factor_values(analysis, "skill_relatedness") == pytest.approx(
        {"K1": 0.5, "K2": 0.5, "K3": 0.0}
    )


def test_factors_share_the_score_equally_after_min_max_scaling() -> None:
    skills = [skill("K1"), skill("K2", is_sdfe_priority=True), skill("K3")]
    other_role_ids = {"K1": {"R1", "R2", "R3"}, "K2": {"R1"}, "K3": {"R1", "R2"}}

    analysis = rank(skills, [prerequisite("K1", "K2")], other_role_ids)

    # Specificity runs from K1 (4 roles, the lowest) to K2 (2 roles, the highest).
    specificities = {"K1": math.log(10 / 4), "K2": math.log(10 / 2), "K3": math.log(10 / 3)}
    k3_share = (specificities["K3"] - specificities["K1"]) / (
        specificities["K2"] - specificities["K1"]
    )
    contributions = {
        gap.skill_id: {factor.factor: factor.contribution for factor in gap.factors}
        for gap in analysis.gaps
    }
    assert contributions["K1"]["unlocked_gaps"] == pytest.approx(1 / 4)
    assert contributions["K1"]["role_specificity"] == pytest.approx(0.0)
    assert contributions["K2"]["role_specificity"] == pytest.approx(1 / 4)
    assert contributions["K3"]["role_specificity"] == pytest.approx(1 / 4 * k3_share)


def test_factor_that_the_source_lacks_for_a_gap_has_no_signal() -> None:
    skills = [skill("K1", is_sdfe_priority=True), skill("K2", is_sdfe_priority=None)]

    analysis = rank(skills, other_role_ids={"K1": {"R1", "R2", "R3"}})

    assert analysis.factors_without_signal == [
        "sdfe_priority",
        "skill_relatedness",
        "unlocked_gaps",
    ]
    assert get_gap_ids(analysis) == ["K2", "K1"]
    assert analysis.gaps[0].score == pytest.approx(1.0)


def test_factor_with_one_value_for_every_gap_has_no_signal() -> None:
    skills = [skill("K1", is_sdfe_priority=True), skill("K2", is_sdfe_priority=True)]

    analysis = rank(skills, [prerequisite("K1", "K2", "soft")])

    assert "sdfe_priority" in analysis.factors_without_signal
    assert "unlocked_gaps" in analysis.factors_without_signal


def test_equal_scores_put_the_easier_gap_first() -> None:
    skills = [skill("K1", difficulty="Advanced"), skill("K2", difficulty="Foundation")]

    analysis = rank(skills)

    assert get_gap_ids(analysis) == ["K2", "K1"]


def test_role_without_gaps_gives_an_empty_analysis() -> None:
    analysis = rank([skill("K1")], learner_skill_ids=["K1"])

    assert analysis.gaps == []
