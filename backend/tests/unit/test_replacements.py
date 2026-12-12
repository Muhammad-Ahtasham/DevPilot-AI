import pytest

from devpilot.agents.nodes.changes import reindent

SOURCE = "def divide(a, b):\n    return a / b\n"
FIXED = "def divide(a, b):\n    if b == 0:\n        raise ValueError\n    return a / b\n"


@pytest.mark.parametrize(
    "replacement",
    [
        "if b == 0:\n    raise ValueError\nreturn a / b",  # relative to the line
        "if b == 0:\n        raise ValueError\n    return a / b",  # already indented
        "    if b == 0:\n        raise ValueError\n    return a / b",  # whole lines
    ],
)
def test_replacement_follows_the_files_indentation(replacement):
    search = "return a / b"
    assert SOURCE.replace(search, reindent(SOURCE, search, replacement)) == FIXED


def test_block_body_at_the_outer_indent_is_still_relative():
    result = reindent(SOURCE, "return a / b", "if b:\n    return a / b")
    assert result == "if b:\n        return a / b"


@pytest.mark.parametrize("search", ["    return a / b", "def divide", "return a / b\n    "])
def test_other_searches_are_left_alone(search):
    content = SOURCE + "    "
    assert reindent(content, search, "x\ny") == "x\ny"
