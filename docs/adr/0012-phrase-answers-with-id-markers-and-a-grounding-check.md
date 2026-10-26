---
status: accepted
date: 2026-10-26
---

# Phrase answers with ID markers that code replaces, and check every answer against the graph facts

## Context and Problem Statement

After the query runs, the system must answer the learner in natural language. The LLM writes the most natural text, but it can also name a skill, a role or a course that the query did not return. In an education product, an invented course or skill misleads the learner. Every entity that an answer names must therefore come from the query result. The answer must also keep the rules of the queries: only a hard prerequisite fixes an order, and a soft prerequisite is only a suggestion (ADR-0005). How does the system phrase an answer that names only graph entities?

## Considered Options

* The LLM phrases the facts and names each entity only by an ID marker; code checks the markers and puts in the names
* The LLM phrases the facts with the names, under an instruction to use only the facts
* The LLM phrases the facts with the names, and a second LLM checks the answer
* Code fills a fixed template, with no LLM

## Decision Outcome

Chosen option: "The LLM names each entity only by an ID marker". This is delexicalisation, a standard technique of data-to-text generation: the generator writes placeholders, and a separate step puts in the entity names. Here, the placeholders are the graph IDs, so code can check each one exactly.

* **Facts.** Code writes each query report as short fact lines. Each fact names an entity by its marker, such as `[[SKL-04]]`, and a list gives the name behind each marker. The facts also hold the rules of the query, such as which steps a hard prerequisite orders.
* **Phrasing.** A versioned prompt tells the LLM to use only the facts, to refer to each entity only by its marker, and to keep every order and ranking.
* **The check.** Code accepts an answer only when each marker in it belongs to an entity of the facts. Code also searches the rest of the text for every role, skill, course and track name of the graph. A name that the facts do not hold fails the check.
* **Names.** Code replaces each marker with the entity's name from the graph. The learner therefore sees only names that the graph holds, spelt as the graph spells them.
* **Fallback.** When an answer fails the check, the system shows the facts themselves, with the names put in. The answer is then less fluent, but it stays grounded. The result records the fallback, so an evaluation can count it.
* **Fixed messages.** Code phrases the follow-up questions and the refusals from fixed text, with no LLM. A follow-up question offers a few candidates at most; with more, it asks for a fuller name. A role title that several sectors share shows its sector. The name resolver sees the same names, so such a title never matches exactly and leads to a clarification.

### Consequences

* Good, because an invented ID or a graph name outside the facts never reaches the learner.
* Good, because the LLM handles short, unique IDs instead of names that look alike, such as "Data Analytics" and "Data Analyst".
* Good, because the fallback shows the same facts that the LLM saw, so a failed check never leaves the learner without an answer.
* Bad, because the check cannot catch a name that the graph does not hold, written as plain text. An offline evaluation must measure how often this happens.
* Bad, because the text search can reject a correct answer that uses a skill name as an ordinary word. That answer then falls back to the facts.
* Bad, because the placeholders do not inflect. The answers are in English, where entity names do not change form, but a language with case endings needs more work.

## More Information

**Names with an instruction only** is the default of common question-answering chains over a graph, such as LangChain's. Prompt instructions reduce invented content, but they do not remove it, and nothing would detect a failure.

**A second LLM as a checker** was rejected as the guard at run time. The checker can miss an invented name or reject a correct answer. It also adds a call to each answer. Two models of one kind tend to make the same errors. An LLM judge fits the offline evaluation instead, to measure what the check cannot catch.

**A fixed template** never invents anything, but its answers are rigid. It remains the fallback.

Sources:

- Anthropic, [Reduce hallucinations](https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations)
- Castro Ferreira, Vaz, Davis and Pagano, [Enriching the E2E dataset](https://aclanthology.org/2021.inlg-1.18), INLG 2021
- Dušek and Jurčíček, [Neural Generation for Czech: Data and Baselines](https://arxiv.org/abs/1910.05298), INLG 2019
- Mahapatra, Roy and Garain, [Factual Inconsistency in Data-to-Text Generation Scales Exponentially with LLM Size](https://arxiv.org/abs/2502.12372), 2025
- LangChain, [Neo4j GraphCypherQAChain source](https://reference.langchain.com/v0.3/python/_modules/langchain_neo4j/chains/graph_qa/cypher.html)
