"""Answers each kind of question from the graph, with the graph's name for every ID it holds."""

from collections.abc import Collection
from typing import NamedTuple

from neo4j import Driver

from skillgraph.database.fetch import (
    fetch_courses,
    fetch_economy_evidence,
    fetch_names,
    fetch_prerequisites,
    fetch_role_demand,
    fetch_role_requirements,
    fetch_skills,
)
from skillgraph.domain import Course, Economy, RoleRequirement
from skillgraph.queries.courses import CoursePlan, find_course_plan, rank_courses_for_skill
from skillgraph.queries.gaps import GapAnalysis, rank_gaps
from skillgraph.queries.paths import LearningPath, find_learning_path
from skillgraph.queries.transfer import TransferAnalysis, rank_transferable_skills


class RoleReport(NamedTuple):
    """The skills that a role requires."""

    role_id: str
    requirements: list[RoleRequirement]
    names: dict[str, str]


class PathReport(NamedTuple):
    """A learning path toward a role, and the course plan for its skills."""

    role_id: str
    learner_skill_ids: tuple[str, ...]
    path: LearningPath
    course_plan: CoursePlan
    names: dict[str, str]


class GapReport(NamedTuple):
    """The ranked gaps for a role, with the ranked courses for each gap."""

    role_id: str
    learner_skill_ids: tuple[str, ...]
    analysis: GapAnalysis
    courses_by_gap: dict[str, list[Course]]
    names: dict[str, str]


class CourseReport(NamedTuple):
    """The courses that teach one skill, the best first."""

    skill_id: str
    courses: list[Course]
    names: dict[str, str]


class TransferReport(NamedTuple):
    """The skills of one economy that transfer to another, with their evidence."""

    source_economy: Economy
    target_economy: Economy
    analysis: TransferAnalysis
    names: dict[str, str]


def list_role_skills(driver: Driver, role_id: str) -> RoleReport:
    """Returns the skills that the role requires.

    Raises:
        LookupError: The graph has no role with this ID.
    """
    requirements = fetch_role_requirements(driver, role_id)
    report_ids = {role_id} | {requirement.skill_id for requirement in requirements}

    names = fetch_names(driver, report_ids)

    return RoleReport(role_id, requirements, names)


def plan_learning_path(
    driver: Driver, learner_skill_ids: Collection[str], role_id: str
) -> PathReport:
    """Returns the learning path of the learner toward the role, with its course plan.

    Raises:
        LookupError: The graph lacks the role or one of the learner's skills.
    """
    requirements = fetch_role_requirements(driver, role_id)
    prerequisites = fetch_prerequisites(
        driver, [requirement.skill_id for requirement in requirements]
    )

    skill_ids = {requirement.skill_id for requirement in requirements} | set(learner_skill_ids)
    for edge in prerequisites:
        skill_ids |= {edge.prerequisite_id, edge.skill_id}

    skills = fetch_skills(driver, sorted(skill_ids))
    skills_by_id = {skill.id: skill for skill in skills}

    path = find_learning_path(learner_skill_ids, requirements, prerequisites, skills)
    path_skill_ids = [step.skill_id for step in path.steps]
    course_plan = find_course_plan(
        [skills_by_id[skill_id] for skill_id in path_skill_ids],
        fetch_courses(driver, path_skill_ids),
    )

    report_ids = skill_ids | {role_id}
    report_ids |= {plan_course.course.id for plan_course in course_plan.courses}

    names = fetch_names(driver, report_ids)

    return PathReport(role_id, tuple(sorted(learner_skill_ids)), path, course_plan, names)


def analyse_gaps(driver: Driver, learner_skill_ids: Collection[str], role_id: str) -> GapReport:
    """Returns the ranked gaps of the learner for the role, with courses for each gap.

    Raises:
        LookupError: The graph lacks the role or one of the learner's skills.
    """
    requirements = fetch_role_requirements(driver, role_id)
    skill_ids = [requirement.skill_id for requirement in requirements]
    skills = fetch_skills(driver, sorted(set(skill_ids) | set(learner_skill_ids)))
    skills_by_id = {skill.id: skill for skill in skills}

    analysis = rank_gaps(
        learner_skill_ids,
        requirements,
        fetch_prerequisites(driver, skill_ids),
        skills,
        fetch_role_demand(driver, skill_ids),
    )

    gap_ids = [gap.skill_id for gap in analysis.gaps]
    offers = fetch_courses(driver, gap_ids)
    courses_by_gap = {
        gap_id: rank_courses_for_skill(skills_by_id[gap_id], offers) for gap_id in gap_ids
    }

    report_ids = set(skills_by_id) | {role_id}
    for gap in analysis.gaps:
        report_ids |= set(gap.missing_prerequisite_ids)
    for courses in courses_by_gap.values():
        report_ids |= {course.id for course in courses}

    names = fetch_names(driver, report_ids)

    return GapReport(role_id, tuple(sorted(learner_skill_ids)), analysis, courses_by_gap, names)


def suggest_courses(driver: Driver, skill_id: str) -> CourseReport:
    """Returns the courses that teach the skill, the best first.

    Raises:
        LookupError: The graph has no skill with this ID.
    """
    skill = fetch_skills(driver, [skill_id])[0]
    offers = fetch_courses(driver, [skill_id])
    courses = rank_courses_for_skill(skill, offers)
    names = {skill.id: skill.name} | {course.id: course.name for course in courses}

    return CourseReport(skill_id, courses, names)


def analyse_transfer(
    driver: Driver, source_economy: Economy, target_economy: Economy
) -> TransferReport:
    """Returns the skills of the source economy that transfer to the target economy.

    Raises:
        ValueError: The two economies are the same.
    """
    analysis = rank_transferable_skills(
        fetch_economy_evidence(driver, source_economy, target_economy)
    )

    report_ids = {skill.id for skill in analysis.label_fallback}
    for transfer in analysis.transfers:
        report_ids |= {transfer.skill_id, *transfer.role_ids, *transfer.track_ids}
        report_ids |= set(transfer.target_skill_ids)

    names = fetch_names(driver, report_ids)

    return TransferReport(source_economy, target_economy, analysis, names)
