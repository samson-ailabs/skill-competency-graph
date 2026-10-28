"""The command line: load and audit the data, run queries, answer questions, show the explorer."""

import json
import logging
import os
import tempfile
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from functools import partial
from http.server import HTTPServer
from pathlib import Path
from typing import Annotated, Any, NamedTuple, NoReturn, cast
from uuid import uuid4

import typer
from langchain_core.language_models import BaseChatModel
from langgraph.graph.state import CompiledStateGraph
from neo4j import Driver
from neo4j.exceptions import AuthError, ServiceUnavailable
from pydantic_core import to_jsonable_python
from rich.console import Console

from skillgraph.audit import build_audit_report, render_report
from skillgraph.config import Settings
from skillgraph.database.connection import connect
from skillgraph.database.fetch import (
    fetch_catalogue_names,
    fetch_entity_names,
    fetch_graph_elements,
)
from skillgraph.database.ingest import fetch_counts, write_graph
from skillgraph.domain import Economy, EntityKind, LearnerProfile
from skillgraph.explorer.chat import Chat
from skillgraph.explorer.insights import build_insights
from skillgraph.explorer.page import render_explorer_page
from skillgraph.explorer.path import PathView, build_path_view
from skillgraph.explorer.server import build_server
from skillgraph.llm import build_chat_model
from skillgraph.queries.reports import PathReport
from skillgraph.questions.answer import (
    Answer,
    phrase_answer,
    phrase_clarification,
    phrase_refusal,
)
from skillgraph.questions.facts import (
    build_facts,
    build_terminal_markup,
    get_names,
    render_markdown_bold,
)
from skillgraph.questions.flow import ask_question, build_flow, get_question_with_replies
from skillgraph.questions.request import (
    Clarification,
    GapAnalysisRequest,
    LearningPathRequest,
    Refusal,
    Report,
    Request,
    TransferabilityRequest,
    run_request,
)
from skillgraph.questions.resolve import (
    build_decision_client,
    find_containing_ids,
    find_exact_ids,
)
from skillgraph.sources.skillsfuture_json import build_graph, build_learner_profiles, load_file
from skillgraph.tuning import CHAT_MODEL

app = typer.Typer(help=__doc__, no_args_is_help=True, add_completion=False)

_DATASET_PATH = Path("data/skillsfuture_dataset.json")

_STDERR_CONSOLE = Console(stderr=True)

_DatasetArgument = Annotated[
    Path, typer.Argument(exists=True, dir_okay=False, help="The SkillsFuture JSON file.")
]
_JsonOption = Annotated[bool, typer.Option("--json", help="Print JSON instead of text.")]
_RoleOption = Annotated[str | None, typer.Option(help="The target role, by ID or name.")]
_SkillOption = Annotated[
    list[str] | None, typer.Option("--skill", help="A skill the learner has; repeat for more.")
]
_CurrentRoleOption = Annotated[
    str | None,
    typer.Option(help="The learner's current role; the learner has every skill that it requires."),
]
_ProfileOption = Annotated[
    str | None, typer.Option(help="A learner profile of the dataset, such as LP-01.")
]
_DatasetOption = Annotated[
    Path | None,
    typer.Option(
        exists=True,
        dir_okay=False,
        help=f"The file that holds the profiles, for --profile.  [default: {_DATASET_PATH}]",
    ),
]
_ExploreDatasetOption = Annotated[
    Path | None,
    typer.Option(
        "--dataset",
        exists=True,
        dir_okay=False,
        help=f"The file that holds the sample profiles of the learner menu.  "
        f"[default: {_DATASET_PATH}]",
    ),
]


class _LearnerOptions(NamedTuple):
    role: str | None
    skills: list[str]
    current_role: str | None
    profile: str | None
    dataset: Path | None


class _Learner(NamedTuple):
    skill_ids: tuple[str, ...]
    current_role_id: str | None
    role_id: str


class _LearnerPath(NamedTuple):
    label: str
    view: PathView


@app.callback()
def configure(
    *,
    verbose: Annotated[
        bool, typer.Option("--verbose", help="Show warnings, such as a failed model call.")
    ] = False,
) -> None:
    """Set how much the commands log."""
    logging.getLogger("skillgraph").setLevel(logging.WARNING if verbose else logging.ERROR)


@app.command()
def ingest(dataset: _DatasetArgument = _DATASET_PATH, *, as_json: _JsonOption = False) -> None:
    """Write the dataset into Neo4j, replacing what is there, and print the counts."""
    graph = build_graph(load_file(dataset))

    with _open_database() as driver:
        write_graph(driver, graph)
        counts = dict(sorted(fetch_counts(driver).items()))

    if as_json:
        _print_json(counts)
        return

    typer.echo("\n".join(f"- {name}: {count}" for name, count in counts.items()))


