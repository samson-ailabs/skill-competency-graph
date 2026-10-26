---
status: accepted
date: 2026-10-26
---

# Plan courses by fewest total hours

## Context and Problem Statement

A learner asks for the fastest path to a target role, and the gap analysis must suggest courses for each gap. The assignment defines a learning path as a sequence of skills. The word "fastest" appears only in a question template. The sample gives each course its hours, its difficulty, an SFC funding flag and the skills that it teaches. It has nothing about dates, cost or the learner's free time. Which courses should the system suggest for one gap, and which set of courses should it plan for a whole path?

Choosing the set of courses with the fewest hours that teaches every skill is the weighted set cover problem, which is NP-hard.

## Considered Options

* Solve the set cover exactly as an integer program with a MIP solver
* Take the course with the most new skills per hour, again and again (greedy)
* Search all subsets of skills exactly with dynamic programming
* Take the shortest course for each skill, one skill at a time

## Decision Outcome

Chosen option: "Solve the set cover exactly as an integer program with a MIP solver". It gives the exact plan at the size of a real course catalogue.

* A course fits a skill when its difficulty is not lower than the skill's. When either difficulty is unknown, the course fits.
* For a path, a skill counts as taught only by a course that fits. When no course fits, an easier course counts, and the plan flags the skill.
* The plan has the fewest total hours. Among plans with those hours, it has the fewest courses. Among those, its courses teach the fewest skills that are not on the path, so focused courses win. The solver runs once for each objective, in this order, so no weights are needed.
* Each course in the plan names the skills on the path that it covers, so an answer can say why the course is there. The courses follow the order of the path.
* The solver runs until it proves the optimum or reaches a time limit. When the limit stops it, the plan says that it may not be the best.
* A skill that no course teaches stays on the path with no course. A source without course data gives an empty plan.
* For one gap, the system ranks the courses instead, as learning platforms do. Courses that fit come first, then SFC-funded courses, then fewer hours. Funding comes before hours because a funded course costs the learner less.

Fewest hours is our reading of "fastest": a learner who studies a fixed number of hours each week finishes sooner with fewer hours. Answers state this assumption.

### Consequences

* Good, because the plan is exact and the solver is deterministic. When the solver proves the optimum, the same input gives the same plan.
* Good, because the plan never counts an easier course for a harder skill when a course that fits exists.
* Good, because the plan says which skills have no course or only an easier course.
* Bad, because hours are only a proxy for time. Course dates, cost after funding, the mode of study and the learner's weekly hours are not in the data.
* Bad, because the fit uses the sample's difficulty labels. The full framework states a proficiency level for each requirement instead. A real course source must therefore give a level for each skill that a course teaches.
* Bad, because the project depends on SciPy, which brings the HiGHS solver.

## More Information

**Greedy** was rejected because it misses the best plan for a sample learner. Its result can be worse than the optimum by a factor that grows with the number of skills.

**Dynamic programming over subsets** is exact, but its time grows exponentially with the number of skills. A path in the full framework has too many skills for it.

**The shortest course per skill** was rejected because it ignores that one course can teach several skills, so it often adds hours.

Lexicographic objectives follow common practice for solvers with a clear priority order. Weighted sums need weights that have no meaning to a learner.
