# Dataset Card for the SkillsFuture sample

This card follows the structure of the [Hugging Face dataset card template](https://huggingface.co/docs/hub/datasets-cards). Sections that do not apply to this dataset, such as Annotations and Citation, are left out.

## Dataset Details

### Dataset Description

The file is a curated subset of Singapore's SkillsFuture Skills Framework, provided with the take-home assignment. It has 8 sectors, 12 tracks, 52 skills, 18 roles and 30 courses, linked by 116 edges. It also has 3 sample learner profiles and 5 sample questions. The file is `data/skillsfuture_dataset.json`, documented by `data/README.md`.

- **Curated by:** HeyHi, for the take-home assignment
- **Language:** English
- **License:** not stated for the sample. The course directory is published under the [Singapore Open Data Licence](https://data.gov.sg/open-data-licence); the Skills Framework dataset is published under the Jobs-Skills Portal terms of use.

The system loads this file into a domain model that does not depend on the file's format ([ADR-0001](adr/0001-separate-source-format-from-domain-model.md)) and that follows the full Skills Framework ([ADR-0002](adr/0002-base-domain-model-on-skills-framework.md)). The terms used here are defined in the glossary in [CONTRIBUTING.md](../CONTRIBUTING.md#naming).

### Dataset Sources

| Source | Role in this project |
|---|---|
| `data/skillsfuture_dataset.json`, with `data/README.md` | The provided sample. The system loads it. |
| [SkillsFuture Skills Framework dataset](https://jobsandskills.swda.gov.sg/skills-frameworks) (Jobs-Skills Portal) | The full framework. We used it to check the domain model, not as input. |
| [Skills Demand for the Future Economy 2025](https://jobsandskills.skillsfuture.gov.sg/sdfe-2025) | The origin of the economies, priority skills and transferability. |
| [MySkillsFuture Course Directory](https://data.gov.sg/datasets/d_b5802b76f409764c16dde4bf2feb19cd/view) | The origin of the course data. |

## Uses

### Direct Use

- Build the skill graph and run the structured queries: learning path, gap analysis and transferability.
- Test the queries with the sample learner profiles, and the natural-language layer with the sample questions.

### Out-of-Scope Use

- Career or training advice for real learners. The sample is small, and some of its attributes have no public source (see Bias, Risks, and Limitations).
- Statements about the whole SkillsFuture framework, or about current labour demand. The sample covers 18 of about 2,000 roles.

## Dataset Structure

The source model reads the file with its own field names. The build step maps each field to the domain model.

| Source field | Domain field | Value set or type |
|---|---|---|
| `sectors[].id, name, description` | `Sector.id, name, description` | text |
| `sectors[].economy` | `Sector.economy` | Digital, Care, Green |
| `skill_tracks[]` | `Track` | text; `sector_id` refers to a sector |
| `skills[].id, name` | `Skill.id, name` | text |
| `skills[].difficulty` | `Skill.difficulty` | Foundation, Intermediate, Advanced |
| `skills[].economy` | `Skill.economy` | Digital, Care, Green |
| `skills[].transferability` | `Skill.transferability` | High, Medium, Low |
| `skills[].sdfe_priority` | `Skill.is_sdfe_priority` | true or false |
| `skills[].track_ids[]` | `TrackSkill` records | one record per track |
| `job_roles[]` | `Role` | `seniority`: Junior, Mid, Mid-Senior, Senior |
| `courses[].id, name, provider, duration_hours, difficulty` | `Course` | hours greater than 0 |
| `courses[].sfc_funded` | `Course.is_sfc_funded` | true or false |
| `courses[].skill_ids[]` | `CourseSkill` records | one record per skill |
| `edges.sector_has_track[]` | (check only) | must agree with `skill_tracks[].sector_id` |
| `edges.skill_required_by_role[]` | `RoleRequirement` | `source` is the skill, `target` is the role |
| `edges.skill_prerequisite_of[]` | `Prerequisite` | `source` comes before `target`; `note` is kept and gives the strength |
| `sample_learner_profiles[]` | `LearnerProfile` | test data |
| `sample_queries[]` | (not mapped) | test data for the natural-language layer |

IDs in the file follow a prefix convention (`SEC-01`, `SKL-01`). Only the source model checks it; the domain model accepts any ID, because other sources use other codes.

## Dataset Creation

### Curation Rationale

HeyHi curated the sample for the assignment, so that candidates can focus on graph modelling, queries and the language layer instead of data preparation. The selection criteria are not published.

### Source Data

#### Data Collection and Processing

The system processes the file in two steps:

1. The source model checks the file's shape. Unknown fields, wrong ID formats and values outside the documented value sets stop the load.
2. The build step maps the file to the domain model. It renames fields to the glossary terms, and turns the IDs that records embed (`track_ids`, `skill_ids`) into relation records. The domain model then checks that every ID is unique and that every reference resolves.

Normalisation rules:

- A track's sector comes from `skill_tracks[].sector_id`. The build step checks that `sector_has_track` gives the same pairs.
- The prerequisite `note` keeps the source's words. A note with the word "prerequisite" gives a hard prerequisite; other wording gives a soft one ([ADR-0005](adr/0005-build-learning-paths-from-hard-and-soft-prerequisites.md)).
- Attributes that only the sample has are optional in the domain model (ADR-0002).

#### Who are the source data producers?

SkillsFuture Singapore, now the Skills and Workforce Development Agency, publishes the Skills Framework, the SDFE report and the course directory. HeyHi selected and simplified the records for the sample.

### Personal and Sensitive Information

The data describes sectors, skills, roles and courses. It contains no personal data. The three learner profiles are fictional.

## Bias, Risks, and Limitations

### Data quality

Run `make audit` to print these numbers. They describe the provided file on 2026-10-25.

**Integrity.** Every ID is unique and every reference resolves. The loader enforces this, so a broken file does not load. The prerequisites have no cycle.

**Completeness.** The file gives every optional attribute that it has a field for. Two attributes of the domain model are always missing, because the sample has no field for them. These are the track of a role (18 of 18) and the proficiency level of a role requirement (74 of 74).

**Coverage gaps.**

- Every role requires at least one skill, and every skill is in at least one track.
- No role requires 6 skills: Natural Language Processing, Computer Vision, Blockchain & DLT, Care Coordination Technology, Client Communications, Energy Management & Optimisation.
- No course teaches 9 skills: Security Architecture, Regulatory Technology (RegTech), Patient Data Analytics, Clinical Decision Support Systems, EdTech Platform Development, Care Coordination Technology, Client Communications, Building Energy Modelling, Sustainable Engineering.

**Prerequisites.**

- 24 prerequisites are hard: their notes use the word "prerequisite". The other 6 are soft: their notes use weaker words such as "supports", "helps with" or "helpful for".
- One prerequisite goes from a harder skill to an easier one: Generative AI (Intermediate) comes before Prompt Engineering (Foundation).
- For 4 roles, a required skill has a hard prerequisite that the role itself does not list, so a learning path adds it ([ADR-0005](adr/0005-build-learning-paths-from-hard-and-soft-prerequisites.md)). The largest case is Cloud Solutions Architect, with 3 such skills. With soft prerequisites counted too, 7 roles would get up to 6 extra skills: for Learning Experience Designer, the chain behind Prompt Engineering would add Generative AI, Machine Learning, Python Programming and Statistical Analysis. A path adds only Data Analytics for this role, through the hard prerequisite of Learning Analytics.

**Links across economies.** Most role requirements stay inside one economy: Digital to Digital 50, Care to Care 12, Green to Green 8. The links across economies are:

- Roles that require a skill of another economy: Health Data Analyst requires Data Analytics and SQL & Database Management; Learning Experience Designer requires Prompt Engineering; EdTech Product Developer requires Generative AI. All four are Digital skills required by Care roles.
- Tracks that contain a skill of another economy: Learning Design & Technology contains Generative AI and Prompt Engineering; Software & Applications contains EdTech Platform Development; FinTech & Analytics contains ESG Reporting.
- Prerequisites across economies: Data Analytics comes before Patient Data Analytics and before Learning Analytics.

No Green role requires a skill of another economy. The only link between the Digital and Green economies is ESG Reporting, a Green skill in a Digital track.

### Differences between the file and its README

| `data/README.md` says | The file has |
|---|---|
| Job roles have a `description` | no role description |
| Seniority is Junior, Mid or Senior | Mid, Mid-Senior and Senior; no Junior |
| `skill_required_by_role` has `importance` (Core or Supporting) | no importance |
| Courses have `mode`, `certification` and `url` | none of these; it has `difficulty` and `sfc_funded`, which the README does not list |
| Sample queries are in `sample_nl_queries`, with expected output hints | the key is `sample_queries`, with plain questions only |
| The Digital economy has 4 sectors | 3 Digital sectors (8 sectors in total: 3 Digital, 3 Care, 2 Green) |

### Differences from the full Skills Framework

We profiled the public Skills Framework dataset (file of July 2026) to check that the model holds beyond the sample.

| | Sample | Skills Framework |
|---|---|---|
| Sectors | 8 | 39 |
| Tracks | 12 | 250 |
| Roles | 18 | 2,030 |
| Skills | 52 | 2,388 unique skills |
| Role requirements | 74 | 43,958 pairs of a role and a skill title, in 44,535 rows |
| Proficiency level on a requirement | no | yes: 1 to 6, or Basic to Advanced |
| Skill-to-skill prerequisites | yes | no |
| Economy, priority, transferability | yes | no; they come from the SDFE report |
| Role seniority | yes | no; it shows only in role titles |
| Course-to-skill links, course difficulty | yes | not published |

The sample's transferability is a label for each skill, not a value for a pair of economies. The SDFE report defines transferability as the number of job roles that require a skill.

### Recommendations and assumptions

- Follow the file, not its README. Where the README documents a value that the file does not use, such as Junior seniority, the domain model accepts it.
- Treat prerequisites, difficulty, economy, transferability, seniority and course links as sample-only. A query that uses them must still work when a source does not give them.
- When a learning path needs a skill that no course teaches, report it instead of dropping the skill.
- Base transferability between economies on graph evidence, and say so when the graph has none, such as from Digital to Green ([ADR-0008](adr/0008-rank-transferable-skills-by-target-role-share.md)).
- In a learning path or a gap analysis, treat a learner who names a current role as having every skill that the role requires. Add the skills that the learner names. Learner profiles hold no levels, so the profile cannot say how well the learner knows each skill.
