# Command line

`uv run skillgraph --help` lists the commands, and `uv run skillgraph COMMAND --help` lists the options of one command.

- `path`, `gaps` and `explore` take graph IDs or names, such as `ROL-01` or `"data scientist"`; case and punctuation in a name do not matter. A name that is not a full title stops the command. When the name is part of some titles, the error lists them.
- `transfer` takes two of `Digital`, `Care` and `Green`, as written here.
- `ask` takes a question in plain English and runs the natural-language layer. It needs `ANTHROPIC_API_KEY`, and its answers differ in wording between runs.
- Every command except `serve` prints JSON instead of text with `--json`.
- `--verbose` before the command shows warnings, such as a failed call to the decision model.
- A usage error exits with code 2. A missing service or key, or a busy port, exits with code 1.

The outputs below come from the provided dataset.

## ingest

Writes the dataset into Neo4j, replacing what is there, and prints the counts.

```console
$ uv run skillgraph ingest
- CONTAINS: 66
- Course: 30
- HAS: 12
- IN_SECTOR: 18
- PREREQUISITE_OF: 30
- REQUIRED_BY: 74
- Role: 18
- Sector: 8
- Skill: 52
- TEACHES: 55
- Track: 12
```

With `--json`, the same counts come as one object:

```console
$ uv run skillgraph ingest --json
{
  "CONTAINS": 66,
  "Course": 30,
  "HAS": 12,
  "IN_SECTOR": 18,
  "PREREQUISITE_OF": 30,
  "REQUIRED_BY": 74,
  "Role": 18,
  "Sector": 8,
  "Skill": 52,
  "TEACHES": 55,
  "Track": 12
}
```

## audit

Prints the data quality findings of the dataset in five sections: counts, missing attributes, coverage gaps, prerequisites, and links across economies. [The dataset card](dataset-card.md) explains the findings. The first section:

```console
$ uv run skillgraph audit
## Counts

- sectors: 8
- tracks: 12
- skills: 52
- roles: 18
- courses: 30
- track_skills: 66
- role_requirements: 74
- prerequisites: 30
- course_skills: 55
```

## path

Prints the learning path to a role, in order, with the course plan of the fewest total hours. The learner is a sample profile, or `--role` with any of `--skill` (repeatable) and `--current-role`.

```console
$ uv run skillgraph path --profile LP-01
The learner has these skills, which the analysis already counts: Data Analytics, Agile Project Management, Data Visualisation

Learning path to Data Scientist, in order:
1. Python Programming: Data Scientist requires it; it is a hard prerequisite of Machine Learning
2. SQL & Database Management: Data Scientist requires it
3. Statistical Analysis: Data Scientist requires it; it is a hard prerequisite of Machine Learning
4. Machine Learning: Data Scientist requires it
A hard prerequisite must come before its skill. A soft prerequisite on the path comes before its skill too, but only as a suggestion. Any other order follows difficulty, then the skill name, not a prerequisite.
No prerequisite on the path places these steps; their order follows difficulty, then the skill name: SQL & Database Management.

Course plan with the fewest total hours (108 hours):
- Data Visualisation with Python & Tableau (NUS-ISS, 24 hours, SFC-funded) covers Python Programming
- SQL for Data Professionals (Temasek Polytechnic, 24 hours, SFC-funded) covers SQL & Database Management
- Machine Learning Fundamentals (NTU PaCE, 60 hours, SFC-funded) covers Statistical Analysis, Machine Learning
The fastest path means the fewest total course hours.
```

## gaps

Prints the skill gaps for a role, the most important first, with the reasons and the courses for each. A current role counts as all the skills that it requires.

```console
$ uv run skillgraph gaps --role "Sustainability Consultant" --current-role "Health Data Analyst"
The learner has these skills, which the analysis already counts: Data Analytics, SQL & Database Management, Health Informatics, Patient Data Analytics

Skill gaps for Sustainability Consultant, the most important first:
1. Sustainability Management: other gaps need it first; few other roles need it
   Courses: Sustainability Strategy for Leaders (SMU Academy, 16 hours, SFC-funded)
2. Carbon Accounting: few other roles need it
   Hard prerequisites that the learner must learn first: Sustainability Management
   Courses: Carbon Accounting & ESG Reporting (Singapore Green Building Council, 24 hours, SFC-funded)
3. ESG Reporting: few other roles need it
   Hard prerequisites that the learner must learn first: Sustainability Management
   Courses: Sustainability Strategy for Leaders (SMU Academy, 16 hours, SFC-funded), Carbon Accounting & ESG Reporting (Singapore Green Building Council, 24 hours, SFC-funded)
4. Sustainable Engineering: no factor sets it apart
   No course teaches it.
```

## transfer

Prints the skills of one economy that transfer best to another, with the evidence for each.

```console
$ uv run skillgraph transfer Digital Care
Digital skills that transfer to Care, the best first:
1. Generative AI: required by 1 of the 4 Care roles: EdTech Product Developer; in a Care track: Learning Design & Technology
2. Prompt Engineering: required by 1 of the 4 Care roles: Learning Experience Designer; in a Care track: Learning Design & Technology
3. Data Analytics: required by 1 of the 4 Care roles: Health Data Analyst; a prerequisite of a Care skill: Patient Data Analytics, Learning Analytics
4. SQL & Database Management: required by 1 of the 4 Care roles: Health Data Analyst
```

## ask

Answers a question in plain English, of one of the three kinds below. When a detail is missing or unclear, the command asks back and waits for the reply.

The skills that a role needs:

