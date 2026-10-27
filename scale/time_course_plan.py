"""Times the system's course plan on synthetic catalogues, as no source links courses to skills."""

import random
import statistics
import time

from skillgraph.domain import Course, CourseOffer, Skill
from skillgraph.queries.courses import find_course_plan

# (skills on the path, courses that teach them): a framework path, a long one, a stress test.
SIZES = [(16, 200), (30, 500), (80, 3000)]
RUN_COUNT = 5
MAX_SKILLS_PER_COURSE = 3
MIN_COURSE_HOURS = 4
MAX_COURSE_HOURS = 80


def main() -> None:
    """Prints the time range of several runs for each size, and whether each plan is proven best."""
    for skill_count, course_count in SIZES:
        seconds = []
        optimal_count = 0
        for seed in range(RUN_COUNT):
            skills, offers = build_catalogue(random.Random(seed), skill_count, course_count)

            start = time.perf_counter()
            plan = find_course_plan(skills, offers)
            seconds.append(time.perf_counter() - start)
            optimal_count += plan.is_optimal

        print(
            f"{skill_count} skills, {course_count} courses: "
            f"{min(seconds) * 1000:.0f} to {max(seconds) * 1000:.0f} ms "
            f"(median {statistics.median(seconds) * 1000:.0f} ms), "
            f"proven best in {optimal_count} of {RUN_COUNT} runs"
        )


def build_catalogue(
    random_numbers: random.Random, skill_count: int, course_count: int
) -> tuple[list[Skill], list[CourseOffer]]:
    """Returns the path's skills and courses that each teach one to three of them."""
    skills = [Skill(id=f"S{number}", name=f"Skill {number}") for number in range(skill_count)]
    skill_ids = [skill.id for skill in skills]

    offers = []
    for number in range(course_count):
        course_skill_ids = random_numbers.sample(
            skill_ids, random_numbers.randint(1, MAX_SKILLS_PER_COURSE)
        )
        hours = random_numbers.randint(MIN_COURSE_HOURS, MAX_COURSE_HOURS)
        course = Course(
            id=f"C{number}", name=f"Course {number}", provider="P", duration_hours=hours
        )
        offers.append(CourseOffer(course, frozenset(course_skill_ids)))

    return skills, offers


if __name__ == "__main__":
    main()
