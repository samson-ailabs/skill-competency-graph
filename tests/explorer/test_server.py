import json
import threading
from collections.abc import Iterator, Sequence
from http import HTTPStatus
from http.client import HTTPConnection, HTTPResponse
from http.server import HTTPServer
from typing import Any
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from stubs import StubModel, build_stub_model

from skillgraph import cli
from skillgraph.domain import EntityKind
from skillgraph.explorer.chat import Chat
from skillgraph.explorer.server import answer_message, build_server
from skillgraph.queries.courses import CoursePlan
from skillgraph.queries.paths import LearningPath
from skillgraph.queries.reports import PathReport
from skillgraph.questions.answer import Answer
from skillgraph.questions.flow import build_flow
from skillgraph.questions.request import Report
from skillgraph.tuning import MAX_QUESTION_LENGTH

PAGE = "<!doctype html><title>Explorer</title>"
PATH_REPORT = PathReport(
    role_id="R1",
    learner_skill_ids=(),
    path=LearningPath(steps=[], recommendations=[], order_factors=("name",)),
    course_plan=CoursePlan([], 0, [], [], is_optimal=True),
    names={"R1": "Data Scientist"},
)


def build_chat(*intents: dict[str, Any], reports: Sequence[Report] = ()) -> Chat:
    names: dict[EntityKind, dict[str, str]] = {"role": {"R1": "Data Scientist"}}
    return Chat(
        flow=build_flow(build_stub_model(*intents), None, names),
        names_by_kind=names,
        run_request=lambda _: reports,
        phrase_answer=lambda *_: Answer("Six skills.", "", is_fallback=False, entity_ids=("R1",)),
    )


def build_body(text: str) -> bytes:
    return json.dumps({"conversation_id": str(uuid4()), "text": text}).encode()


@pytest.fixture
def server() -> Iterator[HTTPServer]:
    chat = build_chat({"kind": "role_skills", "role": "Data Scientist"})
    with build_server(0, PAGE, chat) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        yield server
        server.shutdown()
        thread.join()


def get(server: HTTPServer, host: str = "localhost") -> HTTPResponse:
    connection = HTTPConnection("127.0.0.1", server.server_port)
    connection.request("GET", "/", headers={"Host": f"{host}:{server.server_port}"})
    return connection.getresponse()


def post(server: HTTPServer, body: bytes) -> HTTPResponse:
    connection = HTTPConnection("127.0.0.1", server.server_port)
    headers = {"Host": f"localhost:{server.server_port}", "Content-Type": "application/json"}
    connection.request("POST", "/ask", body=body, headers=headers)
    return connection.getresponse()


def test_message_gets_the_reply_with_its_ids() -> None:
    chat = build_chat({"kind": "role_skills", "role": "Data Scientist"})

    response = answer_message(chat, "application/json", build_body("What does it need?"))

    assert response.status == HTTPStatus.OK
    reply = json.loads(response.body)
    assert reply == {"kind": "answer", "text": "Six skills.", "entity_ids": ["R1"], "path": None}


def test_path_of_a_reply_keeps_its_field_names_in_json() -> None:
    intent: dict[str, Any] = {
        "kind": "learning_path",
        "skills": [],
        "current_role": None,
        "role": "Data Scientist",
    }
    chat = build_chat(intent, reports=[PATH_REPORT])

    response = answer_message(chat, "application/json", build_body("How do I get there?"))

    assert json.loads(response.body)["path"]["title"] == "Learning path to Data Scientist"


def test_message_that_is_not_json_is_refused() -> None:
    response = answer_message(build_chat(), "text/plain", build_body("What does it need?"))

    assert response.status == HTTPStatus.UNSUPPORTED_MEDIA_TYPE


@pytest.mark.parametrize("text", ["", "x" * (MAX_QUESTION_LENGTH + 1)])
def test_message_without_a_question_of_a_valid_length_is_refused(text: str) -> None:
    response = answer_message(build_chat(), "application/json", build_body(text))

    assert response.status == HTTPStatus.BAD_REQUEST


def test_server_serves_the_page_at_its_root(server: HTTPServer) -> None:
    response = get(server)

    assert response.status == HTTPStatus.OK
    assert response.read().decode() == PAGE


def test_server_refuses_a_request_for_another_host_name(server: HTTPServer) -> None:
    response = get(server, host="attacker.test")

    assert response.status == HTTPStatus.FORBIDDEN


def test_server_refuses_a_body_longer_than_a_message(server: HTTPServer) -> None:
    response = post(server, b"x" * 20 * MAX_QUESTION_LENGTH)

    assert response.status == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


def test_server_answers_a_message_at_ask(server: HTTPServer) -> None:
    response = post(server, build_body("What does a Data Scientist need?"))

    assert response.status == HTTPStatus.OK
    assert json.loads(response.read())["text"] == "Six skills."


@pytest.mark.neo4j
@pytest.mark.usefixtures("sample_database")
def test_serve_answers_a_learning_path_question_with_its_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    intent: dict[str, Any] = {
        "kind": "learning_path",
        "skills": [],
        "current_role": None,
        "role": "Data Scientist",
    }
    model = StubModel(
        messages=iter([AIMessage(content="Here is the path.")]), replies=[intent], calls=[]
    )
    monkeypatch.setattr(cli, "build_chat_model", lambda *_: model)
    replies = []

    def ask_once(server: HTTPServer, **_: bool) -> None:
        with server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            response = post(server, build_body("How do I become a Data Scientist?"))
            replies.append(json.loads(response.read()))
            server.shutdown()
            thread.join()

    monkeypatch.setattr(cli, "_run_server", ask_once)

    cli.serve(port=0, open_page=False)

    assert replies[0]["kind"] == "answer"
    assert replies[0]["text"] == "Here is the path."
    assert replies[0]["path"]["title"] == "Learning path to Data Scientist"
    assert "ROL-01" in replies[0]["entity_ids"]
