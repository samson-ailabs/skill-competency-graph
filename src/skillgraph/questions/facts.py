"""Writes query reports as fact lines that name each entity by an ID marker (ADR-0012)."""

import re
from collections.abc import Callable, Mapping, Sequence

from skillgraph.domain import Course, ProficiencyLevel
from skillgraph.queries.gaps import Gap
from skillgraph.queries.reports import (
    CourseReport,
    GapReport,
    PathReport,
    RoleReport,
    TransferReport,
)
from skillgraph.queries.transfer import Transfer
from skillgraph.questions.request import Report
from skillgraph.tuning import MAX_LISTED_ITEMS, GapFactor

_FACTOR_REASONS: dict[GapFactor, str] = {
    "unlocked_gaps": "other gaps need it first",
    "role_specificity": "few other roles need it",
    "skill_relatedness": "it belongs to the core of the role",
    "sdfe_priority": "it is an SDFE priority skill",
}


MARKER = re.compile(r"\[\[([^\[\]]+)\]\]")


def mark(entity_id: str) -> str:
    """Returns the marker that stands for the entity in a fact or an answer."""
    return f"[[{entity_id}]]"


def render_markdown_bold(name: str) -> str:
    """Returns the name in Markdown bold."""
    return f"**{name}**"


def build_fact_text(reports: Sequence[Report], render_name: Callable[[str], str]) -> str:
    """Returns the fact lines of the reports, with each entity's rendered name."""
    facts = "\n".join(build_facts(reports))
    return put_names(facts, get_names(reports), render_name)


def put_names(text: str, names: Mapping[str, str], render_name: Callable[[str], str]) -> str:
    """Returns the text with each marker replaced by the entity's rendered name."""
    return MARKER.sub(lambda marker: render_name(names[marker[1]]), text)


def get_names(reports: Sequence[Report]) -> dict[str, str]:
    """Returns the name of every entity that the reports hold, by ID."""
    names: dict[str, str] = {}
    for report in reports:
        names |= report.names

    return names


def build_facts(reports: Sequence[Report]) -> list[str]:
    """Returns the fact lines of the reports."""
    facts: list[str] = []
    for report in reports:
        match report:
            case RoleReport():
                facts += _build_role_facts(report)

            case PathReport():
                facts += _build_path_facts(report) + _build_plan_facts(report)

            case GapReport():
                facts += _build_gap_facts(report)

            case CourseReport():
                facts += _build_course_facts(report)

            case TransferReport():
                facts += _build_transfer_facts(report)

    return facts


def _build_role_facts(report: RoleReport) -> list[str]:
    facts = [f"{mark(report.role_id)} requires these skills:"]
    for requirement in report.requirements:
        level = _format_level(requirement.proficiency_level)
        facts.append(f"- {mark(requirement.skill_id)}{level}")

    return facts


def _build_path_facts(report: PathReport) -> list[str]:
    role = mark(report.role_id)
    facts = _build_learner_facts(report.learner_skill_ids)
    if not report.path.steps:
        return [*facts, f"The learner already has every skill that {role} requires."]

    facts.append(f"Learning path to {role}, in order:")
    for number, step in enumerate(report.path.steps, start=1):
        reasons = []
        if step.is_gap:
            reasons.append(f"{role} requires it{_format_level(step.proficiency_level)}")
        if step.needed_for:
            reasons.append(f"it is a hard prerequisite of {_format_marks(step.needed_for)}")

        facts.append(f"{number}. {mark(step.skill_id)}: {'; '.join(reasons)}")

    facts.append(
        "Only a hard prerequisite fixes the order of two steps. "
        "Any other order follows difficulty and the required level, not a prerequisite."
    )
    for edge in report.path.recommendations:
        facts.append(
            f"{mark(edge.prerequisite_id)} would help before {mark(edge.skill_id)}. "
            "It is a soft prerequisite: a suggestion, not a requirement."
        )

    return facts


def _build_plan_facts(report: PathReport) -> list[str]:
    if not report.path.steps:
        return []

    plan = report.course_plan
    facts = [f"Course plan with the fewest total hours ({plan.total_hours} hours):"]
    for plan_course in plan.courses:
        course = _format_course(plan_course.course)
        facts.append(f"- {course} covers {_format_marks(plan_course.skill_ids)}")

    if plan.skill_ids_without_course:
        facts.append(f"No course teaches {_format_marks(plan.skill_ids_without_course)}.")
    if plan.skill_ids_with_easier_course:
        easier_skills = _format_marks(plan.skill_ids_with_easier_course)
        facts.append(f"Only a course easier than needed covers {easier_skills}.")
    if not plan.is_optimal:
        facts.append("The plan may not be the shortest, because the search hit its time limit.")

    facts.append("The fastest path means the fewest total course hours.")
    return facts


