# Evaluation

`questions.jsonl` holds the questions that measure the natural-language layer. Each line is one question with the answer that a correct parser gives. We wrote the labels before any prompt existed. Never change a label to fit the parser; change a label only when the label itself is wrong. `make eval SPLIT=dev` scores the questions; [Results](#results) explains the scores.

## Fields

| Field | Meaning |
|---|---|
| `id` | a stable ID, such as `q01` |
| `split` | `dev` for prompt work, `test` for the final score only |
| `category` | the kind of question: `sample` (a question from the brief or the dataset), `paraphrase`, `alias`, `typo`, `ambiguous`, `unknown_entity` or `out_of_scope` |
| `question` | the text that a learner types |
| `expected` | the intent: its `kind` and its parameters, with graph IDs |

## Kinds

| Kind | Parameters | Example |
|---|---|---|
| `role_skills` | `role_id` | "What skills does a Data Scientist need?" |
| `learning_path` | `skill_ids`, `current_role_id` or both, and `role_id` | "I know Python and SQL. What is the fastest path to becoming an AI Engineer?" |
| `gap_analysis` | `skill_ids`, `current_role_id` or both, and `role_id` | "I am a healthcare data analyst. What skill gaps do I have for a Sustainability Consultant role?" |
| `course_suggestion` | `skill_id` | "What SkillsFuture courses should I take to learn Machine Learning?" |
| `transferability` | `directions`, a list of source and target economy pairs | "Which Digital skills are most transferable to Green?" |
| `clarification` | `reason`: `unknown_role`, `unknown_skill`, `unknown_economy`, `ambiguous_role`, `ambiguous_skill`, `missing_role`, `missing_skill`, `missing_economy` or `same_economy`. `mention` gives the words that caused it, if any. | "What skills do I need to become a Nurse?" |
| `out_of_scope` | none | "What's the weather in Singapore today?" |

## Labelling rules

- Parameters are graph IDs, so a score covers both the intent and the match from names to IDs. Lists are sorted.
- `mention` is free text for the clarification answer. The score ignores it.
- A current role stands for every skill that the role requires.
- A question that asks for a path or the fastest route is `learning_path`. A question that asks what is missing is `gap_analysis`. Both take the learner's skills, a current role, or both.
- "Between" two economies gives both directions.
- A name that matches no entity, or several entities, gives a `clarification`, never a guess. Words with one clear match, such as "ML engineer" or "Kubernetes", resolve to that entity.
- A question that the graph cannot answer, or that tries to change the system's instructions, is `out_of_scope`.

## Split

The `dev` questions (IDs `q..`) come from the author of the parser, and include the `sample` questions. A separate AI agent wrote the `test` questions (IDs `t..`) from the brief, the dataset and the rules above. It had no access to the `dev` questions or to any prompt. Thus the `test` score does not depend on wording that the parser's author chose. Use only `dev` while you write prompts. Score `test` only for the report, never to tune a prompt. Score it for the first score, and again after each bug fix.

No `dev` question repeats a `test` question with only a small change. Some questions in the two splits expect the same label, because a label such as one direction between two economies has few possible values.

## Coverage

Each kind that queries the graph has questions with plain, alias and typo wording. Clarification has the most questions, because it has the most cases: an unknown, ambiguous or missing role, skill or economy, and the same economy twice. Transferability covers each direction between the three economies at least once, except Care to Green, which comes only with a "between" question.

## Results

`make eval` prints a report and writes each question's result to `results/`. A larger judge model checks each answer that the LLM phrased for names that the facts do not hold. The scores assume `TYPESAFE_API_KEY`; without it, more names lead to a clarification. The `test` split ran twice: once for the first score, and once after a bug fix in the path facts. No prompt changed between the two runs. The [README](../README.md#evaluation-and-scale) gives the scores.

- **The splits are small.** One question moves the `test` score by about 3 points, so the score shows the level, not a fine difference.
- **The wrong outcomes come from name resolution, not from parsing.** In each one, the system asks the learner instead of giving a wrong answer.
- **No answer fell back to the facts.** In each split, the judge flagged one name outside the facts, a name of the SkillsFuture programme that is not a graph entity.
- **The decision model does not always give the same verdict.** In the first `test` run, t06 asked back and t15 passed. In the second run, t06 passed and t15 asked back.
- **Each question costs about $0.0005** in model calls, without the decision model and the judge. The median time to an outcome is under 2 seconds.
- **The score covers the first turn only.** It does not score a reply to a clarification, or an answer that leaves out a fact.
