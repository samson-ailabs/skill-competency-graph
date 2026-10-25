---
status: accepted
date: 2026-10-25
---

# Build learning paths from hard and soft prerequisites

## Context and Problem Statement

A learning path is the sequence of skills that a learner must acquire for a target role, in an order that respects prerequisites. The sample states its prerequisites with notes. Most notes say that one skill "is prerequisite for" another, but some use weaker words, such as "supports" or "helps with". If every prerequisite joins the path, these weak links pull unrelated skills into it: a learning designer who needs prompt engineering would also have to learn machine learning. The full Skills Framework has no skill-to-skill prerequisites at all. Which prerequisites shape a path, and how is a path ordered when a source has none?

## Considered Options

* Every prerequisite is hard: a missing prerequisite always joins the path
* Hard and soft prerequisites: hard ones join the path, soft ones only order it and become recommendations
* Every prerequisite is soft: a path holds only the gaps, and prerequisites only order them

## Decision Outcome

Chosen option: "Hard and soft prerequisites", because a path then holds no skill that the role does not need, and it still holds every skill that a source says must come first.

* A prerequisite has a strength, hard or soft. A source that gives no strength makes it hard.
* The source build step reads the strength. The sample's notes give it by wording, and this rule stays with that source.
* A path holds the gaps and, on chains of hard prerequisites, every skill that the learner lacks. A skill that the learner has ends a chain.
* Soft prerequisites order skills that are already on the path. A missing soft prerequisite becomes a recommendation, not a step.
* The path goes in rounds: a skill comes after all of its prerequisites on the path. Inside a round, easier skills come first. Next come skills that the role needs at a lower level, and the name decides the rest. The same input therefore always gives the same path.
* A skill without a difficulty or a level comes after the skills that have one. Technical levels and core-skill levels are different scales, so each scale forms its own group.
* Each step keeps the proficiency level that the role requires. Without prerequisites, as in the full framework, the path is the gaps in this order.

### Consequences

* Good, because a path stays short and specific to the role, and the learner still sees the skills that would help.
* Good, because the same algorithm works with and without prerequisites, so it holds for the full framework.
* Bad, because the strength of a sample prerequisite rests on its wording. A new note with other wording can get the wrong strength, so the data audit lists every soft prerequisite.
* Bad, because learner profiles hold no levels yet. A learner who has a skill at a low level counts as having it, so the path cannot raise a skill to the level that the role needs.

## More Information

**Every prerequisite is hard** was rejected because weak links add skills that a role does not need, and the path gets longer for no reason.

**Every prerequisite is soft** was rejected because it drops the facts that the source states clearly, such as a skill that must come before machine learning.

For the three sample learners, the first two options give the same paths, so the sample does not decide between them.
