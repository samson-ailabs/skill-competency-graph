import pytest

from skillgraph.domain import EconomyEvidence, Skill, Transferability
from skillgraph.queries.transfer import TransferAnalysis, rank_transferable_skills


def skill(skill_id: str, transferability: Transferability | None = None) -> Skill:
    return Skill(id=skill_id, name=f"Skill {skill_id}", transferability=transferability)


def analyse(
    skills: list[Skill],
    target_role_count: int = 4,
    role_ids: dict[str, frozenset[str]] | None = None,
    track_ids: dict[str, frozenset[str]] | None = None,
    target_skill_ids: dict[str, frozenset[str]] | None = None,
) -> TransferAnalysis:
    evidence = EconomyEvidence(
        skills, target_role_count, role_ids or {}, track_ids or {}, target_skill_ids or {}
    )
    return rank_transferable_skills(evidence)


def get_transfer_ids(analysis: TransferAnalysis) -> list[str]:
    return [transfer.skill_id for transfer in analysis.transfers]


def test_share_of_target_roles_ranks_the_skills() -> None:
    role_ids = {"K1": frozenset({"R1"}), "K2": frozenset({"R1", "R2", "R3"})}

    analysis = analyse([skill("K1"), skill("K2")], role_ids=role_ids)

    assert get_transfer_ids(analysis) == ["K2", "K1"]
    assert analysis.transfers[0].role_share == 3 / 4
    assert analysis.transfers[0].role_ids == ("R1", "R2", "R3")


def test_tracks_then_prerequisites_break_ties_in_role_share() -> None:
    role_ids = {skill_id: frozenset({"R1"}) for skill_id in ("K1", "K2", "K3")}

    analysis = analyse(
        [skill("K1"), skill("K2"), skill("K3")],
        role_ids=role_ids,
        track_ids={"K3": frozenset({"T1"})},
        target_skill_ids={"K2": frozenset({"K9"})},
    )

    assert get_transfer_ids(analysis) == ["K3", "K2", "K1"]


def test_label_breaks_the_remaining_ties() -> None:
    role_ids = {"K1": frozenset({"R1"}), "K2": frozenset({"R1"})}

    analysis = analyse([skill("K1", "Low"), skill("K2", "High")], role_ids=role_ids)

    assert get_transfer_ids(analysis) == ["K2", "K1"]


@pytest.mark.parametrize(
    ("track_ids", "target_skill_ids"),
    [({"K2": frozenset({"T1"})}, {}), ({}, {"K2": frozenset({"K9"})})],
)
def test_evidence_without_roles_is_weaker_but_still_evidence(
    track_ids: dict[str, frozenset[str]], target_skill_ids: dict[str, frozenset[str]]
) -> None:
    analysis = analyse(
        [skill("K1"), skill("K2")],
        role_ids={"K1": frozenset({"R1"})},
        track_ids=track_ids,
        target_skill_ids=target_skill_ids,
    )

    assert get_transfer_ids(analysis) == ["K1", "K2"]
    assert analysis.transfers[1].role_share == 0.0


def test_no_evidence_falls_back_to_the_label_in_its_own_list() -> None:
    skills = [skill("K1", "Low"), skill("K2"), skill("K3", "High"), skill("K4", "Medium")]

    analysis = analyse(skills)

    assert analysis.has_economy_data
    assert analysis.transfers == []
    assert [fallback.id for fallback in analysis.label_fallback] == ["K3", "K4", "K1", "K2"]


def test_skills_with_evidence_leave_the_fallback_empty() -> None:
    analysis = analyse([skill("K1", "High")], role_ids={"K1": frozenset({"R1"})})

    assert analysis.label_fallback == []


@pytest.mark.parametrize(("skills", "target_role_count"), [([], 4), ([skill("K1")], 0)])
def test_economy_without_skills_or_roles_has_no_data(
    skills: list[Skill], target_role_count: int
) -> None:
    analysis = analyse(skills, target_role_count=target_role_count)

    assert not analysis.has_economy_data
