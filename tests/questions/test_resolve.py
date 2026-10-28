from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from stubs import build_stub_client

from skillgraph.config import Settings
from skillgraph.domain import EntityKind
from skillgraph.questions.resolve import (
    NO_MATCH,
    Mention,
    Resolution,
    build_decision_client,
    choose_candidate,
    decide_resolution,
    is_rejection,
    resolve_mentions,
)
from skillgraph.tuning import DECISION_RETRIES

NAMES: dict[EntityKind, dict[str, str]] = {
    "role": {"R1": "Full-Stack Developer", "R2": "Data Analyst", "R3": "Data Analyst"},
    "skill": {"K1": "Python Programming", "K2": "Containerisation & Orchestration"},
}
QUESTION = "I know k8s and pyhton. How do I become a full stack developer?"
K8S = Mention("skill", "k8s")
PYTHON_TYPO = Mention("skill", "pyhton")
CANDIDATES = {"R2": "FinTech Data Analyst", "R3": "Health Data Analyst"}
DATA_ANALYST = Mention("role", "data analyst")


def test_title_that_differs_only_in_case_and_punctuation_matches_without_the_model() -> None:
    mention = Mention("role", "full stack developer")

    assert resolve_mentions(QUESTION, [mention], NAMES, client=None) == [
        Resolution(mention, "R1", ())
    ]


def test_title_that_two_entities_share_is_ambiguous() -> None:
    mention = Mention("role", "data analyst")

    assert resolve_mentions(QUESTION, [mention], NAMES, client=None) == [
        Resolution(mention, None, ("R2", "R3"))
    ]


def test_word_inside_several_titles_is_ambiguous_without_the_model() -> None:
    mention = Mention("role", "analyst")

    assert resolve_mentions(QUESTION, [mention], NAMES, client=None) == [
        Resolution(mention, None, ("R2", "R3"))
    ]


def test_name_inside_no_title_resolves_to_nothing_without_the_model() -> None:
    assert resolve_mentions(QUESTION, [K8S], NAMES, client=None) == [Resolution(K8S, None, ())]


def test_name_inside_one_title_offers_it_without_the_model() -> None:
    mention = Mention("skill", "python")

    assert resolve_mentions(QUESTION, [mention], NAMES, client=None) == [
        Resolution(mention, None, ("K1",))
    ]


def test_names_without_exact_title_go_to_the_model_in_one_request() -> None:
    requests: list[dict[str, Any]] = []
    client = build_stub_client(
        {
            "mention_0": {"K2": 0.97, "K1": 0.01, NO_MATCH: 0.02},
            "mention_1": {"K1": 0.95, "K2": 0.01, NO_MATCH: 0.04},
        },
        requests,
    )
    exact = Mention("role", "Full-Stack Developer")

    resolutions = resolve_mentions(QUESTION, [K8S, exact, PYTHON_TYPO], NAMES, client)

    assert resolutions == [
        Resolution(K8S, "K2", ()),
        Resolution(exact, "R1", ()),
        Resolution(PYTHON_TYPO, "K1", ()),
    ]
    assert len(requests) == 1
    assert requests[0]["questions"].keys() == {"mention_0", "mention_1"}


def test_model_chooses_among_every_entity_of_the_kind_and_no_match() -> None:
    requests: list[dict[str, Any]] = []
    client = build_stub_client({"mention_0": {NO_MATCH: 1.0}}, requests)

    resolve_mentions(QUESTION, [K8S], NAMES, client)

    criteria = requests[0]["questions"]["mention_0"]["criteria"]
    assert criteria.keys() == {"K1", "K2", NO_MATCH}
    assert requests[0]["state"] == QUESTION


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"answers": "wrong shape"}),
        httpx.Response(200, json={"answers": {}}),
        httpx.Response(200, json={"answers": {"mention_0": {"probabilities": {"K9": 1.0}}}}),
    ],
    ids=["outage", "not json", "wrong shape", "missing answer", "option not offered"],
)
def test_model_without_a_valid_answer_leaves_the_name_to_a_clarification(
    response: httpx.Response,
) -> None:
    client = httpx.Client(
        base_url="https://jev.test", transport=httpx.MockTransport(lambda _: response)
    )

    assert resolve_mentions(QUESTION, [K8S], NAMES, client) == [Resolution(K8S, None, ())]


def test_name_inside_one_title_still_goes_to_the_model() -> None:
    python = Mention("skill", "python")
    client = build_stub_client({"mention_0": {"K1": 0.97, NO_MATCH: 0.03}}, [])

    assert resolve_mentions(QUESTION, [python], NAMES, client) == [Resolution(python, "K1", ())]


def test_model_without_a_valid_answer_still_offers_the_one_containing_title() -> None:
    client = httpx.Client(
        base_url="https://jev.test", transport=httpx.MockTransport(lambda _: httpx.Response(503))
    )
    python = Mention("skill", "python")

    assert resolve_mentions(QUESTION, [python], NAMES, client) == [
        Resolution(python, None, ("K1",))
    ]


def test_dropped_connection_is_tried_again() -> None:
    requests: list[dict[str, Any]] = []
    stub = build_stub_client({"mention_0": {"K2": 0.97, NO_MATCH: 0.03}}, requests)
    drops = [httpx.RemoteProtocolError("Server disconnected")]

    def answer(request: httpx.Request) -> httpx.Response:
        if drops:
            raise drops.pop()

        return stub.send(request)

    client = httpx.Client(base_url="https://jev.test", transport=httpx.MockTransport(answer))

    assert resolve_mentions(QUESTION, [K8S], NAMES, client) == [Resolution(K8S, "K2", ())]


