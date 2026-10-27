from skillgraph.database.fetch import GraphNode, GraphRelationship
from skillgraph.explorer.insights import (
    EconomyRequirements,
    LabelCount,
    SkillDemand,
    build_insights,
)

NODES = [
    GraphNode("Role", "R1", "Data Scientist", {"economy": "Digital"}),
    GraphNode("Role", "R2", "Care Analyst", {"economy": "Care"}),
    GraphNode("Skill", "K1", "Python", {"economy": "Digital", "transferability": "High"}),
    GraphNode("Skill", "K2", "Analytics", {"economy": "Digital", "transferability": "Low"}),
    GraphNode("Skill", "K3", "Care Records", {"economy": "Care"}),
    GraphNode(
        "Course",
        "C1",
        "ML Basics",
        {"duration_hours": 40, "is_sfc_funded": True, "difficulty": "Advanced"},
    ),
    GraphNode("Course", "C2", "SQL", {"duration_hours": 21, "difficulty": "Foundation"}),
    GraphNode("Badge", "B1", "Gold", {}),
]
RELATIONSHIPS = [
    GraphRelationship("REQUIRED_BY", "K1", "R1", {}),
    GraphRelationship("REQUIRED_BY", "K1", "R2", {}),
    GraphRelationship("REQUIRED_BY", "K2", "R1", {}),
    GraphRelationship("REQUIRED_BY", "K3", "R2", {}),
    GraphRelationship("TEACHES", "C1", "K1", {}),
]
INSIGHTS = build_insights(NODES, RELATIONSHIPS)


def test_kinds_follow_the_framework_and_a_new_kind_comes_last() -> None:
    assert [count.label for count in INSIGHTS.kind_counts] == ["Role", "Skill", "Course", "Badge"]


def test_relationships_are_counted_by_type() -> None:
    assert INSIGHTS.relationship_counts == [LabelCount("REQUIRED_BY", 4), LabelCount("TEACHES", 1)]


def test_most_demanded_skill_comes_first_and_ties_go_by_name() -> None:
    assert INSIGHTS.top_skills == [
        SkillDemand("K1", "Python", "Digital", 2),
        SkillDemand("K2", "Analytics", "Digital", 1),
        SkillDemand("K3", "Care Records", "Care", 1),
    ]


def test_top_list_never_cuts_through_a_tie() -> None:
    skills = [GraphNode("Skill", f"K{number:02}", f"Skill {number:02}", {}) for number in range(12)]
    requirements = [GraphRelationship("REQUIRED_BY", skill.id, "R1", {}) for skill in skills]
    lone_skill = GraphNode("Skill", "K99", "Skill 99", {})
    roles = [GraphNode("Role", f"R{number}", f"Role {number}", {}) for number in range(1, 3)]
    requirements += [GraphRelationship("REQUIRED_BY", skills[0].id, "R2", {})]

    insights = build_insights([*skills, lone_skill, *roles], requirements)

    assert len(insights.top_skills) == 12
    assert insights.top_skills[0].skill_id == "K00"


def test_economy_matrix_holds_every_pair_with_zeros() -> None:
    assert INSIGHTS.economies == ["Digital", "Care"]
    assert INSIGHTS.economy_requirements == [
        EconomyRequirements("Digital", "Digital", 2),
        EconomyRequirements("Digital", "Care", 1),
        EconomyRequirements("Care", "Digital", 0),
        EconomyRequirements("Care", "Care", 1),
    ]


def test_transferability_goes_from_high_to_low_with_unknown_last() -> None:
    assert INSIGHTS.transferability_counts == [
        LabelCount("High", 1),
        LabelCount("Low", 1),
        LabelCount("unknown", 1),
    ]


def test_course_summary_counts_funding_hours_and_skills_without_a_course() -> None:
    courses = INSIGHTS.courses

    assert (courses.course_count, courses.sfc_funded_count) == (2, 1)
    assert (courses.median_hours, courses.shortest_hours, courses.longest_hours) == (30.5, 21, 40)
    assert courses.skill_count_without_course == 2
    assert courses.difficulty_counts == [LabelCount("Foundation", 1), LabelCount("Advanced", 1)]


def test_graph_without_courses_has_an_empty_summary() -> None:
    insights = build_insights([], [])

    assert (insights.courses.course_count, insights.courses.median_hours) == (0, 0)
    assert insights.top_skills == []