@app.command()
def audit(dataset: _DatasetArgument = _DATASET_PATH, *, as_json: _JsonOption = False) -> None:
    """Print the data quality findings of the dataset."""
    report = build_audit_report(build_graph(load_file(dataset)))

    if as_json:
        _print_json(report)
        return

    typer.echo(render_report(report))


@app.command()
def path(  # noqa: PLR0913 -- each parameter is one command-line option
    role: _RoleOption = None,
    skills: _SkillOption = None,
    current_role: _CurrentRoleOption = None,
    profile: _ProfileOption = None,
    dataset: _DatasetOption = None,
    *,
    as_json: _JsonOption = False,
) -> None:
    """Print the learning path to a role, in order, with a course plan."""
    options = _LearnerOptions(role, skills or [], current_role, profile, dataset)
    reports = _run_learner_query(LearningPathRequest, options)
    _print_reports(reports, as_json=as_json)


@app.command()
def gaps(  # noqa: PLR0913 -- each parameter is one command-line option
    role: _RoleOption = None,
    skills: _SkillOption = None,
    current_role: _CurrentRoleOption = None,
    profile: _ProfileOption = None,
    dataset: _DatasetOption = None,
    *,
    as_json: _JsonOption = False,
) -> None:
    """Print the skill gaps for a role, the most important first, with courses for each."""
    options = _LearnerOptions(role, skills or [], current_role, profile, dataset)
    reports = _run_learner_query(GapAnalysisRequest, options)
    _print_reports(reports, as_json=as_json)


@app.command()
def explore(  # noqa: PLR0913 -- each parameter is one command-line option
    role: _RoleOption = None,
    skills: _SkillOption = None,
    current_role: _CurrentRoleOption = None,
    profile: _ProfileOption = None,
    dataset: _ExploreDatasetOption = None,
    *,
    output: Annotated[
        Path | None,
        typer.Option(
            dir_okay=False, help="The page to write.  [default: a new file in the temp folder]"
        ),
    ] = None,
    open_page: Annotated[
        bool, typer.Option("--open/--no-open", help="Open the page in the browser.")
    ] = True,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Print the page data as JSON instead of writing the page."),
    ] = False,
) -> None:
    """Write a page to explore the graph and learners' paths, and open it in the browser."""
    options = _LearnerOptions(role, skills or [], current_role, profile, dataset)
    with _open_database() as driver:
        explorer_input = _build_explorer_input(driver, options)

    if as_json:
        _print_json(explorer_input)
        return

    page = render_explorer_page(_to_plain(explorer_input))
    if output is None:
        output = _create_page_file()

    try:
        output.write_text(page, encoding="utf-8")
    except OSError as error:
        _fail(f"cannot write {output} ({error})")

    typer.echo(f"Wrote {output}")
    if open_page:
        typer.launch(output.resolve().as_uri())


@app.command()
def serve(
    port: Annotated[int, typer.Option(min=0, max=65535, help="The port on localhost.")] = 8000,
    *,
    open_page: Annotated[
        bool, typer.Option("--open/--no-open", help="Open the page in the browser.")
    ] = True,
) -> None:
    """Serve the explorer page on localhost, with a chat that answers questions in plain English."""
    settings = Settings()
    chat_model = _build_chat_model(settings)

    with _open_database(settings) as driver:
        page = _render_served_page(driver)
        chat = _build_chat(driver, settings, chat_model)

        try:
            server = build_server(port, page, chat)
        except OSError as error:
            _fail(f"cannot listen on port {port}, which another program may hold ({error})")

        _run_server(server, open_page=open_page)


@app.command()
def transfer(source: Economy, target: Economy, *, as_json: _JsonOption = False) -> None:
    """Print the skills of one economy that transfer best to another, with evidence."""
    if source == target:
        raise typer.BadParameter("the two economies must differ", param_hint="'TARGET'")

    with _open_database() as driver:
        reports = run_request(driver, TransferabilityRequest(directions=((source, target),)))

    _print_reports(reports, as_json=as_json)


@app.command()
def ask(question: str, *, as_json: _JsonOption = False) -> None:
    """Answer a question in plain English, and ask back when a detail is missing or unclear."""
    settings = Settings()
    chat_model = _build_chat_model(settings)

    with _open_database(settings) as driver:
        names_by_kind = fetch_entity_names(driver)
        flow = build_flow(chat_model, build_decision_client(settings), names_by_kind)
        outcome, question_with_replies = _converse(flow, question, names_by_kind)

        if isinstance(outcome, Refusal):
            _print_refusal(outcome, as_json=as_json)
            return

        render_name = render_markdown_bold if as_json else _render_terminal_bold
        with _STDERR_CONSOLE.status("Finding the answer…"):
            reports = run_request(driver, outcome)
            catalogue_names = fetch_catalogue_names(driver)
            answer = phrase_answer(
                chat_model, question_with_replies, reports, catalogue_names, render_name
            )

    if as_json:
        _print_json(
            {
                "outcome": outcome,
                "answer": answer.text,
                "is_fallback": answer.is_fallback,
                "reports": reports,
            }
        )
        return

    typer.echo(answer.text)


