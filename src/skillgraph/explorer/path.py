"""Turns a learning path into the step list and the nodes and edges that the explorer page draws."""

from dataclasses import dataclass
from typing import Literal

from skillgraph.queries.reports import PathReport
from skillgraph.questions.facts import build_order_rule, build_plan_caveats, build_step_reasons

NodeGroup = Literal["role", "required_step", "prerequisite_step", "suggestion", "course"]
EdgeGroup = Literal["requires", "hard", "soft", "teaches"]


# The views are dataclasses so that pydantic writes them to JSON with their field names.
@dataclass(frozen=True)
class ViewNode:
    """One entity of the path on the page."""

    id: str
    label: str
    group: NodeGroup


@dataclass(frozen=True)
class ViewEdge:
    """One relationship on the page, from the earlier entity to the later one."""

    start_id: str
    end_id: str
    group: EdgeGroup


@dataclass(frozen=True)
class ViewStep:
    """One step of the path as the page lists it: why it is there and how to learn it."""

    skill_id: str
    name: str
    reasons: list[str]
    courses: list[str]


@dataclass(frozen=True)
class PathView:
    """The learning path as a list of steps and as nodes and edges to draw."""

    title: str
    learner_skill_ids: list[str]
    total_hours: int
    course_count: int
    steps: list[ViewStep]
    suggestions: list[str]
    plan_notes: list[str]
    nodes: list[ViewNode]
    edges: list[ViewEdge]


def build_path_view(report: PathReport) -> PathView:
    """Returns the path as ordered steps and plan notes, and as the nodes and edges to draw."""
    names = report.names
    title = f"Learning path to {names[report.role_id]}"
    steps = _build_steps(report)
    suggestions = [
        f"{names[edge.prerequisite_id]} is a soft prerequisite of {names[edge.skill_id]}"
        for edge in report.path.recommendations
    ]
    plan_notes = _build_plan_notes(report)
    nodes, edges = _build_graph(report)

    return PathView(
        title=title,
        learner_skill_ids=list(report.learner_skill_ids),
        total_hours=report.course_plan.total_hours,
        course_count=len(report.course_plan.courses),
        steps=steps,
        suggestions=suggestions,
        plan_notes=plan_notes,
        nodes=nodes,
        edges=edges,
    )


def _build_steps(report: PathReport) -> list[ViewStep]:
    names = report.names
    courses_by_skill = _list_courses_by_skill(report)
    steps = []
    for step in report.path.steps:
        reasons = build_step_reasons(step, report.role_id, lambda entity_id: names[entity_id])
        courses = courses_by_skill.get(step.skill_id, [])
        steps.append(ViewStep(step.skill_id, names[step.skill_id], reasons, courses))

    return steps


def _list_courses_by_skill(report: PathReport) -> dict[str, list[str]]:
    step_numbers = {step.skill_id: number for number, step in enumerate(report.path.steps, 1)}
    courses_by_skill: dict[str, list[str]] = {}
    for plan_course in report.course_plan.courses:
        course = plan_course.course
        label = f"{course.name} · {course.provider} · {course.duration_hours} hours"

        # One course can cover several steps; its hours count once in the plan.
        for skill_id in plan_course.skill_ids:
            other_numbers = [
                str(step_numbers[other_id])
                for other_id in plan_course.skill_ids
                if other_id != skill_id
            ]
            also_covers = ""
            if other_numbers:
                word = "step" if len(other_numbers) == 1 else "steps"
                also_covers = f" · also covers {word} {', '.join(other_numbers)}"

            courses_by_skill.setdefault(skill_id, []).append(label + also_covers)

    return courses_by_skill


def _build_plan_notes(report: PathReport) -> list[str]:
    if not report.path.steps:
        return []

    plan = report.course_plan
    notes = []
    if plan.is_optimal:
        # ADR-0006
        notes.append(
            "The plan has the fewest total hours, then the fewest courses. A course counts for "
            "a skill when it is at least as hard as the skill, or when no such course exists."
        )

    notes += build_plan_caveats(plan, lambda skill_id: report.names[skill_id])
    if plan.skill_ids_without_course:
        notes.append("The hours leave out the skills that no course teaches.")

    notes.append(build_order_rule(report.path))
    return notes


def _build_graph(report: PathReport) -> tuple[list[ViewNode], list[ViewEdge]]:
    names = report.names
    nodes = {report.role_id: ViewNode(report.role_id, names[report.role_id], "role")}
    edges = []
    for number, step in enumerate(report.path.steps, start=1):
        label = f"{number}. {names[step.skill_id]}"
        group: NodeGroup = "required_step" if step.is_gap else "prerequisite_step"
        nodes[step.skill_id] = ViewNode(step.skill_id, label, group)

        edges += [ViewEdge(step.skill_id, skill_id, "hard") for skill_id in step.needed_for]
        edges += [ViewEdge(step.skill_id, skill_id, "soft") for skill_id in step.helps_before]
        if step.is_gap:
            edges.append(ViewEdge(step.skill_id, report.role_id, "requires"))

    # A suggestion can help several steps, so the node is kept once by its ID.
    for edge in report.path.recommendations:
        skill_id = edge.prerequisite_id
        nodes[skill_id] = ViewNode(skill_id, names[skill_id], "suggestion")
        edges.append(ViewEdge(skill_id, edge.skill_id, "soft"))

    for plan_course in report.course_plan.courses:
        course = plan_course.course
        label = f"{course.name} ({course.duration_hours} h)"
        nodes[course.id] = ViewNode(course.id, label, "course")
        edges += [ViewEdge(course.id, skill_id, "teaches") for skill_id in plan_course.skill_ids]

    return list(nodes.values()), edges
