from typing import Any

import numpy as np
import pytest
from scipy.optimize import OptimizeResult, milp

from skillgraph.domain import Course, CourseOffer, Difficulty, Skill
from skillgraph.queries.courses import (
    CoursePlan,
    PlanCourse,
    find_course_plan,
    rank_courses_for_skill,
)


def skill(skill_id: str, difficulty: Difficulty | None = None) -> Skill:
    return Skill(id=skill_id, name=f"Skill {skill_id}", difficulty=difficulty)


def offer(
    course_id: str,
    hours: int,
    *skill_ids: str,
    difficulty: Difficulty | None = None,
    is_sfc_funded: bool | None = None,
) -> CourseOffer:
    course = Course(
        id=course_id,
        name=f"Course {course_id}",
        provider="NUS",
        duration_hours=hours,
        difficulty=difficulty,
        is_sfc_funded=is_sfc_funded,
    )
    return CourseOffer(course, frozenset(skill_ids))


def get_ids(courses: list[Course]) -> list[str]:
    return [course.id for course in courses]


def get_plan_ids(plan: CoursePlan) -> list[str]:
    return [planned.course.id for planned in plan.courses]


def test_two_short_courses_beat_one_long_course() -> None:
    offers = [offer("C1", 60, "K1", "K2"), offer("C2", 20, "K1"), offer("C3", 20, "K2")]

    plan = find_course_plan([skill("K1"), skill("K2")], offers)

    assert get_plan_ids(plan) == ["C2", "C3"]
    assert plan.total_hours == 40
    assert plan.is_optimal


def test_finds_the_plan_that_a_greedy_choice_misses() -> None:
    # Greedy takes C2 first, for the best hours per skill, and then needs C3: 35 hours.
    offers = [offer("C1", 30, "K1", "K2"), offer("C2", 10, "K1"), offer("C3", 25, "K2")]

    plan = find_course_plan([skill("K1"), skill("K2")], offers)

    assert get_plan_ids(plan) == ["C1"]


def test_equal_hours_prefer_fewer_courses() -> None:
    offers = [offer("C1", 20, "K1"), offer("C2", 20, "K2"), offer("C3", 40, "K1", "K2")]

    plan = find_course_plan([skill("K1"), skill("K2")], offers)

    assert get_plan_ids(plan) == ["C3"]


def test_equal_plans_prefer_the_course_with_fewer_skills_off_the_path() -> None:
    offers = [offer("C1", 40, "K1", "K9"), offer("C2", 40, "K1")]

    plan = find_course_plan([skill("K1")], offers)

    assert get_plan_ids(plan) == ["C2"]


def test_each_course_names_the_path_skills_it_covers_in_path_order() -> None:
    offers = [offer("C1", 20, "K3", "K1", "K9"), offer("C2", 10, "K2")]

    plan = find_course_plan([skill("K1"), skill("K2"), skill("K3")], offers)

    assert plan.courses == [
        PlanCourse(offers[0].course, ("K1", "K3")),
        PlanCourse(offers[1].course, ("K2",)),
    ]


def test_courses_follow_the_order_of_the_path() -> None:
    offers = [offer("C1", 10, "K2"), offer("C2", 10, "K1")]

    plan = find_course_plan([skill("K1"), skill("K2")], offers)

    assert get_plan_ids(plan) == ["C2", "C1"]


def test_easier_course_loses_to_a_course_that_fits_the_difficulty() -> None:
    offers = [
        offer("C1", 10, "K1", difficulty="Foundation"),
        offer("C2", 30, "K1", difficulty="Intermediate"),
    ]

    plan = find_course_plan([skill("K1", "Intermediate")], offers)

    assert get_plan_ids(plan) == ["C2"]
    assert plan.skill_ids_with_easier_course == []


def test_easier_course_is_used_and_flagged_when_it_is_the_only_one() -> None:
    offers = [offer("C1", 10, "K1", difficulty="Foundation")]

    plan = find_course_plan([skill("K1", "Advanced")], offers)

    assert get_plan_ids(plan) == ["C1"]
    assert plan.skill_ids_with_easier_course == ["K1"]


