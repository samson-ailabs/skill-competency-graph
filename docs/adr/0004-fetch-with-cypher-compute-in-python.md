---
status: accepted
date: 2026-10-25
---

# Fetch with Cypher, compute in Python

## Context and Problem Statement

The queries of the assignment need two kinds of work. Some work follows relationships: the skills that a role requires, the prerequisite chains that lead to them, the courses that teach them. Other work is an algorithm on the result: an order that respects prerequisites, the course set with the fewest hours, a ranking of gaps with its reasons. Where does each kind of work run?

## Considered Options

* Cypher fetches the part of the graph that a query needs; Python runs the algorithms on domain records
* Cypher does all the work, with procedure libraries such as APOC or Graph Data Science
* Python loads the whole graph into memory, and Neo4j only stores it

## Decision Outcome

Chosen option: "Cypher fetches, Python computes", because each tool does the part it is good at, and the algorithms stay testable without a database.

* Cypher traverses: it follows prerequisite chains of any length and filters by economy close to the data.
* A fetch returns domain records, alone or in plain tuples. The property names in the graph match the domain fields (ADR-0003), so records map one to one.
* A lookup of a role or of skills by ID fails when an ID is unknown. Other fetches take IDs that a lookup has already checked. An empty answer therefore means that the graph has no such facts, never that an ID was wrong.
* The algorithms are pure functions on domain records. Their unit tests build small graphs by hand.

### Consequences

* Good, because the algorithms and their edge cases are tested in unit tests, without Neo4j.
* Good, because a query reads only the part of the graph that it needs, which holds for the full framework.
* Good, because the algorithms can explain their results, such as the factors of a ranking, which Cypher expresses poorly.
* Good, because the algorithms do not depend on where the records come from. A cache of the framework, which changes rarely, can replace a fetch later.
* Bad, because a query makes several round trips to the database instead of one.
* Bad, because the logic of one query is split between Cypher and Python, so a reader must look in two places.

## More Information

**All in Cypher** was rejected because Cypher has no exact course set cover, and procedure libraries add a server plugin for little gain on this graph.

**The whole graph in memory** fits a graph of this size. It was rejected because the learner profiles of a product change with each request, so the database must stay the source of truth.
