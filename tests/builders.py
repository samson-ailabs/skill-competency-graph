from skillgraph.domain import Prerequisite, PrerequisiteStrength, RoleRequirement

ROLE_ID = "R0"


def require(*skill_ids: str) -> list[RoleRequirement]:
    return [RoleRequirement(role_id=ROLE_ID, skill_id=skill_id) for skill_id in skill_ids]


def prerequisite(before: str, after: str, strength: PrerequisiteStrength = "hard") -> Prerequisite:
    return Prerequisite(prerequisite_id=before, skill_id=after, strength=strength)