def test_unknown_difficulty_counts_as_a_fit() -> None:
    offers = [offer("C1", 10, "K1"), offer("C2", 30, "K1", difficulty="Advanced")]

    plan = find_course_plan([skill("K1", "Advanced")], offers)

    assert get_plan_ids(plan) == ["C1"]


def test_skill_without_a_course_is_listed_and_the_rest_is_planned() -> None:
    plan = find_course_plan([skill("K1"), skill("K2")], [offer("C1", 20, "K1")])

    assert get_plan_ids(plan) == ["C1"]
    assert plan.skill_ids_without_course == ["K2"]


def test_no_course_data_gives_an_empty_plan() -> None:
    plan = find_course_plan([skill("K1"), skill("K2")], [])

    assert plan.courses == []
    assert plan.total_hours == 0
    assert plan.skill_ids_without_course == ["K1", "K2"]


def test_many_skills_and_courses_get_an_optimal_plan() -> None:
    skills = [skill(f"K{number:02}") for number in range(40)]
    # Each skill has its own 10-hour course, and each pair of skills a 15-hour course.
    offers = [offer(f"S{path_skill.id}", 10, path_skill.id) for path_skill in skills]
    offers += [
        offer(f"P{first.id}", 15, first.id, second.id)
        for first, second in zip(skills[::2], skills[1::2], strict=True)
    ]

    plan = find_course_plan(skills, offers)

    assert plan.is_optimal
    assert plan.total_hours == 20 * 15


def test_plan_from_a_stopped_solver_is_not_optimal(monkeypatch: pytest.MonkeyPatch) -> None:
    def stop_at_time_limit(*args: Any, **kwargs: Any) -> OptimizeResult:
        result = milp(*args, **kwargs)

        result.status = 1
        return result

    monkeypatch.setattr("skillgraph.queries.courses.milp", stop_at_time_limit)

    plan = find_course_plan([skill("K1")], [offer("C1", 20, "K1")])

    assert get_plan_ids(plan) == ["C1"]
    assert not plan.is_optimal


def test_second_run_without_a_plan_keeps_the_fewest_hours_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runs: list[OptimizeResult] = []

    def find_nothing_on_the_second_run(*args: Any, **kwargs: Any) -> OptimizeResult:
        result = milp(*args, **kwargs)

        if runs:
            result.x = None
        runs.append(result)
        return result

    monkeypatch.setattr("skillgraph.queries.courses.milp", find_nothing_on_the_second_run)

    plan = find_course_plan([skill("K1")], [offer("C1", 20, "K1")])

    assert get_plan_ids(plan) == ["C1"]
    assert not plan.is_optimal


def test_stopped_plan_leaves_out_a_course_that_covers_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def choose_every_course(costs: np.ndarray, **kwargs: Any) -> OptimizeResult:
        result = milp(costs, **kwargs)

        result.x = np.ones(len(costs))
        result.status = 1
        return result

    monkeypatch.setattr("skillgraph.queries.courses.milp", choose_every_course)

    plan = find_course_plan([skill("K1")], [offer("C1", 20, "K1"), offer("C9", 20, "K9")])

    assert get_plan_ids(plan) == ["C1"]
    assert not plan.is_optimal


def test_solver_without_any_plan_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def find_nothing(*args: Any, **kwargs: Any) -> OptimizeResult:
        result = milp(*args, **kwargs)

        result.x = None
        return result

    monkeypatch.setattr("skillgraph.queries.courses.milp", find_nothing)

    with pytest.raises(RuntimeError, match="no course plan"):
        find_course_plan([skill("K1")], [offer("C1", 20, "K1")])


def test_ranks_courses_for_a_skill_by_difficulty_then_funding_then_hours() -> None:
    offers = [
        offer("C1", 10, "K1", difficulty="Foundation", is_sfc_funded=True),
        offer("C2", 25, "K1", difficulty="Advanced", is_sfc_funded=False),
        offer("C3", 30, "K1", difficulty="Advanced", is_sfc_funded=True),
        offer("C4", 20, "K1", difficulty="Advanced", is_sfc_funded=True),
        offer("C5", 5, "K2"),
    ]

    ranking = rank_courses_for_skill(skill("K1", "Advanced"), offers)

    assert get_ids(ranking) == ["C4", "C3", "C2", "C1"]
