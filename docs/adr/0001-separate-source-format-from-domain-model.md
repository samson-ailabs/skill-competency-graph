---
status: accepted
date: 2026-10-25
---

# Separate the source format from the domain model

## Context and Problem Statement

The assignment provides one curated JSON file. A real product loads the full SkillsFuture framework, which has more sectors and roles and comes in other formats, and it can add sources such as a course catalogue. The sample file also differs from its own documentation: some documented fields are missing, and some values are not documented. If the code models the domain directly on this file, every new source or format change reaches the queries. How do we keep the domain stable while the sources change?

## Considered Options

* A validated source model per source format, a canonical domain model, and a build step from one to the other
* A lighter variant: the source as typed dictionaries with no runtime checks, built straight into the domain model
* Load the raw file into Neo4j and transform it there with Cypher
* One model that mirrors the sample file, with field aliases for our own names
* Plain dictionaries from the file, with no model

## Decision Outcome

Chosen option: "A validated source model per source format, a canonical domain model, and a build step", because it is the standard way to keep an external format out of the domain, and the graph and the queries depend only on the domain model.

* The source model describes the file as it is, with its own field names. It checks the shape and the ID conventions of that source, and it rejects unknown fields.
* The domain model uses the project glossary. Its value sets cover the documented domain, not only the values in one file. It checks that every reference resolves.
* The build step renames fields and turns relations that the file embeds in records into explicit relation records.
* Both models use frozen pydantic models. For the domain model, pydantic holds the invariants (value sets, references) with little code; code that uses the domain model does not validate again.

The lighter variant was rejected because it ignores unknown fields and reports missing ones as bare key errors, so a change in a source's shape goes unnoticed. Transforming inside Neo4j was rejected because it validates weakly, ties the transformation to the database, and needs a running database for every test.

### Consequences

* Good, because a new source or a new version of the framework needs a new source model and build step, not changes to the graph or the queries.
* Good, because source problems and domain problems fail in different places, with clear errors.
* Good, because the build step and the domain checks run in unit tests without a database.
* Bad, because each entity is described twice, once for the source and once for the domain.
