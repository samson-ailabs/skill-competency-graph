"""Writes query reports as fact lines that name each entity by an ID marker (ADR-0012)."""

import re
from collections.abc import Callable, Mapping, Sequence

from rich.markup import escape

from skillgraph.domain import Course, ProficiencyLevel
from skillgraph.queries.courses import CoursePlan
from skillgraph.queries.gaps import Gap
from skillgraph.queries.paths import LearningPath, OrderFactor, PathStep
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
    "skill_relatedness": "roles that need it also need this role's other skills",
    "sdfe_priority": "it is an SDFE priority skill",
}
# Mirrors the sort key of rank_courses_for_skill; keep the two in sync.
_COURSE_RANK_RULE = (
    "Courses that are not easier than the skill come first, then SFC-funded courses, "
    "then the fewest hours."
)
_ORDER_FACTOR_WORDS: dict[OrderFactor, str] = {
    "difficulty": "difficulty",
    "level": "the required level",
    "name": "the skill name",
}


MARKER = re.compile(r"\[\[([^\[\]]+)\]\]")
# The rendered name brings its own format, so code removes any emphasis that the LLM puts
# around a single marker.
_EMPHASIS_MARKER = re.compile(rf"(\*\*|\*|__|_)({MARKER.pattern})\1")

# A numbered step, a bullet, or an indented detail of the line above.
_ITEM = re.compile(r"(\d+\. |- |   )")


def mark(entity_id: str) -> str:
    """Returns the marker that stands for the entity in a fact or an answer."""
    return f"[[{entity_id}]]"


def render_markdown_bold(name: str) -> str:
    """Returns the name in Markdown bold."""
    return f"**{name}**"


def put_names(text: str, names: Mapping[str, str], render_name: Callable[[str], str]) -> str:
    """Returns the text with each marker and its emphasis replaced by the rendered name."""
    plain_text = _EMPHASIS_MARKER.sub(r"\2", text)
    return MARKER.sub(lambda marker: render_name(names[marker[1]]), plain_text)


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


def build_terminal_markup(facts: Sequence[str], names: Mapping[str, str]) -> str:
    """Returns the facts as Rich markup: bold names, coloured headings, dim notes after a list."""
    lines: list[str] = []
    has_items = False
    for fact in facts:
        text = _put_markup_names(fact, names)

        if fact.endswith(":"):
            if lines:
                lines.append("")

            lines.append(f"[bold cyan]{text}[/]")
            has_items = False
            continue

        if _ITEM.match(fact):
            has_items = True
            lines.append(text)
            continue

        lines.append(f"[dim]{text}[/]" if has_items else text)

    return "\n".join(lines)


def _put_markup_names(fact: str, names: Mapping[str, str]) -> str:
    # MARKER.split alternates plain text with the entity IDs inside the markers.
    parts = MARKER.split(fact)
    for index, part in enumerate(parts):
        if index % 2:
            parts[index] = f"[bold]{escape(names[part])}[/]"
        else:
            parts[index] = escape(part)

    return "".join(parts)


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
        reasons = build_step_reasons(step, report.role_id, mark)
        facts.append(f"{number}. {mark(step.skill_id)}: {'; '.join(reasons)}")

    facts.append(build_order_rule(report.path))

    step_ids_outside_prerequisites = _find_step_ids_outside_prerequisites(report.path.steps)
    if step_ids_outside_prerequisites:
        facts.append(
            "No prerequisite on the path places these steps; their order follows "
            f"{_join_order_factors(report.path)}: "
            f"{_format_marks(step_ids_outside_prerequisites)}."
        )

    for edge in report.path.recommendations:
        facts.append(
            f"{mark(edge.prerequisite_id)} would help before {mark(edge.skill_id)}. "
            "It is a soft prerequisite: a suggestion, not a requirement."
        )

    return facts


