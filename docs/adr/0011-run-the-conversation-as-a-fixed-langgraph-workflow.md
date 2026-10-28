---
status: accepted
date: 2026-10-26
---

# Run the conversation as a fixed LangGraph workflow that pauses for clarifications

## Context and Problem Statement

A question passes three steps: the LLM parses it into an intent (ADR-0010), code resolves its names (ADR-0009), and code runs a tested query. A question can also lack a detail or name something ambiguous. The system then asks the learner, and the learner's reply must complete the pending question, for example "the second one" or "Health Data Analyst". So the system must keep the state of each conversation between two messages. How does the system run these steps and keep that state?

## Considered Options

* A fixed LangGraph workflow that pauses with an interrupt and keeps its state in a checkpointer
* Plain Python functions with a conversation store of our own
* A LangChain agent with human-in-the-loop middleware
* No state: every message is a new question

## Decision Outcome

Chosen option: "A fixed LangGraph workflow". LangGraph separates workflows, where code decides each next step, from agents, where the model decides. A workflow keeps the decision with the code, as ADR-0010 requires. LangGraph adds what the clarification turn needs. An interrupt pauses the run, a checkpointer keeps the state of each conversation, and a resume command carries the learner's reply.

* **Steps.** The workflow has three nodes: parse, resolve and ask. After resolve, a conditional edge goes to ask when the outcome is a clarification, and otherwise ends the run. After ask, the run goes back to resolve when the reply picks a candidate, and to parse for any other reply. Code decides every edge.
* **The pause.** The ask node calls the interrupt once and passes the clarification to the caller. On resume, LangGraph runs the node again from its start. So nothing before the interrupt calls a service.
* **The reply.** When the clarification offers candidates, code tries to match the reply to one of them. It picks a candidate when all words of the reply lie in that one name, such as "health". It does not match a reply with words outside one name, because the reply can name a candidate to reject it. When the clarification offers one candidate, a "yes" picks it. A plain "no" or "neither" picks no candidate. Otherwise, the decision model chooses among the offered candidates only (ADR-0009). When nothing picks a candidate, or the clarification has none, the reply and the follow-up question join the question. The LLM then parses the joined question again.
* **Mention matches.** A mention that resolves stays in the state with its ID. A later clarification turn does not resolve it again. Candidates that a plain "no" or "neither" rejects stay in the state too. The system does not offer them again for that mention.
* **A limit.** After a fixed number of replies that settle nothing, the system stops asking. It says that the graph has no such name when the last clarification asks about an unknown role or skill. Otherwise it says that it did not understand. A reply settles nothing when no further entity matches and it rejects no candidate. The number is a named setting.
* **The state.** The state holds the question, the rejected candidates and a count of the replies that settle nothing. It also holds validated pydantic models for the intent, the mention matches and the outcome. The serializer must list these model types; it reads an unlisted type back as a plain dict.
* **The end.** The workflow ends with a request that holds graph IDs, or with a refusal. The caller then runs the query for a request. Thus the state never holds query results, and the workflow tests need no database.

### Consequences

* Good, because routing stays in code and every step is a plain function that a unit test can run.
* Good, because the clarification turn is a documented LangGraph pattern, not code of our own for pausing and resuming.
* Good, because a request has the field names of the labelled questions, so the evaluation compares requests directly. Clarifications and refusals need a small mapping to the labels.
* Bad, because LangGraph is a dependency with its own release cycle for a flow of three steps.
* Bad, because the checkpointer keeps the state in memory. A conversation ends with its process, and memory grows with each conversation. A service with several workers needs a persistent checkpointer, such as the Postgres one that LangGraph provides.
* Bad, because the LLM parses a reply together with the question. A long exchange can confuse the parse; the limit stops an exchange that makes no progress.

## More Information

**Plain Python functions** were rejected because the pause, the state of each conversation and the resume would be our own code, with our own tests. LangGraph already provides this pattern.

**A LangChain agent** is the tool-calling loop that ADR-0010 rejected: the model would own the routing and the limits.

**No state** was rejected because a reply such as "the second one" means nothing without the clarification before it.

Sources:

- LangGraph, [Workflows and agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents)
- LangGraph, [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- LangGraph, [Persistence and checkpointers](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
