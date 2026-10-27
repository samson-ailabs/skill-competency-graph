"""Serves the explorer page on localhost and answers the messages that its chat sends."""

from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, NamedTuple, cast

from pydantic import ValidationError
from pydantic_core import to_json

from skillgraph.explorer.chat import Chat, Message
from skillgraph.tuning import MAX_QUESTION_LENGTH

# An escaped character takes at most 12 bytes; the conversation ID and the keys take the rest.
_MAX_BODY_BYTES = 12 * MAX_QUESTION_LENGTH + 256
_MESSAGE_RULE = f"send a conversation ID and a question of 1 to {MAX_QUESTION_LENGTH} characters"


class Response(NamedTuple):
    """An HTTP response of the server."""

    status: HTTPStatus
    content_type: str
    body: bytes


def build_server(port: int, page: str, chat: Chat) -> HTTPServer:
    """Returns a server on localhost that serves the page at / and answers messages at /ask.

    Raises:
        OSError: The port is in use.
    """
    handler = partial(_Handler, page=page.encode(), chat=chat)
    return HTTPServer(("127.0.0.1", port), handler)


def answer_message(chat: Chat, content_type: str | None, body: bytes) -> Response:
    """Returns the chat's reply to the message in the body, or the reason it is not a message."""
    # Only a script of the page itself can send JSON here; a form of another site cannot.
    if content_type is None or content_type.split(";")[0].strip() != "application/json":
        return _build_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "send the message as JSON")

    try:
        message = Message.model_validate_json(body)
    except ValidationError:
        return _build_error(HTTPStatus.BAD_REQUEST, _MESSAGE_RULE)

    return _build_json(HTTPStatus.OK, chat.answer(message))


class _Handler(BaseHTTPRequestHandler):
    def __init__(self, *args: Any, page: bytes, chat: Chat, **kwargs: Any) -> None:
        # The base class handles the request inside __init__, so these come first.
        self.page = page
        self.chat = chat

        super().__init__(*args, **kwargs)

    # The base class calls do_ and the name of the HTTP method, so these names follow it.
    def do_GET(self) -> None:
        self._send(self._respond_to_get() if self._has_local_host() else _FORBIDDEN)

    def do_POST(self) -> None:
        self._send(self._respond_to_post() if self._has_local_host() else _FORBIDDEN)

    def _respond_to_get(self) -> Response:
        if self.path != "/":
            return _build_error(HTTPStatus.NOT_FOUND, "the page is at /")

        return Response(HTTPStatus.OK, "text/html; charset=utf-8", self.page)

    def _respond_to_post(self) -> Response:
        if self.path != "/ask":
            return _build_error(HTTPStatus.NOT_FOUND, "messages go to /ask")

        length = self.headers["Content-Length"]
        if length is None or not length.isdecimal():
            return _build_error(HTTPStatus.LENGTH_REQUIRED, "give the length of the body")

        body_size = int(length)
        if body_size > _MAX_BODY_BYTES:
            return _build_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "the body is too long")

        body = self.rfile.read(body_size)
        return answer_message(self.chat, self.headers["Content-Type"], body)

    # A page of another site that a DNS trick points at this server sends its own host name.
    def _has_local_host(self) -> bool:
        port = cast(HTTPServer, self.server).server_port
        return self.headers["Host"] in {f"localhost:{port}", f"127.0.0.1:{port}"}

    def _send(self, response: Response) -> None:
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(response.body)))
        self.end_headers()
        self.wfile.write(response.body)


def _build_json(status: HTTPStatus, value: object) -> Response:
    return Response(status, "application/json", to_json(value))


def _build_error(status: HTTPStatus, message: str) -> Response:
    return _build_json(status, {"error": message})


_FORBIDDEN = _build_error(HTTPStatus.FORBIDDEN, "use the address that serve printed")
