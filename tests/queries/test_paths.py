from graphlib import CycleError

import pytest
from builders import prerequisite, require

from skillgraph.domain import Difficulty, ProficiencyLevel, RoleRequirement, Skill
from skillgraph.queries.paths import OrderFactor, PathStep, find_learning_path

SKILLS = [
    Skill(id="K1", name="Python", difficulty="Foundation"),
    Skill(id="K2", name="Statistics", difficulty="Foundation"),
    Skill(id="K3", name="Machine Learning", difficulty="Intermediate"),
    Skill(id="K4", name="Deep Learning", difficulty="Advanced"),
    Skill(id="K5", name="Generative AI", difficulty="Advanced"),
]


def test_path_holds_only_the_skills_the_learner_lacks() -> None:
    path = find_learning_path(["K1"], require("K1", "K3"), [], SKILLS)

    assert [step.skill_id for step in path.steps] == ["K3"]


def test_learner_with_every_skill_has_an_empty_path() -> None:
    path = find_learning_path(["K1", "K3"], require("K1", "K3"), [], SKILLS)

    assert path.steps == []


def test_hard_prerequisite_joins_the_path_before_its_skill() -> None:
    # The prerequisite is the harder skill, so only the prerequisite can put it first.
    path = find_learning_path([], require("K3"), [prerequisite("K4", "K3")], SKILLS)

    assert path.steps == [
        PathStep("K4", is_gap=False, proficiency_level=None, needed_for=("K3",), helps_before=()),
        PathStep("K3", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
    ]


def test_learner_skill_ends_a_prerequisite_chain() -> None:
    prerequisites = [prerequisite("K1", "K3"), prerequisite("K3", "K4")]

    path = find_learning_path(["K3"], require("K4"), prerequisites, SKILLS)

    assert [step.skill_id for step in path.steps] == ["K4"]


def test_soft_prerequisite_is_a_recommendation_not_a_step() -> None:
    edge = prerequisite("K4", "K5", "soft")

    path = find_learning_path([], require("K5"), [edge], SKILLS)

    assert [step.skill_id for step in path.steps] == ["K5"]
    assert path.recommendations == [edge]


def test_soft_prerequisite_orders_skills_already_on_the_path() -> None:
    path = find_learning_path([], require("K3", "K4"), [prerequisite("K4", "K3", "soft")], SKILLS)

    # Without the prerequisite, the easier K3 would come first. A soft prerequisite on the
    # path unlocks nothing and is no recommendation, but the step names it as its reason.
    assert path.steps == [
        PathStep("K4", is_gap=True, proficiency_level=None, needed_for=(), helps_before=("K3",)),
        PathStep("K3", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
    ]
    assert path.recommendations == []


def test_soft_prerequisite_that_the_learner_has_is_not_recommended() -> None:
    path = find_learning_path(["K4"], require("K5"), [prerequisite("K4", "K5", "soft")], SKILLS)

    assert path.recommendations == []


def test_soft_prerequisite_of_a_skill_off_the_path_is_not_recommended() -> None:
    path = find_learning_path([], require("K3"), [prerequisite("K4", "K5", "soft")], SKILLS)

    assert path.recommendations == []


# In the next tests, the name order is the reverse of the ID order, so that a tie on
# every other key would put K1 first.
@pytest.mark.parametrize(
    "difficulties",
    [
        ("Advanced", "Foundation"),
        (None, "Foundation"),
        (None, None),
    ],
)
def test_independent_skills_go_from_easy_to_hard_then_by_name(
    difficulties: tuple[Difficulty | None, Difficulty | None],
) -> None:
    skills = [
        Skill(id="K1", name="Statistics", difficulty=difficulties[0]),
        Skill(id="K2", name="Python", difficulty=difficulties[1]),
    ]

    path = find_learning_path([], require("K1", "K2"), [], skills)

    assert [step.skill_id for step in path.steps] == ["K2", "K1"]


@pytest.mark.parametrize(
    "levels",
    [
        (5, 3),
        ("Advanced", "Basic"),
        (None, 3),
        # The two scales do not compare: technical levels come before core-skill levels.
        ("Basic", 4),
    ],
)
def test_lower_required_level_comes_first_without_difficulty(
    levels: tuple[ProficiencyLevel | None, ProficiencyLevel | None],
) -> None:
    skills = [Skill(id="K1", name="Analytics"), Skill(id="K2", name="Business Acumen")]
    requirements = [
        RoleRequirement(role_id="R1", skill_id="K1", proficiency_level=levels[0]),
        RoleRequirement(role_id="R1", skill_id="K2", proficiency_level=levels[1]),
    ]

    path = find_learning_path([], requirements, [], skills)

    assert [step.skill_id for step in path.steps] == ["K2", "K1"]


@pytest.mark.parametrize(
    ("difficulty", "level", "factors"),
    [
        ("Foundation", None, ("difficulty", "name")),
        (None, 3, ("level", "name")),
        ("Foundation", 3, ("difficulty", "level", "name")),
        (None, None, ("name",)),
    ],
)
def test_path_names_only_the_order_factors_that_its_data_has(
    difficulty: Difficulty | None,
    level: ProficiencyLevel | None,
    factors: tuple[OrderFactor, ...],
) -> None:
    skills = [Skill(id="K1", name="Analytics", difficulty=difficulty)]
    requirements = [RoleRequirement(role_id="R1", skill_id="K1", proficiency_level=level)]

    path = find_learning_path([], requirements, [], skills)

    assert path.order_factors == factors


def test_difficulty_of_a_skill_off_the_path_is_no_order_factor() -> None:
    skills = [Skill(id="K1", name="Python", difficulty="Foundation"), Skill(id="K2", name="SQL")]

    path = find_learning_path(["K1"], require("K1", "K2"), [], skills)

    assert path.order_factors == ("name",)


def test_skills_with_the_same_name_follow_their_ids() -> None:
    skills = [Skill(id="K2", name="Analytics"), Skill(id="K1", name="Analytics")]

    path = find_learning_path([], require("K2", "K1"), [], skills)

    assert [step.skill_id for step in path.steps] == ["K1", "K2"]


def test_step_keeps_the_level_that_the_role_requires() -> None:
    requirements = [RoleRequirement(role_id="R1", skill_id="K3", proficiency_level=4)]

    path = find_learning_path([], requirements, [], SKILLS)

    assert path.steps[0].proficiency_level == 4


def test_prerequisite_cycle_fails() -> None:
    prerequisites = [prerequisite("K1", "K3"), prerequisite("K3", "K1")]

    with pytest.raises(CycleError):
        find_learning_path([], require("K3"), prerequisites, SKILLS)
