# Design

## Summary

The system loads a sample of Singapore's SkillsFuture Skills Framework into a Neo4j graph. It plans learning paths, ranks skill gaps and finds the skills that transfer between the Digital, Care and Green economies. It also answers these questions in plain English. This page sums up the schema, the main trade-offs and how the system scales to the full framework. The sections after it give the detail and the reasons.

**Schema** ([detail](#schema-design))

- Every source passes through one domain model that follows the Skills Framework. A new source needs a new reader, not a new schema.
- Neo4j holds one node per sector, track, skill, role and course. Each link is a relationship: `HAS`, `CONTAINS`, `REQUIRED_BY`, `PREREQUISITE_OF`, `TEACHES`, `IN_SECTOR` and `IN_TRACK`.
- The proficiency level sits on `REQUIRED_BY`, because it belongs to the role and the skill together.

**Main trade-offs** ([detail](#trade-offs))

- Cypher fetches what a query needs, and Python computes on it. Unit tests cover the algorithms without a database.
- A learning path must follow hard prerequisites. Soft prerequisites change the order but add no step.
- The course plan has the fewest total hours. An integer-programming solver finds the best plan, where a greedy choice can miss it.
- Gaps rank by four factors with equal weight, because no data exists to tune weights. Each factor's share of the score explains the rank.
- Transferability ranks a skill by the share of the other economy's roles that require it.
- The LLM only turns a question into a typed request (an intent) and phrases the query facts. Code matches the names, runs a fixed query and checks every name in the answer.

**Scale to the full framework** ([detail](#scaling-to-the-full-framework))

- The scale tests ran the system's code on the public Skills Framework, with 39 sectors and 2,030 roles.
- The schema held, and the learning path, the course plan and the gap ranking each took under a second.
- The main work is in the data. The framework files need their own source model, and the other sources, such as the course directory, share no IDs with them.
- The language layer needs a search by meaning before it can match names among thousands of skills.

## Context and goals

SkillsFuture is Singapore's national skills programme. Its Skills Framework lists industry sectors, the tracks (career areas) in each sector, the roles in each track, and the skills that each role requires. The SDFE report (Skills Demand for the Future Economy) groups skills into three growth economies, Digital, Care and Green. It also marks some skills as priority skills.

This system loads a curated sample of this data, with training courses, into a Neo4j graph. It answers four needs of a learner:

- a **learning path**: the skills to learn for a target role, in order, with a course plan;
- a **gap analysis**: the missing skills for a target role, ranked, with courses for each;
- **transferability**: the skills of one economy that the roles of another economy require most;
- **questions in plain English** about these needs, and about a role's skills or a skill's courses.

Three goals guide every decision:

- **Work on the real Skills Framework**, not only on the sample.
- **Never invent facts.** An answer names only the skills, roles, tracks and courses that a query returned.
- **Show the evidence for every result**, such as the role that requires a path step, or the score of each ranking factor.

Out of scope: storing learners, live course data such as dates and fees, and a production deployment. The [README](../README.md#architecture) shows the architecture, and the [ADRs](adr) give the full reasons for each decision.

## Schema design

**Every source passes through one domain model** ([ADR-0001](adr/0001-separate-source-format-from-domain-model.md), [ADR-0002](adr/0002-base-domain-model-on-skills-framework.md)). A source model checks one input format, such as the sample's JSON file, and a build step converts it into the domain model. Only the domain model reaches the database. The real framework's spreadsheets would therefore need a new source model, not a new schema. The domain model follows the Skills Framework, and concepts that only the sample has, such as prerequisites and course difficulty, are optional.

**The graph has one node per entity and one relationship per link** ([ADR-0003](adr/0003-map-the-domain-to-a-neo4j-property-graph.md)). Below, `(:Skill)` is a node with the label Skill, `-[:TEACHES]->` is a relationship and its direction, and braces hold the properties of a relationship.

```
(:Sector)-[:HAS]->(:Track)-[:CONTAINS]->(:Skill)-[:REQUIRED_BY {proficiency_level}]->(:Role)
(:Skill)-[:PREREQUISITE_OF {strength, note}]->(:Skill)        (:Course)-[:TEACHES]->(:Skill)
(:Role)-[:IN_SECTOR]->(:Sector)                                (:Role)-[:IN_TRACK]->(:Track)
```

- A role requirement is a `REQUIRED_BY` relationship. Its proficiency level belongs to the role and the skill together, so it is a property of the relationship.
- Every link between entities is a relationship, never an ID property. A role links to its sector directly, because its track is optional.
- Attributes are node properties, such as a skill's economy and a course's hours. The economy stays a property, not a node, because queries only filter by it.
- Every node has a unique `id` with a uniqueness constraint. The load updates a node with a known `id` instead of adding a copy, so loading twice gives the same graph.

## Trade-offs

### Levels sit on relationships, not on nodes of their own

A role requirement is one relationship, and its level is a property on it. A node for each requirement would let it carry links of its own, such as its source. No source gives such links today, and every query would need one more step. A node for each skill and level would fit the framework's descriptions per level, but the sample has no content per level. The cost: the level property mixes two scales, 1 to 6 for technical skills and Basic to Advanced for critical core skills. A query compares levels only within one scale. ([ADR-0003](adr/0003-map-the-domain-to-a-neo4j-property-graph.md))

### Neo4j stores the graph; Python runs the algorithms

Each query reads the part of the graph that it needs with Cypher, Neo4j's query language, and computes on it in Python. Python can solve the course plan exactly, which Cypher cannot, and its algorithms have unit tests without a database. A copy of the whole graph in memory would fit, but a product would store learner profiles that change with each request. The database must stay the one source of truth. The cost: one query makes several database calls, and its logic sits in two languages. ([ADR-0004](adr/0004-fetch-with-cypher-compute-in-python.md))

### A learning path follows hard prerequisites and is ordered by soft ones

A hard prerequisite must come first, so it joins the path even when the role does not require it. The sample's notes mark it, as in "Python is prerequisite for ML". A soft one only helps ("ML foundations helpful for GenAI understanding"), so it changes the order but adds no step. All-hard prerequisites would add skills that the role does not need. All-soft ones would leave out a skill that must come first, such as Python before Machine Learning. The cost: the sample gives the strength only in a free-text note, so the build step reads it from the wording. ([ADR-0005](adr/0005-build-learning-paths-from-hard-and-soft-prerequisites.md))

### The course plan has the fewest total hours

The plan covers every skill of the path with the fewest total course hours. Ties go to fewer courses, then to courses that teach fewer skills that the learner does not need. This is the weighted set cover problem, which is NP-hard, but an integer-programming solver (HiGHS) proves the best plan at the sizes below. Greedy choice misses the best plan for one of the sample learners. The shortest course for each skill ignores that one course can teach several skills. The cost: hours stand in for real time and money, because the data has no dates or fees. ([ADR-0006](adr/0006-plan-courses-by-fewest-total-hours.md))

### Gaps rank by four factors with equal weight

The four factors are:

- unlocked gaps: how many other gaps need this one first;
- role specificity: how few roles require the skill;
- skill relatedness: how often the other roles that need the skill also need the role's other skills;
- SDFE priority.

No data exists to tune weights, and equal weights are the robust choice in that case. Each factor's share of the score also explains the rank. A strict order, one factor first and the next only for ties, would let one factor hide the others. The cost: no factor measures how important a skill is to the role, because no source gives that. ([ADR-0007](adr/0007-rank-gaps-by-equal-weight-graph-factors.md))

### Transferability counts the roles that use a skill

A skill of one economy ranks by the share of the other economy's roles that require it. For example, Generative AI scores 0.25 toward Care, because 1 of the 4 Care roles requires it. The sample's High, Medium or Low label names no economy to compare with, so it only breaks the last ties and orders a fallback list. The SDFE count over all roles measures how widely a skill is used, not where. The cost: the framework has no economies, so another source must give them. ([ADR-0008](adr/0008-rank-transferable-skills-by-target-role-share.md))

### Names resolve only to names in the graph

Learners write names such as "data viz" or "Python" that are not skill titles. After an exact match, a decision model chooses. Such a model reads text like an LLM, but it returns only one of the graph's names, so it cannot invent a skill. Fuzzy text matching cannot map a tool to a skill, and an LLM that rewrites the name guessed "Data Analytics" for "analytics". The cost: the decision model, TypeSafe's Jev, is in early access with its own API key. Without the key, the system asks the learner about every name that is not an exact title. When exactly one title contains the name, a "yes" accepts it. ([ADR-0009](adr/0009-resolve-names-with-a-decision-model-over-candidates.md))

### The LLM fills in a form; code runs the query

The LLM turns a question into an intent: a typed request with the names that the learner wrote. Code then matches the names, runs a fixed, tested query, and asks a follow-up question (a clarification) when a detail is missing. The LLM does not write Cypher, because generated queries are often wrong and open the database to prompt injection. Nor does it call tools in a loop, because it would then decide which query runs and when to stop. The cost: only five kinds of question work: role skills, learning paths, gap analysis, course suggestions and transferability. Any other question gets a refusal. ([ADR-0010](adr/0010-parse-questions-into-typed-intents-for-fixed-queries.md), [ADR-0011](adr/0011-run-the-conversation-as-a-fixed-langgraph-workflow.md))

### Answers name entities by graph ID, and code checks them

Code turns the query result into facts, and the LLM phrases them with graph IDs instead of names, such as `ROL-01` for Data Scientist. A grounding check in code then compares every ID with the facts, rejects any other graph name in the text, and puts in the names. A prompt that only asks the LLM to stick to the facts lets a failure pass unseen. A second LLM as a checker can miss errors and adds a call to every answer. The cost: the check cannot catch a name that the graph does not hold, so an offline LLM judge measures those. An answer that fails the check shows the plain list of facts. ([ADR-0012](adr/0012-phrase-answers-with-id-markers-and-a-grounding-check.md))

## Evaluation

Labelled questions measure the language layer: 66 `dev` questions for prompt work, and 32 `test` questions. A separate AI agent wrote the `test` questions without seeing any prompt. The system gives the expected outcome for 65 of 66 `dev` and 31 of 32 `test` questions. Each wrong outcome is a clarification, never a wrong answer. In each split, an LLM judge found one name outside the facts, "SkillsFuture" or "SkillsFuture Credit", which is not a graph entity. The [evaluation](../eval/README.md) gives the method and the limits.

## Scaling to the full framework

The brief asks about 38 sectors, 119+ roles and 80+ skills. The public Skills Framework (July 2026) is larger, so the scale tests ran on it directly. It has 39 sectors, 2,030 roles, 44,535 rows that link a role to a skill at a level, and 2,388 unique skills. The [scale scripts](../scale/README.md) run the system's code on the framework and reproduce most numbers below. Counts and shares come out the same on any machine; times are from a laptop and vary with the machine.

### Data

The domain model took the framework with no change. The scale tests treat each skill title as one skill, which gives 2,001 roles with requirements, 2,088 skills and 43,958 role requirements. A role requires 20 skills at the median and 78 at most. The load into Neo4j takes under 3 s. It runs as one all-or-nothing transaction, which a much larger graph would split into batches.

The real files need work that the curated sample hides:

- Roles have no IDs, so the build step must create them.
- For 574 role requirements, the files give more than one level, so the build step must pick one; the scale tests keep the highest.
- Titles do not identify skills: 73 of the 2,088 titles stand for more than one unique skill. The framework gives each skill a code for each level, and an official file maps each code to one of the 2,388 unique skills. The build step must use that file, and must handle the 29 rows whose code the file lacks.
- The framework defines each skill under a sector, not a track. A track's skills could come from its roles' requirements; the scale tests add no `CONTAINS` relationships.
- There are no prerequisites, so the path orders the gaps by the required proficiency level.

A product joins more sources to the framework. The SDFE report shares no IDs with it, so its skills must be matched by name. The public course directory lists no skills, so a course's skills must come from its title and description. A load deletes whatever its input lacks, so all sources must merge into one domain model before the load. The framework also retires skills over time, so a product would record the framework version of each load.

### Queries

**Learning path.** The path is a topological sort, so its work grows in step with the skills and prerequisite links. One framework path, with its three database reads, took about 4 ms once Neo4j held the data in memory. The prerequisite read follows chains of any length, which stays cheap while prerequisites are sparse; a source with dense prerequisites would need a depth limit.

**Course plan.** No public source links courses to skills, so the tests used synthetic courses of one to three skills each. A path of 30 skills with 500 courses took about 25 ms. A stress test with 80 skills and 3,000 courses took under 1 s, and the solver proved each plan optimal. The solver runs once for each of its three objectives, with a 10 s limit on each run. At the limit, the answer warns that the plan may not be the shortest.

**Gap ranking.** A good rank puts a role's own specialist skills first. A test took the 1,854 roles with ten or more skills and treated every skill as a gap. It measured the share of each top five that are technical skills of the role's own sector. A skill belongs to the sector whose roles require it most. Among all of a role's skills, that share is 0.67. The obvious rank, "skills that most roles require", scored 0.34, because generic skills such as Stakeholder Management came first.

The system scored 0.94, and ranking one role took 2.3 ms at the median. The framework has no prerequisites and no SDFE priority, so only role specificity and skill relatedness have data there. Role specificity alone, which puts the skills that the fewest roles require first, scored 0.91. This measure itself favours rarely required skills, so examples decide between role specificity alone and the system. For a Data Scientist, role specificity alone puts Sustainability Reporting in the top five. The system puts Data Storytelling and Visualisation, then Data Analytics and Computational Modelling, then Data Collection and Analysis first.

**Transferability.** The framework gives no economies, so transferability has no test at scale. It needs the economy of each skill and role from another source, such as the SDFE report.

### Language layer

**Names in questions.** Today the decision model receives every name of one kind as its options, up to 254. The framework has thousands, so with the decision model's key set, a name that the titles alone cannot settle stops with an error. A first search must therefore give the decision model a short list that holds the right answer. In a one-off test of 19 names, not scripted in `scale/`, fuzzy text matching kept the right entity in its top 50 for only 11. Search by meaning (embeddings) kept it in the top six for all 19, and for 9 misspelt names too.

So the first search should be a search by meaning, with a vector index in Neo4j. Short names such as "GenAI" fit several of the 2,388 skills, so learners should pick skills from a suggestion list. The grounding check also needs care at scale. It rejects any graph name outside the facts, so generic titles such as "Communication" or "Problem Solving" will make more correct answers fall back.

**Cost and speed of a question.** The LLM calls do not grow with the graph, because a prompt holds one question or the facts of one query. On the sample's evaluation questions, a question costs about $0.0005 in LLM calls, without the decision model. Parsing a question and matching its names take under 2 s at the median. The evaluation does not time the query or the LLM call that phrases the answer.

### Serving

At framework size, the graph is not what a learner waits for: the graph work takes milliseconds, while the model calls take seconds. The graph changes only with the framework, so results can be cached per framework version, and read-only database copies can share heavy load. Two parts would need work. The explorer page draws all of the graph's thousands of nodes, so it would load one sector at a time instead. Conversations live in the server's memory, so several server processes would need a shared, database-backed store for them.

## Assumptions and limitations

Each assumption below shapes what the system does.

- **Sample-only data is optional.** Prerequisites, course difficulty, role seniority, course-to-skill links and the SkillsFuture Credit funding flag exist only in the curated sample. Every query still works without them. For example, the gap ranking leaves out a factor that has no data, and the course plan names each skill that no course teaches. The [dataset card](dataset-card.md) lists each difference.
- **"Fastest path" means the fewest total course hours.** The data has no dates or weekly study time, so hours are the only measure of time. Answers say so.
- **A current role stands for its skills.** A learner who names a current role has every skill that the role requires. This can overstate what a learner knows.
- **Learner skills have no level.** A learner either has a skill or not, so the path cannot tell a beginner from an expert.

## Future work

For the full framework, in order of need:

1. A source model for the framework files that handles the data issues listed under [Data](#data).
2. A search by meaning, with a vector index in Neo4j, for the decision model's candidates, and a suggestion list for profile entry.
3. A source of economies for transferability, and a grounding check that allows generic titles.
4. A shared store for conversations, and an explorer page that loads one sector at a time.

For the product:

- Store learners, with an assessed level for each skill and the source of that assessment.
- Let a company map its own roles onto the framework.
- Take course dates, fees and the level that each course teaches from a real course source.
