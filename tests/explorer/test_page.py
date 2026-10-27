import json
import re
from importlib.resources import files

from skillgraph.explorer.page import render_explorer_page

EXPLORER_INPUT: dict[str, object] = {
    "nodes": [{"kind": "Skill", "id": "K1", "name": "Data </script> Analytics", "properties": {}}],
    "relationships": [],
    "insights": {},
    "paths": [],
    "start_index": None,
}


def test_page_holds_the_explorer_input() -> None:
    page = render_explorer_page(EXPLORER_INPUT)

    [explorer_json] = re.findall(r"const data = (.*);\n", page)
    assert json.loads(explorer_json) == EXPLORER_INPUT


def test_name_cannot_end_the_script_early() -> None:
    page = render_explorer_page(EXPLORER_INPUT)

    template = files("skillgraph.explorer").joinpath("page.html").read_text(encoding="utf-8")
    assert page.count("</script>") == template.count("</script>")
