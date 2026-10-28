import json
import logging
from pathlib import Path

import pytest
from typer.testing import CliRunner

from skillgraph.cli import app

RUNNER = CliRunner()


def shows_warnings(*options: str, dataset_path: Path) -> bool:
    try:
        RUNNER.invoke(app, [*options, "audit", str(dataset_path)])
        return logging.getLogger("skillgraph.questions.resolve").isEnabledFor(logging.WARNING)
    finally:
        logging.getLogger("skillgraph").setLevel(logging.NOTSET)


def test_warnings_are_hidden_by_default(dataset_path: Path) -> None:
    assert not shows_warnings(dataset_path=dataset_path)


def test_verbose_shows_warnings(dataset_path: Path) -> None:
    assert shows_warnings("--verbose", dataset_path=dataset_path)


def test_audit_prints_the_findings(dataset_path: Path) -> None:
    run = RUNNER.invoke(app, ["audit", str(dataset_path)])

    assert run.exit_code == 0
    assert "## Coverage gaps" in run.stdout


def test_audit_prints_the_findings_as_json(dataset_path: Path) -> None:
    run = RUNNER.invoke(app, ["audit", str(dataset_path), "--json"])

    assert run.exit_code == 0
    assert json.loads(run.stdout)["counts"]["roles"] > 0


@pytest.mark.parametrize("economies", [["Digital", "Digital"], ["Digital", "Blue"]])
def test_transfer_needs_two_different_economies(economies: list[str]) -> None:
    run = RUNNER.invoke(app, ["transfer", *economies])

    assert run.exit_code == 2


@pytest.mark.neo4j
@pytest.mark.usefixtures("empty_database")
def test_ingest_prints_the_counts(dataset_path: Path) -> None:
    run = RUNNER.invoke(app, ["ingest", str(dataset_path), "--json"])

    assert run.exit_code == 0
    assert json.loads(run.stdout)["Skill"] > 0


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_path_of_a_profile_lists_the_steps() -> None:
    run = RUNNER.invoke(app, ["path", "--profile", "LP-01"])

    assert run.exit_code == 0
    assert "Learning path to Data Scientist, in order:" in run.stdout


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_path_as_json_names_each_field() -> None:
    run = RUNNER.invoke(
        app, ["path", "--role", "Data Scientist", "--skill", "Python Programming", "--json"]
    )

    [report] = json.loads(run.stdout)
    assert report["learner_skill_ids"] == ["SKL-01"]
    assert {"skill_id", "is_gap", "needed_for"} <= report["path"]["steps"][0].keys()


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_gaps_take_a_current_role() -> None:
    run = RUNNER.invoke(
        app, ["gaps", "--role", "Sustainability Consultant", "--current-role", "ROL-03"]
    )

    assert run.exit_code == 0
    assert "Skill gaps for Sustainability Consultant" in run.stdout


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_explore_writes_the_page_with_the_sample_learners(tmp_path: Path) -> None:
    page = tmp_path / "explorer.html"

    run = RUNNER.invoke(app, ["explore", "--output", str(page), "--no-open"])

    assert run.exit_code == 0
    assert "LP-01 · Alex (Career Switcher)" in page.read_text()


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_explore_reports_a_page_that_it_cannot_write(tmp_path: Path) -> None:
    page = tmp_path / "missing folder" / "explorer.html"

    run = RUNNER.invoke(app, ["explore", "--output", str(page), "--no-open"])

    assert run.exit_code == 1
    assert "cannot write" in run.output


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_explore_selects_the_profile_that_it_is_given() -> None:
    run = RUNNER.invoke(app, ["explore", "--profile", "LP-02", "--json"])

    output = json.loads(run.stdout)
    assert output["paths"][output["start_index"]]["label"].startswith("LP-02")


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_explore_adds_a_custom_learner_and_selects_it() -> None:
    run = RUNNER.invoke(app, ["explore", "--role", "Data Scientist", "--json"])

    output = json.loads(run.stdout)
    assert [path["label"] for path in output["paths"]][-1] == "Custom learner"
    assert output["start_index"] == len(output["paths"]) - 1


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_transfer_prints_the_evidence() -> None:
    run = RUNNER.invoke(app, ["transfer", "Digital", "Care"])

    assert run.exit_code == 0
    assert "1. Generative AI:" in run.stdout


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--role", "Data Scientist", "--skill", "Python"], "did you mean: Python Programming?"),
        (["--role", "Astronaut"], 'no role is called "Astronaut"'),
        (["--profile", "LP-01", "--role", "Data Scientist"], "not both"),
        (["--profile", "LP-99"], "no profile LP-99"),
        (["--skill", "Python Programming"], "give the target role, or a profile"),
        (["--role", "Data Scientist", "--dataset", "README.md"], "only serves a profile"),
    ],
)
def test_unclear_learner_is_a_usage_error(arguments: list[str], message: str) -> None:
    run = RUNNER.invoke(app, ["path", *arguments])

    assert run.exit_code == 2
    # Typer wraps the error in a box, so the message can break across its border.
    assert message in " ".join(run.output.replace("│", " ").split())
