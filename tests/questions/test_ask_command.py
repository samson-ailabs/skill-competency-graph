import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from stubs import StubModel
from typer.testing import CliRunner

from skillgraph import cli
from skillgraph.questions.answer import phrase_answer

RUNNER = CliRunner()


def use_model(monkeypatch: pytest.MonkeyPatch, *intents: dict[str, Any], answer: str = "") -> None:
    model = StubModel(messages=iter([AIMessage(content=answer)]), replies=list(intents), calls=[])
    monkeypatch.setattr(cli, "build_chat_model", lambda *_: model)


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_ask_puts_the_follow_up_and_reads_the_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    use_model(monkeypatch, {"kind": "role_skills", "role": "data analyst"}, answer="Four skills.")
    questions: list[str] = []

    def record_question(model: Any, question: str, *arguments: Any) -> Any:
        questions.append(question)
        return phrase_answer(model, question, *arguments)

    monkeypatch.setattr(cli, "phrase_answer", record_question)

    run = RUNNER.invoke(cli.app, ["ask", "What does a data analyst need?"], input="health\n")

    assert run.exit_code == 0
    assert "FinTech Data Analyst or Health Data Analyst?" in run.stderr
    assert run.stdout.splitlines()[-1] == "Four skills."
    [question] = questions
    assert question.startswith("What does a data analyst need?")
    assert question.endswith("health")


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_ask_says_what_it_answers_when_the_question_is_out_of_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_model(monkeypatch, {"kind": "out_of_scope"})

    run = RUNNER.invoke(cli.app, ["ask", "What's the weather?"])

    assert run.exit_code == 0
    assert run.stdout.startswith("I can answer questions about")


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_ask_as_json_gives_the_request_the_answer_and_the_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_model(monkeypatch, {"kind": "role_skills", "role": "Data Scientist"}, answer="Six skills.")

    run = RUNNER.invoke(cli.app, ["ask", "What does a Data Scientist need?", "--json"])

    output = json.loads(run.stdout)
    assert output["outcome"]["role_id"] == "ROL-01"
    assert output["answer"] == "Six skills."
    assert output["reports"][0]["role_id"] == "ROL-01"