def _build_chat_model(settings: Settings) -> BaseChatModel:
    try:
        return build_chat_model(settings, CHAT_MODEL)
    except ValueError as error:
        _fail(str(error))


def _converse(
    flow: CompiledStateGraph[Any, Any, Any, Any],
    question: str,
    names_by_kind: Mapping[EntityKind, Mapping[str, str]],
) -> tuple[Request | Refusal, str]:
    conversation_id = str(uuid4())
    with _STDERR_CONSOLE.status("Reading the question…"):
        outcome = ask_question(flow, conversation_id, question)

    while isinstance(outcome, Clarification):
        follow_up = phrase_clarification(outcome, names_by_kind)
        # The follow-up goes to stderr, so that stdout holds only the answer.
        reply = typer.prompt(follow_up, prompt_suffix=" ", err=True)
        with _STDERR_CONSOLE.status("Reading the reply…"):
            outcome = ask_question(flow, conversation_id, reply)

    return outcome, get_question_with_replies(flow, conversation_id)


def _run_learner_query(
    request_type: type[LearningPathRequest | GapAnalysisRequest], options: _LearnerOptions
) -> list[Report]:
    with _open_database() as driver:
        learner = _find_learner(driver, options)
        return _run_learner_request(driver, request_type, learner)


def _run_learner_request(
    driver: Driver,
    request_type: type[LearningPathRequest | GapAnalysisRequest],
    learner: _Learner,
) -> list[Report]:
    request = request_type(
        skill_ids=learner.skill_ids,
        current_role_id=learner.current_role_id,
        role_id=learner.role_id,
    )
    return run_request(driver, request)


def _build_explorer_input(driver: Driver, options: _LearnerOptions) -> dict[str, object]:
    nodes, relationships = fetch_graph_elements(driver)
    paths, start_index = _build_learner_paths(driver, options)
    return {
        "nodes": nodes,
        "relationships": relationships,
        "insights": build_insights(nodes, relationships),
        "paths": paths,
        "start_index": start_index,
    }


def _create_page_file() -> Path:
    # The temp folder is shared, so the page takes a new name that no one else can create first.
    descriptor, name = tempfile.mkstemp(prefix="skillgraph-explorer-", suffix=".html")
    os.close(descriptor)
    return Path(name)


def _build_learner_paths(
    driver: Driver, options: _LearnerOptions
) -> tuple[list[_LearnerPath], int | None]:
    _check_one_learner_source(options)
    dataset = options.dataset or _DATASET_PATH
    # Without the default dataset, the page still draws the graph, only with no sample learners.
    profiles = {}
    if dataset.exists() or options.profile is not None:
        profiles = _load_profiles(dataset)

    start_index = 0 if profiles else None
    if options.profile is not None:
        start_profile = _get_profile(profiles, options.profile)
        start_index = list(profiles).index(start_profile.id)

    paths = []
    for profile in profiles.values():
        try:
            report = _fetch_path_report(driver, _to_learner(profile))
        except LookupError as error:
            _fail(f"the database does not hold the data of {dataset}; run `make ingest` ({error})")

        paths.append(_LearnerPath(f"{profile.id} · {profile.name}", build_path_view(report)))

    if _has_learner_details(options):
        learner = _find_learner_from_details(driver, options)
        start_index = len(paths)
        report = _fetch_path_report(driver, learner)
        paths.append(_LearnerPath("Custom learner", build_path_view(report)))

    return paths, start_index


def _check_one_learner_source(options: _LearnerOptions) -> None:
    if options.profile is not None and _has_learner_details(options):
        raise typer.BadParameter("give either a profile or the learner's details, not both")


def _has_learner_details(options: _LearnerOptions) -> bool:
    return options.role is not None or bool(options.skills) or options.current_role is not None


def _fetch_path_report(driver: Driver, learner: _Learner) -> PathReport:
    [report] = _run_learner_request(driver, LearningPathRequest, learner)
    # A learning path request always gives a path report.
    return cast(PathReport, report)


def _find_learner(driver: Driver, options: _LearnerOptions) -> _Learner:
    _check_one_learner_source(options)
    if options.profile is not None:
        profiles = _load_profiles(options.dataset or _DATASET_PATH)
        return _to_learner(_get_profile(profiles, options.profile))

    if options.dataset is not None:
        raise typer.BadParameter("the dataset only serves a profile", param_hint="'--dataset'")

    return _find_learner_from_details(driver, options)


