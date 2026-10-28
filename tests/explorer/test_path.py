from skillgraph.domain import Course, Prerequisite
from skillgraph.explorer.path import ViewEdge, ViewNode, ViewStep, build_path_view
from skillgraph.queries.courses import CoursePlan, PlanCourse
from skillgraph.queries.paths import LearningPath, PathStep
from skillgraph.queries.reports import PathReport

NAMES = {
    "R1": "Data Scientist",
    "K0": "Python",
    "K1": "Statistics",
    "K2": "SQL",
    "K3": "Machine Learning",
    "K4": "Linear Algebra",
}
# Statistics is only a prerequisite; Machine Learning needs it, and SQL stands alone.
PATH = LearningPath(
    steps=[
        PathStep("K1", is_gap=False, proficiency_level=None, needed_for=("K3",), helps_before=()),
        PathStep("K2", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
        PathStep("K3", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
    ],
    recommendations=[
        Prerequisite(prerequisite_id="K4", skill_id="K1", strength="soft"),
        Prerequisite(prerequisite_id="K4", skill_id="K3", strength="soft"),
    ],
    order_factors=("name",),
)
COURSE = Course(id="C1", name="ML Basics", provider="NUS", duration_hours=40)
PLAN = CoursePlan(
    courses=[PlanCourse(COURSE, ("K1", "K3"))],
    total_hours=40,
    skill_ids_without_course=["K2"],
    skill_ids_with_easier_course=[],
    is_optimal=True,
)
VIEW = build_path_view(PathReport("R1", ("K0",), PATH, PLAN, NAMES))


def test_step_node_shows_its_number_and_kind() -> None:
    assert ViewNode("K1", "1. Statistics", "prerequisite_step") in VIEW.nodes
    assert ViewNode("K3", "3. Machine Learning", "required_step") in VIEW.nodes


def test_every_step_that_the_role_requires_points_to_the_role() -> None:
    path = PATH._replace(steps=[PATH.steps[0]._replace(is_gap=True), *PATH.steps[1:]])

    view = build_path_view(PathReport("R1", ("K0",), path, PLAN, NAMES))

    role_edges = [edge for edge in view.edges if edge.end_id == "R1"]
    assert {edge.start_id for edge in role_edges} == {"K1", "K2", "K3"}


def test_hard_prerequisite_points_to_the_step_that_needs_it() -> None:
    assert ViewEdge("K1", "K3", "hard") in VIEW.edges


def test_step_that_only_a_later_step_needs_does_not_point_to_the_role() -> None:
    role_edges = [edge for edge in VIEW.edges if edge.end_id == "R1"]

    assert {edge.start_id for edge in role_edges} == {"K2", "K3"}


def test_suggestion_shared_by_two_steps_is_one_node() -> None:
    suggestions = [node for node in VIEW.nodes if node.group == "suggestion"]

    assert suggestions == [ViewNode("K4", "Linear Algebra", "suggestion")]
    assert [edge.end_id for edge in VIEW.edges if edge.group == "soft"] == ["K1", "K3"]


def test_course_points_to_each_skill_it_teaches() -> None:
    assert ViewNode("C1", "ML Basics (40 h)", "course") in VIEW.nodes
    assert [edge.end_id for edge in VIEW.edges if edge.group == "teaches"] == ["K1", "K3"]


def test_view_sums_up_the_learner_and_the_plan() -> None:
    assert VIEW.title == "Learning path to Data Scientist"
    assert VIEW.learner_skill_ids == ["K0"]
    assert (VIEW.total_hours, VIEW.course_count) == (40, 1)


def test_step_lists_why_it_is_on_the_path_and_its_courses() -> None:
    assert VIEW.steps[0] == ViewStep(
        "K1",
        "Statistics",
        ["it is a hard prerequisite of Machine Learning"],
        ["ML Basics · NUS · 40 hours · also covers step 3"],
    )
    assert VIEW.steps[1] == ViewStep("K2", "SQL", ["Data Scientist requires it"], [])


def test_step_that_helps_a_later_step_says_so_and_links_to_it() -> None:
    path = LearningPath(
        steps=[
            PathStep(
                "K2", is_gap=True, proficiency_level=None, needed_for=(), helps_before=("K3",)
            ),
            PathStep("K3", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
        ],
        recommendations=[],
        order_factors=("name",),
    )

    plan = CoursePlan([], 0, ["K2", "K3"], [], is_optimal=True)

    view = build_path_view(PathReport("R1", (), path, plan, NAMES))

    assert view.steps[0].reasons == [
        "Data Scientist requires it",
        "it is a soft prerequisite of Machine Learning",
    ]
    assert ViewEdge("K2", "K3", "soft") in view.edges


def test_plan_note_states_the_rule_of_an_optimal_plan() -> None:
    assert VIEW.plan_notes[0] == (
        "The plan has the fewest total hours, then the fewest courses. A course counts for "
        "a skill when it is at least as hard as the skill, or when no such course exists."
    )


def test_plan_note_says_when_the_plan_may_not_be_the_shortest() -> None:
    plan = PLAN._replace(is_optimal=False)

    view = build_path_view(PathReport("R1", ("K0",), PATH, plan, NAMES))

    assert not view.plan_notes[0].startswith("The plan has the fewest")
    assert (
        "The plan may not be the shortest, because the search hit its time limit."
        in view.plan_notes
    )


def test_plan_note_says_that_the_hours_leave_out_skills_without_a_course() -> None:
    assert "No course teaches SQL." in VIEW.plan_notes
    assert "The hours leave out the skills that no course teaches." in VIEW.plan_notes


def test_plan_notes_end_with_the_order_rule_of_the_path() -> None:
    step = PathStep("K2", is_gap=True, proficiency_level=3, needed_for=(), helps_before=())
    path = LearningPath(steps=[step], recommendations=[], order_factors=("level", "name"))
    plan = CoursePlan(
        courses=[],
        total_hours=0,
        skill_ids_without_course=["K2"],
        skill_ids_with_easier_course=[],
        is_optimal=True,
    )

    view = build_path_view(PathReport("R1", ("K0",), path, plan, NAMES))

    assert view.plan_notes[-1].endswith(
        "Any other order follows the required level, then the skill name, not a prerequisite."
    )


def test_plan_note_names_the_skills_with_only_an_easier_course() -> None:
    plan = PLAN._replace(skill_ids_with_easier_course=["K1"])

    view = build_path_view(PathReport("R1", ("K0",), PATH, plan, NAMES))

    assert "Only a course easier than needed covers Statistics." in view.plan_notes


def test_empty_path_has_no_plan_notes() -> None:
    path = LearningPath(steps=[], recommendations=[], order_factors=("name",))
    plan = CoursePlan([], 0, [], [], is_optimal=True)

    assert build_path_view(PathReport("R1", ("K0",), path, plan, NAMES)).plan_notes == []


def test_suggestion_names_the_skill_it_helps() -> None:
    assert VIEW.suggestions == [
        "Linear Algebra is a soft prerequisite of Statistics",
        "Linear Algebra is a soft prerequisite of Machine Learning",
    ]
