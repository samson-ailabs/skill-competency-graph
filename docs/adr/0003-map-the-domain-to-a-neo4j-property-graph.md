---
status: accepted
date: 2026-10-25
---

# Map the domain model to a Neo4j property graph

## Context and Problem Statement

The domain model has five entity types (sector, track, skill, role, course) and the relations between them. The assignment requires five relationship types:

* a sector has a track,
* a track contains a skill,
* a skill is required by a role,
* a skill is a prerequisite of a skill,
* a course teaches a skill.

In the full framework, a role needs a skill at a proficiency level, and a role belongs to a sector and, optionally, a track. How do entities, relations and attributes appear in Neo4j?

## Considered Options

* One node per entity, one relationship per relation, with the relation's attributes on the relationship
* Relations as nodes of their own, such as a requirement node between a role and a skill
* One node per skill and proficiency level

## Decision Outcome

Chosen option: "One node per entity, one relationship per relation", because it is the plain property-graph form of the domain model. The assignment's questions become short traversals.

* **Labels** are the entity types: `Sector`, `Track`, `Skill`, `Role`, `Course`.
* **Relationships** point from the subject to the object. The five assignment relations use the assignment's names:
  * `(:Sector)-[:HAS]->(:Track)`
  * `(:Track)-[:CONTAINS]->(:Skill)`
  * `(:Skill)-[:REQUIRED_BY]->(:Role)`
  * `(:Skill)-[:PREREQUISITE_OF]->(:Skill)`, from the skill that comes first
  * `(:Course)-[:TEACHES]->(:Skill)`
  * `(:Role)-[:IN_SECTOR]->(:Sector)` and `(:Role)-[:IN_TRACK]->(:Track)`, from the domain model. A role keeps its own link to its sector, because its track is optional.
* **A reference to another entity is a relationship, not a property.** For example, a track's sector becomes `HAS`.
* **The proficiency level** is a property of `REQUIRED_BY`. It keeps the source value: a number from 1 to 6, or a word from Basic to Advanced. A query compares levels only on the same scale. The prerequisite note is a property of `PREREQUISITE_OF`.
* **Optional attributes** are properties. A missing property means that the source does not give the attribute.
* **Economy** is a property of sectors, skills and roles. It has three values, so a filter on the property is enough.
* **Every label has a uniqueness constraint on `id`.** The constraint gives an index and blocks duplicate nodes. Loading merges nodes and relationships on their keys, so a second load gives the same graph.
* **Property names use the same snake_case names as the code and the documentation.** This departs from the Cypher style guide, which suggests camelCase. One name per field avoids a renaming layer and the mistakes it causes. Labels and relationship types follow the style guide.
* **Learners are not stored.** A learner profile is the input of a query, as the assignment defines it.

### Consequences

* Good, because each assignment question is a short path through named relationships.
* Good, because loading twice gives the same graph.
* Good, because the schema can take the full framework: levels sit on existing relationships, and missing attributes need no placeholder values.
* Bad, because a relationship cannot be the end of another relationship. If a requirement later needs its own links, such as to the source that stated it, the requirement must become a node.
* Bad, because property names do not follow the Cypher style guide, so a Neo4j user may expect other names.
* Bad, because the proficiency level mixes numbers and words in one property.

## More Information

**Relations as nodes** would let a requirement carry its own links, such as its source and year. It was rejected because no source supplies such links today, and every query would need one more step.

**A node per skill and level** fits the full framework, which lists knowledge and ability items for each skill at each level. It was rejected because the loaded source gives no content per level. When a source does, each level becomes a node linked to its skill, so that a query still finds a single skill node.

**Stored learners** are the planned extension for a product: a `Learner` node with a `HAS_SKILL` relationship that carries the assessed level and the assessment behind it.
