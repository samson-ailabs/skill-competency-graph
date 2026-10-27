# Contributing

These rules apply to every change, whether a person or an AI agent writes it. They build on public standards and only spell out where this project differs or adds to them:

- [PEP 8](https://peps.python.org/pep-0008/) and the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html) for code,
- [PEP 257](https://peps.python.org/pep-0257/) with Google style for docstrings,
- [Conventional Commits 1.0](https://www.conventionalcommits.org/en/v1.0.0/) and [How to Write a Git Commit Message](https://cbea.ms/git-commit/) for commits,
- [Google's code review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html) for reviews,
- [PEP 20](https://peps.python.org/pep-0020/), YAGNI and DRY for keeping code simple,
- the writing rules of [ASD-STE100](https://www.asd-ste100.org/) (Simplified Technical English) for all prose.

Tools enforce what they can: ruff (style, naming, docstring format, complexity, security patterns, stray prints), mypy in strict mode (types), and pre-commit hooks (file hygiene, secrets, commit messages). The rest is the review checklist at the end.

## Setup

`make install` installs the dependencies and the git hooks. `make help` lists every command. `make check` is the gate that every commit must pass.

## Code

Where this guide is silent, PEP 8 applies, except that lines may be 100 characters long.

### Keep it simple

Generated code tends to grow. Every line has to earn its place.

- **No speculative code.** Add a setting, parameter, class, module or abstraction when the first caller needs it. Not because a later task might need it.
- **No dead code.** Delete unused functions, parameters, imports and commented-out code.
- **No thin wrappers.** Call the library directly unless the wrapper adds real behaviour.
- **No duplicate logic.** Extract shared logic only once it actually repeats. Keep one source of truth for each rule and number.
- **No impossible-case handling.** Don't check what types or validation already guarantee. Don't write `try/except` that only logs and re-raises.
- **Flat control flow.** Use early returns and guard clauses instead of nested `if`s.
- **Standard tools first.** Use the standard library or an installed dependency before writing a helper.

### Readable over clever

Code is read far more often than it is written. Write it the way a careful colleague would.

- **One job per module and per function.** When a function grows past about 40 lines or mixes steps, extract each step into a function whose name says what it does.
- **Blank lines between steps.** Separate the logical steps inside a function, the way paragraphs separate ideas, and inside loop bodies too. A value and the guard that checks it stay together; a blank line follows each guard block.
- **Plain statements over compact tricks.** Prefer a loop or a regular `if` to the walrus operator, `next()` on a generator, nested comprehensions, and conditional expressions that span lines. A short comprehension that does one thing is fine.
- **Don't bend code to please a linter.** When a rule doesn't fit a case, turn it off for that line or file (`# noqa: RULE` or `per-file-ignores`) with a reason.

### Project rules

- **Code owns control flow; the LLM only parses and phrases.** The LLM turns a question into a typed intent and turns query results into text. Routing, limits, retries and every graph query live in code.
- **Answers are grounded.** Every skill, role or course named in an answer must come from the query result. Unknown entities lead to a clarification, never a guess.
- **Validate every LLM output** against a pydantic schema before using it.
- **Prompts are versioned files**, not string literals in code.
- **No magic numbers.** Scoring weights and thresholds are named settings in one place.
- **Logic runs on plain data.** Keep I/O at the edges and compute on data already in memory, so unit tests need no running service.

### Errors and types

- Catch specific exceptions; handle them or re-raise with context. Never swallow them.
- No `assert` for runtime checks; raise a real exception.
- Full type hints everywhere. `mypy --strict` must report zero errors.
- Validate outside data once, at the boundary, into typed immutable models (source files, LLM output, settings). Code inside trusts these models and does not validate again.
- `print` only for CLI output meant for the user.

## Naming

Follow PEP 8 casing: `snake_case` functions and variables, `PascalCase` classes, `UPPER_SNAKE` constants, and a leading `_` for module internals.

- **Functions are verbs:** `get_` for cheap lookups, `load_`/`fetch_` for I/O, `build_` to construct, `parse_` to convert text, `rank_`/`find_` for queries. Booleans read as `is_`, `has_` or `can_`.
- **Variables are nouns that say what they hold:** `gaps`, `role_requirements`.
- **No participles.** Name a value by what it holds (`intent`, `course_skill_ids`), not by what happened to it (`parsed_query`, `taught_ids`, `found`).
- **Avoid vague names** (`data`, `info`, `result`, `item`, `handle`, `manager`, `utils`), types in names (`skill_list`), and negated booleans (`is_not_valid`).
- **No ad-hoc abbreviations.** Allowed: `id`, `url`, `llm`.
- **One word per concept**, as listed in the glossary. A field keeps one name in code, Cypher and docs.

| Term | Meaning |
|---|---|
| source | one input format of the data, such as the provided JSON file, with its own source model |
| sector | an industry sector of the Skills Framework, such as Infocomm Technology |
| track | a group of related roles and skills inside a sector |
| role | a job role, such as Data Scientist |
| skill | one competency, such as Machine Learning. The framework has technical skills (TSC), rated at levels 1 to 6, and critical core skills (CCS), rated Basic to Advanced |
| proficiency level | the level at which a role needs a skill, on that skill's scale |
| prerequisite | a skill that a source says comes before another skill. A hard prerequisite must come first; a soft one only helps |
| course | a training course that teaches one or more skills |
| economy | one of the growth economies of the SDFE report: Digital, Care or Green |
| transferability | how widely a skill is needed beyond one area; the SDFE report counts the job roles that require it, the sample gives a High, Medium or Low label |
| learner profile | a learner's current skills, with a target role |
| gap | a skill that a target role requires and a learner profile does not have |
| path | an ordered list of skills to learn toward a target role |
| evidence | the graph facts that support a score or a claim |
| intent | the typed request that the LLM extracts from a question |
| mention | a role or skill name as the learner wrote it in a question, before it is matched to a graph ID |

## Comments and docstrings

Good names and small functions explain *what*. Comments explain *why*.

- Write a comment only for what the code cannot say: a constraint, a non-obvious trade-off, an external fact, or a pointer to the ADR that explains a decision.
- Never narrate the code (`# loop over skills`). No section banners, no commented-out code, no `TODO` without a task ID.
- Say a thing once. Don't repeat what another comment, docstring or document says.
- Comments describe the code as it is, not how it got there. History belongs in commits.
- Every module, public class and public function in `src/` has a docstring, as the Google guide asks. Ruff enforces this. Tests are exempt, because a test's name says what it checks.
- A docstring is one summary line, plus `Args:`, `Returns:` or `Raises:` only when something about them is not obvious from the signature. Fold any other sentence into the summary, or drop it.
- Explain a constant with a `#` comment above it, not with a string below it.
- A docstring describes the interface, not the internals. Functions start with a description (`"""Returns ..."""`); properties and attributes are noun phrases.

```python
# Bad: restates the code
# Check if the skill is in the profile
if skill_id in profile.skills:

# Good: says why the rule exists
# The official Neo4j image accepts no other admin user name.
```

## Writing (ASD-STE100)

These rules apply to comments, docstrings, docs and commit messages. They paraphrase the writing rules of ASD-STE100; the STE dictionary itself is not used.

- **Short sentences.** At most 20 words in an instruction, 25 in a description.
- **One idea per sentence.** One instruction per sentence; put the action first.
- **Active voice** and simple tenses (present, past, future).
- **Imperative for instructions:** "Run `make check`", not "You should run…".
- **Keep the articles** ("the", "a"). Don't write in telegraph style.
- **One word, one meaning.** Use the glossary term every time; don't vary it for style.
- **No noun clusters** of more than three words.
- **Short paragraphs.** At most six sentences.
- **No hard wrapping in Markdown.** Write each paragraph or list item on one line and let the editor wrap it. Hard breaks make every small edit re-wrap the paragraph, and some renderers show them. Commit messages are the exception: wrap them at 72 characters.

## Tests

- Test behaviour through public interfaces, not implementation details.
- One behaviour per test. Use `pytest.mark.parametrize` for variants. Name each test after the behaviour it checks (`test_prerequisite_comes_before_its_skill`).
- Unit tests need no running services and no API key. A test that needs a service (Neo4j) or a real model gets a pytest marker, and `make test` leaves it out. Each marker has its own `make` target.
- A bug fix ships with a test that fails without the fix.
- Test data is small and hand-written, in the shape of the real dataset.

## Commits

Format: [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/).

```
type(scope): subject

optional body: why, not what
```

| Type | Use for |
|---|---|
| `feat` | new behaviour |
| `fix` | a bug fix |
| `refactor` | a code change with no behaviour change |
| `perf` | a performance improvement |
| `test` | tests only |
| `docs` | documentation only |
| `build` | dependencies, packaging, docker |
| `ci` | CI configuration |
| `chore` | repo maintenance that fits nowhere else |

- **Scope** is the package or area: `sources`, `database`, `queries`, `questions`, `explorer`, `cli`, `eval`, `scale`, `docs`, `tooling`.
- **Subject:** imperative mood ("add", not "added"), lowercase, no period. Aim for at most 50 characters; 72 is the hard limit.
- **Body** only when the reason is not obvious. At most a few lines, wrapped at 72. Say why the change was made, not what changed; the diff shows that.
- **No trailers.** No `Co-Authored-By`, no "Generated with …".
- **One purpose per commit.** Every commit passes `make check` on its own.
- **Stage by path.** Check `git status` first and add files by name, never `git add -A` or `git add .`.

```
Good:  feat(queries): rank gaps by prerequisite depth
Bad:   Added gap analysis and also fixed some bugs in the loader.
```

The `commit-msg` hook enforces the format, the lowercase subject without a trailing period, the 72-character line limit, and blocks co-author and "generated with" lines.

## Review checklist

Before every commit, review the change in this order (adapted from Google's guide):

1. **Design.** Does the change belong here, and does it fit the project rules?
2. **Functionality.** Does it do what the task asks? Check edge cases.
3. **Complexity and readability.** Can anything be removed or simplified? Look for speculative code, duplication, wrappers and nesting. Would a colleague read each function top to bottom without stopping to decode a line?
4. **Efficiency.** Any repeated work, or a query inside a loop that one query could do?
5. **Tests.** Is the behaviour and its failure path covered? Would the tests fail if the code broke?
6. **Naming.** Does each name say what it holds or does, follow the naming rules, and match the glossary?
7. **Comments and prose.** Does every comment explain a why that the code cannot? Does every docstring describe the interface without restating the code? Does the prose follow the writing rules? Does each change to a document fit its reader, and match the length and style of the sections around it?
8. **Errors.** Is any failure swallowed, or turned into a silent default?
9. **Hygiene.** `git status` shows only the intended files: no secrets, no `.env`, no build outputs. `make check` is green.
10. **Message.** Does the commit message follow the rules above?

## Dependencies

Pin images, runtimes, hooks and model IDs to the latest stable release. Check the release page (PyPI, GitHub releases, the provider's model list) at the time of pinning; never pin from memory. Add a dependency only when it replaces code we would otherwise write and maintain.

## Documentation

- Code, comments, docs and commit messages are in English.
- **Decisions** are architecture decision records in `docs/adr/`, in the [MADR](https://adr.github.io/madr/) format. Write one when a decision is hard to reverse, or when a reviewer would ask "why this way?". Write it on the day the decision is made.
- An ADR states the decision and its reasons in concepts. It names the outside tools it chooses, but not our own functions, files or commands, and it gives no measured numbers.
- An ADR's options come from a survey of standard practice, with sources, not only from our own ideas.
- Check every number and every claim about the data against the code or the data when you write it.
- An accepted ADR is not rewritten. To change a decision, write a new ADR and set the old one's status to `superseded by ADR-NNNN`.
- **The README** is for a reviewer who wants to run the system and see what it does. Update its section in the same change as the feature, so that the README always matches the code.
- **The design document** in `docs/` summarises the ADRs for the assignment. It cites them and does not repeat their full reasoning.
