---
status: accepted
date: 2026-10-25
---

# Base the domain model on the Skills Framework, with sample-only concepts as optional extensions

## Context and Problem Statement

The curated sample and the public SkillsFuture Skills Framework differ in both directions. The framework has something that the sample lacks: a job role requires each skill at a proficiency level. The sample has concepts that the framework lacks: skill-to-skill prerequisites, skill difficulty, role seniority, course difficulty and funding, and course-to-skill links. Economy, priority skills and transferability come from the Skills Demand for the Future Economy report, a separate source. The assignment's queries use several of these sample-only concepts. What defines the domain model?

## Considered Options

* The framework defines the core, and sample-only concepts are optional extensions
* The sample defines the domain
* Only the framework defines the domain

## Decision Outcome

Chosen option: "The framework defines the core, and sample-only concepts are optional extensions", because the model then holds for the full framework and still supports the queries that the assignment asks for.

* A role requirement has an optional proficiency level, and no importance: the sample documents importance but its data has none, and the framework has none.
* A role belongs to an optional track, as in the framework. The sample's link from a track to the skills it contains is a relation that a source may provide.
* Skill difficulty, economy, transferability and priority, role seniority and economy, sector economy, and course difficulty and funding are optional.
* Prerequisites and course-to-skill links are relations that a source may or may not provide.

If the sample defined the domain, data from the full framework would fail to load, because it lacks attributes that the sample requires. If only the framework defined the domain, the model would lose the prerequisites and the economy data that the learning path and the transferability queries need.

### Consequences

* Good, because a source for the full framework fits the model without changes.
* Good, because a missing attribute is explicit, so a query can say that the data does not tell, instead of guessing.
* Bad, because every query that uses an optional attribute must handle its absence.
* Bad, because the model does not record which source supplied an attribute.
* Bad, because a learner profile lists skills without levels. When a source gives levels, a gap also includes a skill that the learner has below the required level, so the profile then needs levels too.

## More Information

Two design choices follow from this decision:

* **Where the proficiency level lives.** The domain keeps one skill per unique skill and puts the level on the role requirement. The alternative, one node per skill and level as the framework codes them, puts the learning order into the graph but multiplies the skill nodes by the number of levels. The graph schema decides how levels appear in the database.
* **How optional attributes are stored.** They are optional fields on the entities. Separate annotation records that name their source and year would keep the provenance of each attribute. They wait until a second source supplies these attributes. Default values for missing attributes were rejected because they guess.