def _find_learner_from_details(driver: Driver, options: _LearnerOptions) -> _Learner:
    if options.role is None:
        raise typer.BadParameter("give the target role, or a profile", param_hint="'--role'")

    names_by_kind = fetch_entity_names(driver)
    skill_ids = {_find_id(skill, "skill", names_by_kind) for skill in options.skills}
    current_role_id = None
    if options.current_role is not None:
        current_role_id = _find_id(options.current_role, "role", names_by_kind)

    role_id = _find_id(options.role, "role", names_by_kind)
    return _Learner(tuple(sorted(skill_ids)), current_role_id, role_id)


def _load_profiles(dataset: Path) -> dict[str, LearnerProfile]:
    file = load_file(dataset)
    return {profile.id: profile for profile in build_learner_profiles(file, build_graph(file))}


def _get_profile(profiles: Mapping[str, LearnerProfile], profile_id: str) -> LearnerProfile:
    if profile_id not in profiles:
        profile_ids = ", ".join(sorted(profiles))
        raise typer.BadParameter(f"no profile {profile_id}; the dataset has {profile_ids}")

    return profiles[profile_id]


def _to_learner(profile: LearnerProfile) -> _Learner:
    return _Learner(tuple(sorted(profile.skill_ids)), None, profile.target_role_id)


def _find_id(
    text: str, kind: EntityKind, names_by_kind: Mapping[EntityKind, Mapping[str, str]]
) -> str:
    # Code matches the names without the decision model, so that the same options give the
    # same result.
    names = names_by_kind[kind]
    if text in names:
        return text

    exact_ids = find_exact_ids(text, names)
    if len(exact_ids) == 1:
        return exact_ids[0]

    candidate_ids = exact_ids or find_containing_ids(text, names)
    message = f'no {kind} is called "{text}"'
    if candidate_ids:
        candidates = "; ".join(names[candidate_id] for candidate_id in candidate_ids)
        message = f"{message}; did you mean: {candidates}?"

    raise typer.BadParameter(message)


def _render_served_page(driver: Driver) -> str:
    options = _LearnerOptions(role=None, skills=[], current_role=None, profile=None, dataset=None)
    explorer_input = _build_explorer_input(driver, options) | {"can_ask": True}
    return render_explorer_page(_to_plain(explorer_input))


def _build_chat(driver: Driver, settings: Settings, chat_model: BaseChatModel) -> Chat:
    names_by_kind = fetch_entity_names(driver)
    catalogue_names = fetch_catalogue_names(driver)

    def phrase(question: str, reports: Sequence[Report]) -> Answer:
        return phrase_answer(chat_model, question, reports, catalogue_names)

    return Chat(
        flow=build_flow(chat_model, build_decision_client(settings), names_by_kind),
        names_by_kind=names_by_kind,
        run_request=partial(run_request, driver),
        phrase_answer=phrase,
    )


def _run_server(server: HTTPServer, *, open_page: bool) -> None:
    url = f"http://localhost:{server.server_port}/"
    typer.echo(f"Serving the explorer at {url}; press Ctrl+C to stop.")
    if open_page:
        typer.launch(url)

    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            typer.echo("Stopped.")


@contextmanager
def _open_database(settings: Settings | None = None) -> Generator[Driver]:
    settings = settings or Settings()
    try:
        driver = connect(settings)
    except (ServiceUnavailable, AuthError) as error:
        _fail(f"cannot reach Neo4j at {settings.neo4j_uri}; run `make up` first ({error})")

    with driver:
        yield driver


def _print_reports(reports: Sequence[Report], *, as_json: bool) -> None:
    if as_json:
        _print_json(reports)
        return

    markup = build_terminal_markup(build_facts(reports), get_names(reports))
    # Rich drops the styles when stdout is not a terminal; soft wrap keeps long lines whole.
    Console(highlight=False, soft_wrap=True).print(markup)


def _print_refusal(refusal: Refusal, *, as_json: bool) -> None:
    text = phrase_refusal(refusal)
    if as_json:
        _print_json({"outcome": refusal, "answer": text})
        return

    typer.echo(text)


def _render_terminal_bold(name: str) -> str:
    # The style shows only on a terminal; output into a pipe or a file keeps plain names.
    return typer.style(name, bold=True)


def _print_json(value: object) -> None:
    typer.echo(json.dumps(_to_plain(value), indent=2, ensure_ascii=False))


def _to_plain(value: object) -> object:
    # pydantic writes a named tuple as a list, which loses the field names.
    if isinstance(value, tuple) and hasattr(value, "_asdict"):
        return {key: _to_plain(item) for key, item in value._asdict().items()}

    if isinstance(value, Mapping):
        return {key: _to_plain(item) for key, item in value.items()}

    if isinstance(value, list | tuple):
        return [_to_plain(item) for item in value]

    return to_jsonable_python(value)


def _fail(message: str) -> NoReturn:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(1)
