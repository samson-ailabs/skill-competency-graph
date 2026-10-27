"""Renders the explorer page: the whole graph and the learners' paths."""

import json
from importlib.resources import files
from string import Template


def render_explorer_page(explorer_input: object) -> str:
    """Returns the HTML page that draws the explorer input, a JSON-ready object."""
    explorer_json = json.dumps(explorer_input, ensure_ascii=False)
    page = files("skillgraph.explorer").joinpath("page.html").read_text(encoding="utf-8")

    # A name that holds "</" would end the script element early. The template is a
    # string.Template, so a literal "$" in page.html must be written "$$".
    return Template(page).substitute(data=explorer_json.replace("</", "<\\/"))
