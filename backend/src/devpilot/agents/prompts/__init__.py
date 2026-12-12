"""Prompt templates, kept as text files apart from the workflow logic."""

from functools import lru_cache
from importlib import resources


@lru_cache
def load(name: str) -> str:
    return resources.files(__name__).joinpath(f"{name}.md").read_text("utf-8")
