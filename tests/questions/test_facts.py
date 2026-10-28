import pytest
from rich.text import Text

from skillgraph.domain import Course, Prerequisite, Skill
from skillgraph.queries.courses import CoursePlan, PlanCourse
from skillgraph.queries.gaps import FactorScore, Gap, GapAnalysis
from skillgraph.queries.paths import LearningPath, OrderFactor, PathStep
from skillgraph.queries.reports import CourseReport, GapReport, PathReport, TransferReport
from skillgraph.queries.transfer import TransferAnalysis
from skillgraph.questions.facts import build_facts, build_terminal_markup
from skillgraph.tuning import MAX_LISTED_ITEMS

COURSE = Course(id="C1", name="ML Basics", provider="NUS", duration_hours=40, is_sfc_funded=True)
PATH = LearningPath(
    steps=[
        PathStep("K1", is_gap=False, proficiency_level=None, needed_for=("K2",), helps_before=()),
        PathStep("K2", is_gap=True, proficiency_level=3, needed_for=(), helps_before=()),
    ],
    recommendations=[Prerequisite(prerequisite_id="K0", skill_id="K2", strength="soft")],
    order_factors=("level", "name"),
)
GAP = Gap(
    "K2",
    score=0.8,
    factors=(
        FactorScore("role_specificity", value=0.2, contribution=0.2),
        FactorScore("unlocked_gaps", value=1.0, contribution=0.6),
        FactorScore("sdfe_priority", value=0.0, contribution=0.0),
    ),
    missing_prerequisite_ids=("K1",),
)
PLAN = CoursePlan(
    courses=[PlanCourse(COURSE, ("K2",))],
    total_hours=40,
    skill_ids_without_course=["K1"],
    skill_ids_with_easier_course=[],
    is_optimal=True,
)


def path_report(path: LearningPath = PATH) -> PathReport:
    return PathReport("R1", ("K9",), path, PLAN, {})


def test_path_step_says_why_it_is_on_the_path() -> None:
    facts = build_facts([path_report()])

    assert "1. [[K1]]: it is a hard prerequisite of [[K2]]" in facts
    assert "2. [[K2]]: [[R1]] requires it at level 3" in facts


