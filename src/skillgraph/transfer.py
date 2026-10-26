"""Ranks the skills of one economy by how well they transfer to another (ADR-0008)."""

from typing import NamedTuple

from skillgraph.domain import EconomyEvidence, Skill


class Transfer(NamedTuple):
    """A skill with the graph facts that tie it to the target economy."""

    skill_id: str
    role_share: float
    role_ids: tuple[str, ...]
    track_ids: tuple[str, ...]
    target_skill_ids: tuple[str, ...]


class TransferAnalysis(NamedTuple):
    """The skills with graph evidence, or else the skills ranked by their source label."""

    has_economy_data: bool
    transfers: list[Transfer]
    target_role_count: int
    label_fallback: list[Skill]


def rank_transferable_skills(evidence: EconomyEvidence) -> TransferAnalysis:
    """Returns the source skills with evidence in the target economy, the best first."""
    if not evidence.source_skills or not evidence.target_role_count:
        return TransferAnalysis(
            has_economy_data=False,
            transfers=[],
            target_role_count=evidence.target_role_count,
            label_fallback=[],
        )

    transfers = []
    for skill in evidence.source_skills:
        transfer = _build_transfer(skill.id, evidence)
        if transfer.role_ids or transfer.track_ids or transfer.target_skill_ids:
            transfers.append(transfer)

    skills_by_id = {skill.id: skill for skill in evidence.source_skills}
    transfers.sort(key=lambda transfer: _build_rank_key(transfer, skills_by_id[transfer.skill_id]))

    label_fallback = []
    if not transfers:
        label_fallback = sorted(
            evidence.source_skills,
            key=lambda skill: (-skill.transferability_rank, skill.name, skill.id),
        )

    return TransferAnalysis(
        has_economy_data=True,
        transfers=transfers,
        target_role_count=evidence.target_role_count,
        label_fallback=label_fallback,
    )


def _build_transfer(skill_id: str, evidence: EconomyEvidence) -> Transfer:
    role_ids = evidence.target_role_ids_by_skill.get(skill_id, frozenset())
    track_ids = evidence.target_track_ids_by_skill.get(skill_id, frozenset())
    target_skill_ids = evidence.target_skill_ids_by_skill.get(skill_id, frozenset())

    return Transfer(
        skill_id,
        len(role_ids) / evidence.target_role_count,
        tuple(sorted(role_ids)),
        tuple(sorted(track_ids)),
        tuple(sorted(target_skill_ids)),
    )


def _build_rank_key(transfer: Transfer, skill: Skill) -> tuple[float, int, int, int, str, str]:
    # Roles that need the skill are direct evidence; tracks and prerequisites only break ties.
    return (
        -transfer.role_share,
        -len(transfer.track_ids),
        -len(transfer.target_skill_ids),
        -skill.transferability_rank,
        skill.name,
        skill.id,
    )