def build_order_rule(path: LearningPath) -> str:
    """Returns how the steps of a path are ordered (ADR-0005)."""
    return (
        "A hard prerequisite must come before its skill. "
        "A soft prerequisite on the path comes before its skill too, but only as a suggestion. "
        f"Any other order follows {_join_order_factors(path)}, not a prerequisite."
    )


def _join_order_factors(path: LearningPath) -> str:
    return ", then ".join(_ORDER_FACTOR_WORDS[factor] for factor in path.order_factors)


def build_step_reasons(step: PathStep, role_id: str, name: Callable[[str], str]) -> list[str]:
    """Returns why the step is on the path, with each entity written by `name`."""
    reasons = []
    if step.is_gap:
        reasons.append(f"{name(role_id)} requires it{_format_level(step.proficiency_level)}")
    if step.needed_for:
        reasons.append(f"it is a hard prerequisite of {_join(step.needed_for, name)}")
    if step.helps_before:
        reasons.append(f"it is a soft prerequisite of {_join(step.helps_before, name)}")

    return reasons


def _find_step_ids_outside_prerequisites(steps: Sequence[PathStep]) -> list[str]:
    dependent_ids: set[str] = set()
    for step in steps:
        dependent_ids.update(step.needed_for, step.helps_before)

    return [
        step.skill_id
        for step in steps
        if not step.needed_for and not step.helps_before and step.skill_id not in dependent_ids
    ]


def _build_plan_facts(report: PathReport) -> list[str]:
    if not report.path.steps:
        return []

    plan = report.course_plan
    facts = [f"Course plan with the fewest total hours ({plan.total_hours} hours):"]
    for plan_course in plan.courses:
        course = _format_course(plan_course.course)
        facts.append(f"- {course} covers {_format_marks(plan_course.skill_ids)}")

    facts += build_plan_caveats(plan, mark)
    facts.append("The fastest path means the fewest total course hours.")
    return facts


def build_plan_caveats(plan: CoursePlan, name: Callable[[str], str]) -> list[str]:
    """Returns what the course plan leaves out or cannot promise, with each skill by `name`."""
    caveats = []
    if plan.skill_ids_without_course:
        caveats.append(f"No course teaches {_join(plan.skill_ids_without_course, name)}.")
    if plan.skill_ids_with_easier_course:
        easier_skills = _join(plan.skill_ids_with_easier_course, name)
        caveats.append(f"Only a course easier than needed covers {easier_skills}.")
    if not plan.is_optimal:
        caveats.append("The plan may not be the shortest, because the search hit its time limit.")

    return caveats


def _join(entity_ids: Sequence[str], name: Callable[[str], str]) -> str:
    return ", ".join(name(entity_id) for entity_id in entity_ids)


def _build_gap_facts(report: GapReport) -> list[str]:
    role = mark(report.role_id)
    gaps = report.analysis.gaps
    facts = _build_learner_facts(report.learner_skill_ids)
    if not gaps:
        return [*facts, f"The learner has every skill that {role} requires."]

    top_gaps = gaps[:MAX_LISTED_ITEMS]
    facts.append(f"Skill gaps for {role}, the most important first:")
    for number, gap in enumerate(top_gaps, start=1):
        facts.append(f"{number}. {mark(gap.skill_id)}: {_format_gap_reasons(gap)}")
        if gap.missing_prerequisite_ids:
            missing = _format_marks(gap.missing_prerequisite_ids)
            facts.append(f"   Hard prerequisites that the learner must learn first: {missing}")

        courses = report.courses_by_gap[gap.skill_id]
        if courses:
            facts.append(f"   Courses: {_format_courses(courses)}")
        else:
            facts.append("   No course teaches it.")

    facts += _build_more_facts(len(gaps))
    if any(report.courses_by_gap[gap.skill_id] for gap in top_gaps):
        facts.append(_COURSE_RANK_RULE)

    return facts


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

    facts += _build_more_facts(len(report.courses))
    facts.append(_COURSE_RANK_RULE)

    return facts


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
    facts = [f"The learner already has these skills: {skills}"]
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
    return _join(entity_ids, mark)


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
