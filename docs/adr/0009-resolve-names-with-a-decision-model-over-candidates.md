---
status: accepted
date: 2026-10-26
---

# Resolve names with a decision model that chooses among graph candidates

## Context and Problem Statement

A learner writes names in their own words: "ML engineer", "pyhton", "k8s", "data analyst". Every query needs the graph ID of a role or a skill. For each name, the system must find the one entity that it names, or find that it names several entities or none. In the last two cases, the system asks the learner and never guesses. A wrong match gives a confident wrong answer, which is worse than a question back.

Learners often name tools and abbreviations that no skill title contains. The skill titles and descriptions of the full Skills Framework name no tools such as Python, SQL or Kubernetes. It also has thousands of titles, many of them close to each other, and the same role title in several sectors. How does the system map a name to an ID, and who decides that a match is good enough?

## Considered Options

* An exact match first, then a decision model that chooses among graph candidates, with the decision in code
* Fuzzy string matching with a score threshold
* A curated table of aliases, with fuzzy matching
* An LLM that rewrites the name into a standard term, then fuzzy matching
* Full-text search in Neo4j with fuzzy terms
* All names of the graph in the prompt of a generative LLM
* A classifier or cross-encoder that we train

## Decision Outcome

Chosen option: "An exact match first, then a decision model that chooses among graph candidates". A decision model reads text like an LLM, but it returns only one of the options that the caller gives, with a probability for each. So it adds the semantic knowledge that string matching lacks, and it cannot name an entity that is not in the graph.

* **Exact match.** A name that equals the title of exactly one entity of the right kind resolves without a model call. The match ignores case and punctuation.
* **Words inside several titles.** A name whose words all appear in several titles is ambiguous without a model call. Examples are "engineer", "analyst", and one role title in two sectors. The resolution keeps all those entities. The answer decides how many to offer, or asks for a more specific name when there are many. This rule runs before the decision model, because the model sometimes picked one of several fitting titles with high probability.
* **Candidates.** The candidates are all entities of the right kind, while their number fits in one choice question. A larger catalogue, such as the full framework, needs a coarse gate that keeps the right entity among a short list. The coarse gate is a vector search over the title and description of each entity. String matching cannot be the coarse gate, because it misses tools and abbreviations. A fuzzy branch joins the vector search only when real questions show names that the vector search misses.
* **Choice.** The decision model chooses among the candidates and one more option for "no listed entity, or several equally". All names of one question go in one request.
* **Decision in code.** A choice is a match only when its probability reaches a threshold. The probabilities sum to one, so a threshold above one half also leaves a clear margin to the second candidate. Otherwise, the clarification offers the candidates that are probable enough to be worth a question. The threshold is a named setting, tuned on the dev questions only.
* **Model.** The decision model is TypeSafe's Jev, pinned to one version. A new version needs the threshold tuned again.
* **Without the model.** When no key is set, or the model gives no valid answer, the titles alone give the candidates. A name inside exactly one title gets that title as a candidate, which the learner confirms, because the name can still mean another entity. The answers stay correct; the system only asks more often.

### Consequences

* Good, because the system cannot name an entity that is not in the graph. Grounding holds by the form of the output, not by a check after it.
* Good, because the code still owns the decision, and the threshold is one named number.
* Good, because no table of aliases needs upkeep. A new version of the framework only needs new vectors.
* Bad, because Jev is in early access from a new company, with a separate API key. The fallback keeps the system usable without Jev, but the fallback cannot offer a title for a name that no title contains, such as "k8s".
* Bad, because the probabilities change a little between calls. The threshold keeps a safety margin above the values where the model was wrong on the dev questions.
* Bad, because a name that the graph does not have can still look close to one entity. The clarification then offers that entity instead of saying that the name is unknown, for example "Excel" and Data Analytics.
* Bad, because short names in a large catalogue are often ambiguous, such as "GenAI" in the full framework. The system then asks the learner often. A product should let learners pick their skills and target role in a typeahead field, which suggests catalogue entries while they type. Free-text resolution then stays for questions only.

## More Information

**Fuzzy string matching** was rejected as the decision step. It handles typos well, but it cannot map a tool to a skill. In the full framework, many titles are also close to each other, so a fuzzy score can confirm the wrong one.

**A curated alias table** was rejected because it needs upkeep for thousands of skills, and tools change fast. A missing alias fails silently. Taxonomies such as ESCO publish alternative labels; a source that has them can load them as data.

**An LLM that rewrites the name** was rejected because the rewrite can turn an unknown name into a known one. For example, it turned "analytics" into "Data Analytics". That is the guess that the system must not make.

**Full-text search in Neo4j** was rejected because its scores are only comparable within one result, so a fixed threshold is fragile. Its tests also need a running database.

**All names in the prompt** was rejected because it does not scale to thousands of titles. A generative LLM can also still return a name that is not in the list.

**A trained classifier or cross-encoder** was rejected for now. The labelled names are too few to train one, and a local model needs a large download. It becomes an option once real questions are logged.

**The OpenAI Decisions API** offers the same kind of model. It was the second choice: on the dev names, it was less sure of exact titles and chose one wrong skill with high probability.

Sources:

- [TypeSafe Jev](https://docs.typesafe.ai)
- [OpenAI Decisions API](https://developers.openai.com/api/docs/guides/decisions)
- Bielinski and Brazier, ["From Retrieval to Ranking: A Two-Stage Neural Framework for Automated Skill Extraction"](https://ceur-ws.org/Vol-4046/RecSysHR2025-paper_5.pdf), RecSys in HR 2025
- Llamas et al., ["COTECMAR–UTB at TalentCLEF 2025: Linking Job Titles and ESCO Skills with Sentence Transformer Embeddings"](https://ceur-ws.org/Vol-4038/paper_368.pdf), CLEF 2025
- [Lightcast skills](https://kb.lightcast.io/en/articles/7216059-lightcast-skills)
- [Rasa synonyms and lookup tables](https://rasa.com/docs/reference/primitives/training-data-format)
- [spaCy EntityRuler](https://spacy.io/usage/rule-based-matching)
- [Neo4j full-text indexes](https://neo4j.com/docs/cypher-manual/current/indexes/semantic-indexes/full-text-indexes)
- [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz)