def test_path_step_names_the_later_step_that_it_is_a_soft_prerequisite_of() -> None:
    path = LearningPath(
        steps=[
            PathStep(
                "K1", is_gap=True, proficiency_level=None, needed_for=(), helps_before=("K2",)
            ),
            PathStep("K2", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
        ],
        recommendations=[],
        order_factors=("name",),
    )

    facts = build_facts([path_report(path)])

    assert "1. [[K1]]: [[R1]] requires it; it is a soft prerequisite of [[K2]]" in facts


@pytest.mark.parametrize(
    ("factors", "order_factor_text"),
    [
        (("name",), "the skill name"),
        (("difficulty", "name"), "difficulty, then the skill name"),
        (
            ("difficulty", "level", "name"),
            "difficulty, then the required level, then the skill name",
        ),
    ],
)
def test_order_rule_names_the_order_factors_of_the_path(
    factors: tuple[OrderFactor, ...], order_factor_text: str
) -> None:
    path = PATH._replace(order_factors=factors)

    facts = "\n".join(build_facts([path_report(path)]))

    assert f"Any other order follows {order_factor_text}, not a prerequisite." in facts


def test_path_names_the_steps_that_no_prerequisite_places() -> None:
    path = LearningPath(
        steps=[
            PathStep("K1", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
            PathStep(
                "K2", is_gap=True, proficiency_level=None, needed_for=(), helps_before=("K4",)
            ),
            PathStep("K3", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
            PathStep("K4", is_gap=True, proficiency_level=None, needed_for=(), helps_before=()),
        ],
        recommendations=[],
        order_factors=("difficulty", "name"),
    )

    facts = build_facts([path_report(path)])

    assert (
        "No prerequisite on the path places these steps; their order follows difficulty, then "
        "the skill name: "
        "[[K1]], [[K3]]."
    ) in facts


def test_path_says_that_only_a_hard_prerequisite_must_come_first() -> None:
    facts = "\n".join(build_facts([path_report()]))

    assert "A hard prerequisite must come before its skill." in facts
    assert "A soft prerequisite on the path comes before its skill too, but only as a" in facts
    assert "[[K0]] would help before [[K2]]. It is a soft prerequisite" in facts


def test_path_lists_the_course_plan_and_the_skills_without_a_course() -> None:
    facts = build_facts([path_report()])

    assert "- [[C1]] (NUS, 40 hours, SFC-funded) covers [[K2]]" in facts
    assert "No course teaches [[K1]]." in facts


def test_path_lists_the_skills_of_the_learner() -> None:
    facts = build_facts([path_report()])

    assert facts[0] == "The learner already has these skills: [[K9]]"


def test_empty_path_says_that_the_learner_has_every_skill() -> None:
    path = LearningPath(steps=[], recommendations=[], order_factors=("name",))

    facts = build_facts([path_report(path)])

    assert facts[-1] == "The learner already has every skill that [[R1]] requires."


def test_gap_gives_its_reasons_and_its_missing_prerequisites() -> None:
    report = GapReport("R1", (), GapAnalysis([GAP], []), {"K2": []}, {})

    facts = build_facts([report])

    assert "1. [[K2]]: other gaps need it first; few other roles need it" in facts
    assert "   Hard prerequisites that the learner must learn first: [[K1]]" in facts
    assert "   No course teaches it." in facts


def test_long_course_list_says_how_many_it_leaves_out() -> None:
    courses = [COURSE.model_copy(update={"id": f"C{number}"}) for number in range(7)]

    facts = build_facts([CourseReport("K2", courses, {})])

    assert len([fact for fact in facts if fact[0].isdigit()]) == 5
    assert "The list above leaves out 2 more." in facts


@pytest.mark.parametrize(
    "report",
    [
        CourseReport("K2", [COURSE], {}),
        GapReport("R1", (), GapAnalysis([GAP], []), {"K2": [COURSE]}, {}),
    ],
)
def test_course_list_says_how_its_courses_are_ranked(report: CourseReport | GapReport) -> None:
    facts = build_facts([report])

    assert facts[-1].startswith("Courses that are not easier than the skill come first")


def test_gap_list_states_no_course_rank_when_no_listed_gap_has_a_course() -> None:
    gaps = [GAP._replace(skill_id=f"K{number}") for number in range(MAX_LISTED_ITEMS + 1)]
    courses_by_gap: dict[str, list[Course]] = {gap.skill_id: [] for gap in gaps}
    courses_by_gap[gaps[-1].skill_id] = [COURSE]

    facts = build_facts([GapReport("R1", (), GapAnalysis(gaps, []), courses_by_gap, {})])

    assert not any(fact.startswith("Courses that are not easier") for fact in facts)


def test_transfer_without_evidence_marks_the_labels_as_not_specific() -> None:
    analysis = TransferAnalysis(
        has_economy_data=True,
        transfers=[],
        target_role_count=3,
        label_fallback=[Skill(id="K1", name="Data Analytics", transferability="High")],
    )

    facts = build_facts([TransferReport("Digital", "Green", analysis, {})])

    assert facts == [
        "No Digital skill has evidence in the Green economy in the graph.",
        "By their general transferability label only, not specific to Green: [[K1]] (High)",
    ]


MARKUP_NAMES = {"ROL-01": "Data Scientist", "SKL-01": "Python [beta]"}


def _render(facts: list[str]) -> Text:
    return Text.from_markup(build_terminal_markup(facts, MARKUP_NAMES))


def _style_of(text: Text, phrase: str) -> str:
    start = text.plain.index(phrase)
    styles = [str(span.style) for span in text.spans if span.start <= start < span.end]
    return " ".join(styles)


def test_a_heading_after_other_lines_gets_a_blank_line_before_it() -> None:
    text = _render(["Intro.", "Learning path to [[ROL-01]], in order:", "1. [[SKL-01]]: needed"])

    assert text.plain.split("\n") == [
        "Intro.",
        "",
        "Learning path to Data Scientist, in order:",
        "1. Python [beta]: needed",
    ]


def test_headings_are_bold_and_coloured() -> None:
    text = _render(["Learning path to [[ROL-01]], in order:"])

    assert "bold cyan" in _style_of(text, "Learning path")


def test_names_are_bold_and_keep_their_brackets() -> None:
    text = _render(["1. [[SKL-01]]: needed"])

    assert "bold" in _style_of(text, "Python [beta]")


def test_brackets_in_plain_text_are_kept() -> None:
    text = _render(["- Course (ACME [x]) covers [[SKL-01]]"])

    assert text.plain == "- Course (ACME [x]) covers Python [beta]"


def test_a_note_after_a_list_is_dim() -> None:
    text = _render(["Path:", "1. [[SKL-01]]: needed", "A note on the order."])

    assert "dim" in _style_of(text, "A note")


def test_an_indented_detail_of_an_item_is_plain() -> None:
    text = _render(["Gaps:", "1. [[SKL-01]]: needed", "   Courses: none yet"])

    assert _style_of(text, "Courses") == ""


def test_a_line_after_a_new_heading_is_plain_again() -> None:
    text = _render(["Path:", "1. [[SKL-01]]: needed", "Plan:", "No course teaches it."])

    assert _style_of(text, "No course") == ""


def test_a_line_before_any_list_is_plain() -> None:
    text = _render(["The learner already has every skill that [[ROL-01]] requires."])

    assert _style_of(text, "The learner") == ""
