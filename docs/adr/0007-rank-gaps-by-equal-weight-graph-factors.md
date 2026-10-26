---
status: accepted
date: 2026-10-26
---

# Rank gaps by equal-weight graph factors

## Context and Problem Statement

The gap analysis must return the gaps of a learner for a target role, ranked by priority. Products rank gaps mainly by the importance of a skill to the role. O*NET rates this importance for each skill and occupation, and LinkedIn derives it from how often a skill appears in an occupation. The sample's documentation promises an importance label on each requirement, but the data has none, and neither does the full Skills Framework. Which signals rank the gaps, and how do they combine?

## Considered Options

* A weighted sum of graph factors, each scaled from 0 to 1, with equal weights
* Lexicographic ranking: one factor first, the next only to break ties
* Tiers by rule, such as "unlocks other gaps" before "the rest"
* Multi-criteria methods such as AHP or TOPSIS

## Decision Outcome

Chosen option: "A weighted sum of graph factors with equal weights". It is the standard way to build a composite index, and each factor's share of the score explains the rank. No data exists to fit weights, and equal weights are robust in that case.

The factors:

* **Unlocked gaps:** how many other gaps need this gap first, through hard prerequisites.
* **Role specificity:** the inverse document frequency of the skill over all roles. A skill that few roles need sets the target role apart; a skill that most roles need does not.
* **Skill relatedness:** how much the other roles that need this skill overlap with the other roles that need the role's other skills. Skills that roles need together form the core of a role. A generic skill overlaps little, because many unrelated roles need it.
* **SDFE priority:** whether the skill is a priority skill in the SDFE report.

The rules:

* Min-max scaling over the learner's gaps puts each factor between 0 and 1, so equal weights give every factor the same range.
* A factor counts only when it can tell the gaps apart. The source can lack a factor for a gap, or the factor can have one value for every gap. The analysis then leaves the factor out and names it. The other weights then share the score.
* Equal scores put the easier gap first, as the smaller effort.
* Each gap lists its missing hard prerequisites, as in the "ready to learn" fringe of knowledge space theory. The ranking says what matters most; the learning path says what comes first.
* The layer that answers a question adds the courses for each gap from the course ranking of ADR-0006. The ranking itself stays free of courses.

### Consequences

* Good, because every factor comes from the graph or from an optional source attribute. The ranking therefore works on the full framework and on other sources.
* Good, because each gap shows the value and the share of every factor with signal, so an answer can explain the rank with facts.
* Bad, because no factor measures importance to the role directly. Specificity favours rare skills, and relatedness needs many roles that share skills.
* Bad, because min-max scaling gives the full share to any difference. On the sample, most skills have only one role that needs them, so a tiny relatedness value can weigh as much as a large one.
* Bad, because equal weights are a default, not a measured choice.

## More Information

**Lexicographic ranking** was rejected because no factor is clearly more important than the others, and one factor would hide the rest.

**Tiers by rule** were rejected because the rules would be our own guesses, with no source behind them.

**AHP and TOPSIS** were rejected because they need expert judgements that we do not have, and no skills product that we found uses them.

**The number of roles that need a skill** was rejected as a factor. It measures how widely a skill is needed, which is the SDFE report's measure of transferability. In a trial on the full framework, it put generic skills first.

Sources:

- [O*NET scales](https://www.onetonline.org/help/online/scales)
- [LinkedIn, how we mapped the skills genome of emerging jobs](https://engineering.linkedin.com/blog/2019/how-we-mapped-the-skills-genome-of-emerging-jobs)
- OECD/JRC Handbook on Constructing Composite Indicators
- Dawes, "The robust beauty of improper linear models", 1979
- Alabdulkareem et al., "Unpacking the polarization of workplace skills", Science Advances, 2018
- [Knowledge space theory](https://en.wikipedia.org/wiki/Knowledge_space)