def _build_gap_facts(report: GapReport) -> list[str]:
    role = mark(report.role_id)
    gaps = report.analysis.gaps
    facts = _build_learner_facts(report.learner_skill_ids)
    if not gaps:
        return [*facts, f"The learner has every skill that {role} requires."]

    facts.append(f"Skill gaps for {role}, the most important first:")
    for number, gap in enumerate(gaps[:MAX_LISTED_ITEMS], start=1):
        facts.append(f"{number}. {mark(gap.skill_id)}: {_format_gap_reasons(gap)}")
        if gap.missing_prerequisite_ids:
            missing = _format_marks(gap.missing_prerequisite_ids)
            facts.append(f"   Hard prerequisites that the learner must learn first: {missing}")

        courses = report.courses_by_gap[gap.skill_id]
        if courses:
            facts.append(f"   Courses: {_format_courses(courses)}")
        else:
            facts.append("   No course teaches it.")

    return facts + _build_more_facts(len(gaps))


def _format_gap_reasons(gap: Gap) -> str:
    factors = [factor for factor in gap.factors if factor.contribution > 0]
    if not factors:
        return "no factor sets it apart"

    factors.sort(key=lambda factor: factor.contribution, reverse=True)
    return "; ".join(_FACTOR_REASONS[factor.factor] for factor in factors)


def _build_course_facts(report: CourseReport) -> list[str]:
    skill = mark(report.skill_id)
    if not report.courses:
        return [f"No course teaches {skill}."]

    facts = [f"Courses that teach {skill}, the best first:"]
    for number, course in enumerate(report.courses[:MAX_LISTED_ITEMS], start=1):
        facts.append(f"{number}. {_format_course(course)}")

    return facts + _build_more_facts(len(report.courses))


def _build_transfer_facts(report: TransferReport) -> list[str]:
    source = report.source_economy
    target = report.target_economy
    analysis = report.analysis
    if not analysis.has_economy_data:
        return [f"The graph has no {source} skills or no {target} roles to compare."]

    if analysis.label_fallback:
        labels = ", ".join(
            f"{mark(skill.id)} ({skill.transferability or 'no label'})"
            for skill in analysis.label_fallback[:MAX_LISTED_ITEMS]
        )
        return [
            f"No {source} skill has evidence in the {target} economy in the graph.",
            f"By their general transferability label only, not specific to {target}: {labels}",
            *_build_more_facts(len(analysis.label_fallback)),
        ]

    facts = [f"{source} skills that transfer to {target}, the best first:"]
    for number, transfer in enumerate(analysis.transfers[:MAX_LISTED_ITEMS], start=1):
        evidence = _format_transfer_evidence(transfer, target, analysis.target_role_count)
        facts.append(f"{number}. {mark(transfer.skill_id)}: {evidence}")

    return facts + _build_more_facts(len(analysis.transfers))


def _format_transfer_evidence(transfer: Transfer, target: str, target_role_count: int) -> str:
    evidence = []
    if transfer.role_ids:
        roles = _format_marks(transfer.role_ids)
        evidence.append(
            f"required by {len(transfer.role_ids)} of the {target_role_count} {target} roles: "
            f"{roles}"
        )
    if transfer.track_ids:
        evidence.append(f"in a {target} track: {_format_marks(transfer.track_ids)}")
    if transfer.target_skill_ids:
        target_skills = _format_marks(transfer.target_skill_ids)
        evidence.append(f"a prerequisite of a {target} skill: {target_skills}")

    return "; ".join(evidence)


def _build_learner_facts(learner_skill_ids: Sequence[str]) -> list[str]:
    if not learner_skill_ids:
        return ["The learner named no skills of their own."]

    skills = _format_marks(learner_skill_ids[:MAX_LISTED_ITEMS])
    facts = [f"The learner has these skills, which the analysis already counts: {skills}"]
    return facts + _build_more_facts(len(learner_skill_ids))


def _build_more_facts(count: int) -> list[str]:
    if count <= MAX_LISTED_ITEMS:
        return []

    return [f"The list above leaves out {count - MAX_LISTED_ITEMS} more."]


def _format_level(level: ProficiencyLevel | None) -> str:
    if level is None:
        return ""

    return f" at level {level}"


def _format_marks(entity_ids: Sequence[str]) -> str:
    return ", ".join(mark(entity_id) for entity_id in entity_ids)


def _format_course(course: Course) -> str:
    details = [course.provider, f"{course.duration_hours} hours"]
    if course.is_sfc_funded is not None:
        details.append("SFC-funded" if course.is_sfc_funded else "not SFC-funded")

    return f"{mark(course.id)} ({', '.join(details)})"


def _format_courses(courses: Sequence[Course]) -> str:
    course_list = ", ".join(_format_course(course) for course in courses[:MAX_LISTED_ITEMS])
    if len(courses) <= MAX_LISTED_ITEMS:
        return course_list

    return f"{course_list}, and {len(courses) - MAX_LISTED_ITEMS} more"