def test_connection_that_keeps_dropping_leaves_the_name_to_a_clarification() -> None:
    requests: list[httpx.Request] = []

    def drop(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise httpx.RemoteProtocolError("Server disconnected")

    client = httpx.Client(base_url="https://jev.test", transport=httpx.MockTransport(drop))

    assert resolve_mentions(QUESTION, [K8S], NAMES, client) == [Resolution(K8S, None, ())]
    assert len(requests) == DECISION_RETRIES + 1


def test_name_without_letters_or_digits_matches_no_title() -> None:
    mention = Mention("skill", "++")

    assert resolve_mentions(QUESTION, [mention], NAMES, client=None) == [
        Resolution(mention, None, ())
    ]


def test_catalogue_too_large_for_one_choice_question_fails() -> None:
    requests: list[dict[str, Any]] = []
    names: dict[EntityKind, dict[str, str]] = {
        "role": {},
        "skill": {f"K{index}": f"Skill {index}" for index in range(300)},
    }

    with pytest.raises(ValueError, match="coarse gate"):
        resolve_mentions(QUESTION, [K8S], names, build_stub_client({}, requests))
    assert requests == []


@pytest.mark.parametrize(
    ("probabilities", "entity_id", "candidate_ids"),
    [
        ({"K2": 0.9, "K1": 0.05, NO_MATCH: 0.05}, "K2", ()),
        ({"K2": 0.6, "K1": 0.3, NO_MATCH: 0.1}, None, ("K2", "K1")),
        ({NO_MATCH: 0.95, "K1": 0.05}, None, ()),
        # Equal candidates follow their IDs, so the clarification is stable.
        ({"K2": 0.45, "K1": 0.45, NO_MATCH: 0.1}, None, ("K1", "K2")),
        (
            {"K1": 0.3, "K2": 0.3, "K3": 0.2, "K4": 0.15, NO_MATCH: 0.05},
            None,
            ("K1", "K2", "K3", "K4"),
        ),
    ],
)
def test_code_decides_from_the_probabilities(
    probabilities: dict[str, float], entity_id: str | None, candidate_ids: tuple[str, ...]
) -> None:
    assert decide_resolution(K8S, probabilities) == Resolution(K8S, entity_id, candidate_ids)


@pytest.mark.parametrize("reply", ["Health Data Analyst", "health"])
def test_reply_inside_one_candidate_name_picks_it_without_the_model(reply: str) -> None:
    requests: list[dict[str, Any]] = []

    entity_id = choose_candidate(DATA_ANALYST, CANDIDATES, reply, build_stub_client({}, requests))

    assert entity_id == "R3"
    assert requests == []


@pytest.mark.parametrize(
    "reply", ["yes", "Yes!", "yep", "yes please", "yes, that one", "ok, Python Programming"]
)
def test_yes_picks_the_one_offered_candidate(reply: str) -> None:
    python = Mention("skill", "python")

    assert choose_candidate(python, {"K1": "Python Programming"}, reply, None) == "K1"


@pytest.mark.parametrize("reply", ["ok, but not Python Programming", "please", "that one"])
def test_reply_without_a_plain_yes_does_not_pick_the_candidate(reply: str) -> None:
    python = Mention("skill", "python")

    assert choose_candidate(python, {"K1": "Python Programming"}, reply, None) is None


def test_yes_picks_nothing_when_several_candidates_are_offered() -> None:
    assert choose_candidate(DATA_ANALYST, CANDIDATES, "yes", None) is None


@pytest.mark.parametrize("reply", ["no", "No!", "nope, neither"])
def test_plain_no_rejects_the_candidates(reply: str) -> None:
    assert is_rejection(reply)


@pytest.mark.parametrize(
    "reply", ["the second one", "not sure", "no, the second one", "not that one", ""]
)
def test_reply_with_other_words_rejects_nothing(reply: str) -> None:
    assert not is_rejection(reply)


def test_reply_that_names_a_candidate_to_reject_it_does_not_pick_it() -> None:
    reply = "not FinTech Data Analyst, the other one"

    assert choose_candidate(DATA_ANALYST, CANDIDATES, reply, None) is None


def test_model_picks_the_candidate_that_the_reply_points_to() -> None:
    requests: list[dict[str, Any]] = []
    client = build_stub_client({"reply": {"R3": 0.95, "R2": 0.03, NO_MATCH: 0.02}}, requests)

    assert choose_candidate(DATA_ANALYST, CANDIDATES, "the second one", client) == "R3"
    assert "2. Health Data Analyst" in requests[0]["questions"]["reply"]["instructions"]


@pytest.mark.parametrize("probabilities", [{NO_MATCH: 0.9, "R3": 0.1}, {"R2": 0.5, "R3": 0.5}])
def test_reply_that_the_model_cannot_tie_to_one_candidate_picks_none(
    probabilities: dict[str, float],
) -> None:
    client = build_stub_client({"reply": probabilities}, [])

    assert choose_candidate(DATA_ANALYST, CANDIDATES, "hmm", client) is None


def test_no_key_gives_no_decision_client() -> None:
    settings = Settings(
        neo4j_uri="bolt://unused", neo4j_password=SecretStr("unused"), typesafe_api_key=None
    )

    assert build_decision_client(settings) is None


@pytest.mark.llm
def test_decision_model_maps_a_tool_to_its_skill(api_key: Callable[[str], str]) -> None:
    settings = Settings(
        neo4j_uri="bolt://unused",
        neo4j_password=SecretStr("unused"),
        typesafe_api_key=SecretStr(api_key("TYPESAFE_API_KEY")),
    )
    client = build_decision_client(settings)
    mention = Mention("skill", "Kubernetes")

    assert resolve_mentions("I can run Kubernetes clusters.", [mention], NAMES, client) == [
        Resolution(mention, "K2", ())
    ]
