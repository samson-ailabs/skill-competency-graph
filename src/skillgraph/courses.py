"""Chooses courses for the skills on a learning path (ADR-0006)."""

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from skillgraph.domain import DIFFICULTY_ORDER, Course, CourseOffer, Skill

# For each solver run; at the limit, the solver returns its best plan so far.
COURSE_PLAN_TIME_LIMIT_SECONDS = 10.0


class PlanCourse(NamedTuple):
    """A course in a plan, with the skills on the path that it covers."""

    course: Course
    skill_ids: tuple[str, ...]


class CoursePlan(NamedTuple):
    """The courses for a path in path order, and the skills without a course that fits."""

    courses: list[PlanCourse]
    total_hours: int
    skill_ids_without_course: list[str]
    skill_ids_with_easier_course: list[str]
    is_optimal: bool


class _CoverOptions(NamedTuple):
    course_indexes_by_skill: dict[str, list[int]]
    skill_ids_without_course: list[str]
    skill_ids_with_easier_course: list[str]


def rank_courses_for_skill(skill: Skill, offers: Sequence[CourseOffer]) -> list[Course]:
    """Returns the courses that teach the skill: difficulty fit, then SFC funding, then hours."""
    skill_courses = [offer.course for offer in offers if skill.id in offer.skill_ids]
    return sorted(
        skill_courses,
        key=lambda course: (
            not _fits_difficulty(course, skill),
            course.is_sfc_funded is not True,
            course.duration_hours,
            course.id,
        ),
    )


def find_course_plan(skills: Sequence[Skill], offers: Sequence[CourseOffer]) -> CoursePlan:
    """Returns the plan with the fewest hours, then courses, then skills off the path.

    Args:
        skills: The skills to learn, in path order, which the plan keeps.
        offers: The courses that teach any of the skills.
    """
    offers_in_id_order = sorted(offers, key=lambda offer: offer.course.id)
    cover_options = _find_cover_options(skills, offers_in_id_order)

    path_ids = {skill.id for skill in skills}
    off_path_counts = [len(offer.skill_ids - path_ids) for offer in offers_in_id_order]

    plan_indexes, is_optimal = _solve_cover(
        offers_in_id_order, list(cover_options.course_indexes_by_skill.values()), off_path_counts
    )

    plan_courses = _build_plan_courses(
        plan_indexes, offers_in_id_order, cover_options.course_indexes_by_skill, skills
    )

    return CoursePlan(
        plan_courses,
        sum(plan_course.course.duration_hours for plan_course in plan_courses),
        cover_options.skill_ids_without_course,
        cover_options.skill_ids_with_easier_course,
        is_optimal,
    )


def _find_cover_options(skills: Sequence[Skill], offers: Sequence[CourseOffer]) -> _CoverOptions:
    course_indexes_by_skill: dict[str, list[int]] = {}
    skill_ids_without_course = []
    skill_ids_with_easier_course = []

    for skill in skills:
        skill_course_indexes = [
            index for index, offer in enumerate(offers) if skill.id in offer.skill_ids
        ]
        if not skill_course_indexes:
            skill_ids_without_course.append(skill.id)
            continue

        fit_indexes = [
            index for index in skill_course_indexes if _fits_difficulty(offers[index].course, skill)
        ]
        if fit_indexes:
            course_indexes_by_skill[skill.id] = fit_indexes
            continue

        skill_ids_with_easier_course.append(skill.id)
        course_indexes_by_skill[skill.id] = skill_course_indexes

    return _CoverOptions(
        course_indexes_by_skill, skill_ids_without_course, skill_ids_with_easier_course
    )


def _build_plan_courses(
    plan_indexes: Sequence[int],
    offers: Sequence[CourseOffer],
    course_indexes_by_skill: dict[str, list[int]],
    skills: Sequence[Skill],
) -> list[PlanCourse]:
    plan_courses = []
    for plan_index in plan_indexes:
        # The skills are keys in path order, so the covered skills come in path order too.
        skill_ids = [
            skill_id
            for skill_id, indexes in course_indexes_by_skill.items()
            if plan_index in indexes
        ]

        # A plan that the time limit stopped can hold a course that covers nothing.
        if skill_ids:
            plan_courses.append(PlanCourse(offers[plan_index].course, tuple(skill_ids)))

    path_positions = {skill.id: position for position, skill in enumerate(skills)}
    plan_courses.sort(key=lambda plan_course: path_positions[plan_course.skill_ids[0]])
    return plan_courses


def _fits_difficulty(course: Course, skill: Skill) -> bool:
    if course.difficulty is None or skill.difficulty is None:
        return True

    return DIFFICULTY_ORDER.index(course.difficulty) >= DIFFICULTY_ORDER.index(skill.difficulty)


def _solve_cover(
    offers: Sequence[CourseOffer],
    course_indexes: Sequence[Sequence[int]],
    off_path_counts: Sequence[int],
) -> tuple[list[int], bool]:
    if not course_indexes:
        return [], True

    # One row per skill: at least one of its courses is chosen.
    coverage = np.zeros((len(course_indexes), len(offers)))
    for row, indexes in enumerate(course_indexes):
        coverage[row, indexes] = 1

    # Lexicographic: each objective is minimised while the ones before it keep their best value.
    objectives = [
        np.array([offer.course.duration_hours for offer in offers], dtype=float),
        np.ones(len(offers)),
        np.array(off_path_counts, dtype=float),
    ]

    constraints = [LinearConstraint(coverage, lb=1)]
    choice: np.ndarray | None = None
    is_optimal = True
    for costs in objectives:
        run_choice, is_run_optimal = _solve(costs, constraints)
        if run_choice is None:
            # A later run without a plan leaves the plan of the run before it, unproven.
            is_optimal = False
            break

        choice = run_choice
        is_optimal = is_optimal and is_run_optimal
        constraints.append(LinearConstraint(costs, ub=float(costs @ choice)))

    if choice is None:
        # Any set cover has an easy plan, so only a broken solver run gives none.
        raise RuntimeError("the solver found no course plan")

    return [int(index) for index in np.flatnonzero(choice)], is_optimal


def _solve(
    costs: np.ndarray, constraints: list[LinearConstraint]
) -> tuple[np.ndarray | None, bool]:
    # A relative gap of zero makes the solver prove the optimum, not stop near it.
    result = milp(
        costs,
        constraints=constraints,
        integrality=np.ones(len(costs), dtype=int),
        bounds=Bounds(0, 1),
        options={"mip_rel_gap": 0, "time_limit": COURSE_PLAN_TIME_LIMIT_SECONDS},
    )
    if result.x is None:
        return None, False

    # The solver gives each choice as a float close to 0 or 1.
    return np.round(result.x), result.status == 0
