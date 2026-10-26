---
status: accepted
date: 2026-10-26
---

# Parse questions into typed intents that call fixed queries

## Context and Problem Statement

A learner asks a question in plain English. The system must answer it from the graph and only from the graph. The answer must come from one of the tested queries: role skills, learning path, gap analysis, course suggestion or transferability. A question that needs something else, or that misses a needed detail, must lead to a clarification or a refusal. How does an LLM turn the question into a request that the code can run?

## Considered Options

* The LLM returns a typed intent with the names it read, and code calls a fixed query
* The LLM writes a Cypher query (text-to-Cypher)
* The query functions are tools, and the LLM calls them in a loop
* A decision model chooses the intent, and an LLM extracts its parameters
* A small trained classifier chooses the intent

## Decision Outcome

Chosen option: "The LLM returns a typed intent". This is the routing workflow that Anthropic describes for well-defined tasks. It keeps the queries tested and deterministic, and the code owns every step after the parse.

* **Schema.** Each question kind is one pydantic model, with a literal `kind` field. The reply is a union of these models under one field, because structured output takes one model, not a union. Clarification and out-of-scope are kinds of their own, so the model always has a valid answer when the question does not fit.
* **Names, not IDs.** The LLM copies each role and skill name as the learner wrote it, typos included. Code resolves the names to IDs (ADR-0009). The LLM never sees an ID and never corrects a name, so it cannot guess an entity.
* **What the LLM decides.** The LLM decides the kind, and the clarification reasons that the question alone shows: a missing role, skill or economy, or an economy that does not exist. Code decides the reasons that need the graph: an unknown or ambiguous name, and the same economy twice.
* **Economies.** The LLM maps words such as "tech" or "healthcare" to the three economies, because they are a fixed set. A question about transfer "between" two economies sets a flag for both directions (ADR-0008).
* **Rules in the schema.** The schema describes each kind and each field. The system prompt holds the rules for copying names and lists the cases that are out of scope.
* **Model.** The parse model is Claude Haiku, pinned to one version. It was chosen on the dev questions for accuracy, latency and cost, against larger Claude and OpenAI models.

### Consequences

* Good, because every answer comes from a tested query, and no generated query can read or change data.
* Good, because one short call parses a question, and the output is validated before any code uses it.
* Good, because the labelled questions score the parse and the name resolution together, against graph IDs.
* Bad, because only the modelled question kinds get an answer. A new kind needs a new model, a new query and new labelled questions.
* Bad, because a question with two kinds of request gets one kind. The answer can only cover that kind.

## More Information

**Text-to-Cypher** was rejected. On public benchmarks such as CypherBench, strong models still write wrong queries for a large share of questions, often with reversed relationship directions. Neo4j calls it the most flexible but least reliable pattern. A generated query also opens the database to prompt injection, and its result skips the tested algorithms, such as the course plan.

**Tool calling in a loop** was rejected because the model then owns routing and limits, which adds cost and latency. One forced tool call is the same as the chosen option, but new Claude models reject a forced tool choice with an error.

**A decision model for the intent** was rejected because it only chooses among options and cannot extract names. The design would need two calls for every question.

**A trained classifier** was rejected because it needs training data for every change of the kinds, and it extracts no names either.

Sources:

- Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
- Neo4j, [Text2Cypher guide](https://neo4j.com/blog/genai/text2cypher-guide/)
- Neo4j GraphRAG pattern catalog, [Text2Cypher](https://graphrag.com/reference/graphrag/text2cypher/)
- Feng, Papicchio and Rahman, ["CypherBench: Towards Precise Retrieval over Full-scale Modern Knowledge Graphs in the LLM Era"](https://arxiv.org/abs/2412.18702), preprint, 2025
- Pedro, Castro, Carreira and Santos, ["From Prompt Injections to SQL Injection Attacks: How Protected is Your LLM-Integrated Web Application?"](https://arxiv.org/abs/2308.01990), ICSE 2025
- OWASP, [LLM06 Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/), Top 10 for LLM Applications 2025
- Anthropic, [structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- OpenAI, [structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- Anthropic, [define tools](https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools)
