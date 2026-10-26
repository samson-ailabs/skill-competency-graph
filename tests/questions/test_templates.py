import pytest

from skillgraph.questions.templates import render_prompt


def test_renders_a_prompt_with_its_variables() -> None:
    assert (
        render_prompt("no_match_option", {"kind": "skill"}) == "No listed skill, or several equally"
    )


@pytest.mark.parametrize("variables", [{}, {"kind": "skill", "mention": "k8s"}])
def test_variables_that_differ_from_the_input_schema_fail(variables: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="no_match_option"):
        render_prompt("no_match_option", variables)
