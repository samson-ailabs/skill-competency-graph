"""Renders the Dotprompt files of the natural-language layer."""

from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from typing import Any

from dotpromptz import Dotprompt
from dotpromptz.typing import ParsedPrompt
from handlebarrz import Handlebars

_PROMPTS = files("skillgraph.questions") / "prompts"
_DOTPROMPT = Dotprompt()
# Strict mode fails when a template uses a variable that its schema lacks. The prompts are
# plain text, so nothing is escaped as HTML.
_HANDLEBARS = Handlebars(strict=True, escape_html=False)


def render_prompt(name: str, variables: Mapping[str, str]) -> str:
    """Returns the text of the named prompt, with its input variables filled in.

    Raises:
        ValueError: The variables differ from the input schema of the prompt.
    """
    prompt = _load_prompt(name)

    # The field is named "schema", which shadows a pydantic method, so read it from a dump.
    input_names = set(prompt.input.model_dump()["schema"] or {}) if prompt.input else set()
    if set(variables) != input_names:
        raise ValueError(f"prompt {name} takes {sorted(input_names)}, got {sorted(variables)}")

    text: str = _HANDLEBARS.compile(prompt.template)(dict(variables))
    return text.strip()


@cache
def _load_prompt(name: str) -> ParsedPrompt[Any]:
    prompt: ParsedPrompt[Any] = _DOTPROMPT.parse((_PROMPTS / f"{name}.prompt").read_text())
    return prompt