```console
$ uv run skillgraph ask "What skills does a Data Scientist need?"
A Data Scientist role requires these six skills:

1. SQL & Database Management
2. Machine Learning
3. Data Analytics
4. Data Visualisation
5. Python Programming
6. Statistical Analysis

The graph links these skills to the role as requirements. It doesn't rank them or say which to learn first, and it doesn't describe what each skill involves.
```

The fastest path to a role:

```console
$ uv run skillgraph ask "I know Python and SQL. What's the fastest path to becoming an AI Engineer?"
You already have Python Programming and SQL & Database Management, so those are not in the path. Under this plan, the fastest route to AI / Machine Learning Engineer is the one with the fewest course hours, 188 in total.

1. Statistical Analysis, through Machine Learning Fundamentals (60 hours). It is a hard prerequisite of Machine Learning, so it must come first.
2. AI Ethics & Governance, through Responsible AI & Governance (24 hours). AI / Machine Learning Engineer requires it. No prerequisite fixes its place, so its position follows difficulty and required level.
3. DevOps & CI/CD, through MLOps & Model Deployment (32 hours). It is a hard prerequisite of MLOps.
4. Machine Learning, also covered by Machine Learning Fundamentals. AI / Machine Learning Engineer requires it, and it is a hard prerequisite of Deep Learning and MLOps.
5. Generative AI, through AI in Education & Adaptive Learning (32 hours). AI / Machine Learning Engineer requires it. Machine Learning is only a soft prerequisite here, so taking it first is a suggestion.
6. Deep Learning, through Deep Learning & Neural Networks (40 hours). AI / Machine Learning Engineer requires it.
7. MLOps, also covered by MLOps & Model Deployment. AI / Machine Learning Engineer requires it.
```

The skills that transfer between economies:

```console
$ uv run skillgraph ask "Which Digital skills transfer best to the Care economy?"
Here is how the Care-related digital skills rank, starting with the strongest transfer.

1. Generative AI comes first. It is required for EdTech Product Developer, one of the four Care roles, and it belongs to the Care track Learning Design & Technology.
2. Prompt Engineering comes second. It is required for Learning Experience Designer, another of the four Care roles, and it also belongs to Learning Design & Technology.
3. Data Analytics comes third. It is required for Health Data Analyst, and it is listed as a prerequisite for two Care skills, Patient Data Analytics and Learning Analytics.
4. SQL & Database Management comes fourth. It is required for Health Data Analyst and has no other Care link in the available information.

The ranking reflects how many Care roles and tracks each skill connects to, with the first two skills linked to a track as well as a role. The information does not show how much each skill matters within those roles, so the order reflects connections rather than depth of use.
```

A question with an unclear name gets a follow-up question first. Here the learner replies "the healthcare one":

```console
$ uv run skillgraph ask "What skills does a data analyst need?"
Which role do you mean by "data analyst": FinTech Data Analyst or Health Data Analyst? the healthcare one
The closest match in the skill graph is Health Data Analyst, which requires these skills:

1. Health Informatics
2. Patient Data Analytics
3. SQL & Database Management
4. Data Analytics

The graph covers only this health-focused role, so I can't tell you what skills a general data analyst needs.
```

## explore

Writes a web page to explore the graph, and opens it in the browser. The page needs no server, but it needs internet access. It loads two libraries from a CDN: [AntV G6](https://g6.antv.antgroup.com/) for the graph and [Basecoat](https://basecoatui.com/) for the controls.

```console
$ uv run skillgraph explore
Wrote <temp folder>/skillgraph-explorer-<random part>.html
```

Each run writes the page to a new file in the system's temp folder. `--output` sets another place, and `--no-open` only writes the page. `--json` prints the page data instead of writing the page.

The learner menu holds the sample profiles of the dataset; `--dataset` names another file for them. `--profile` makes the page open on one of them. `--role` adds a "Custom learner" to the menu, and the page opens on it; `--skill` and `--current-role` are optional. The button next to the title switches between the light and the dark theme.

The **Roadmap** tab lists the steps of the learner's path, with the reason and the courses for each step. It also notes what the course plan leaves out. Next to the list, the graph draws the steps, the courses of the plan and the target role. It also draws the soft prerequisites that the learner could add. A click on a step traces its links.

![The learning path of LP-01, with Python Programming traced](images/explorer-roadmap.png)

The **Graph** tab draws every sector, track, role, skill and course. That suits a graph of the sample's size; the full framework would need a filter, such as by sector, before it draws. A click on a node shows its neighbours, its attributes and its relationships, with the source's note for each prerequisite. The search box finds a node by name, and the filters hide a kind of node. The learner's plan and skills stay marked on the graph.

![Machine Learning and its neighbours, with the path of LP-01](images/explorer-graph.png)

The **Insights** tab sums up the graph: the most demanded skills, the role requirements across economies, the transferability labels and the course catalogue. A click on a skill name opens it in the Graph tab.

![The insights of the sample graph](images/explorer-insights.png)

## serve

Serves the explorer page on localhost, with a chat at the bottom of the page that answers questions as `ask` does. Like `ask`, it needs `ANTHROPIC_API_KEY`, and each question costs money.

```console
$ uv run skillgraph serve
Serving the explorer at http://localhost:8000/; press Ctrl+C to stop.
```

`--port` sets another port, and `--no-open` does not open the browser. The page has the data of `explore` with its default options.

On the Graph tab, an answer marks the nodes that its facts name. An answer with a learning path adds the path to the learner menu and opens it on the Roadmap tab. A follow-up question marks the candidate roles or skills, and the next message replies to it.

The server answers only requests to `localhost` or `127.0.0.1` on its port, and only messages sent as JSON. Another site in the browser cannot ask questions through it, so it cannot spend the API key. The server keeps the conversations in memory until it stops.
