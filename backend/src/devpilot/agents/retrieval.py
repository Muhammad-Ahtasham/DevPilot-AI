"""Select the files worth showing the model. Swap in embeddings by implementing Retriever."""

import re
from collections import Counter
from typing import Protocol

from pydantic import BaseModel

from devpilot.core.exceptions import DevPilotError
from devpilot.core.security import redact
from devpilot.services.tool_gateway import ToolGateway

_TEXT = re.compile(
    r"(?i)\.(py|pyi|js|jsx|ts|tsx|go|rs|java|kt|rb|php|cs|c|h|cpp|sql|md|toml|ya?ml|json|ini|cfg"
    r"|sh|html|css)$|(^|/)(Dockerfile|Makefile)$"
)
_NOISE = re.compile(r"(?i)(^|/)(package-lock\.json|uv\.lock|yarn\.lock|poetry\.lock)$|\.min\.")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_STOP = frozenset(
    "the and for this that with from are was how what where why does into find fix add update "
    "explain analyze analyse repository repo code file files please issue bug bugs create "
    "generate write review all any can you our their".split()
)
_SYNONYMS = {
    "authentication": ["auth", "login", "password", "token"],
    "database": ["model", "schema", "session", "query"],
    "api": ["route", "router", "endpoint", "request"],
    "security": ["auth", "password", "secret", "eval", "exec"],
}
_KEY_FILES = re.compile(
    r"(?i)(^|/)(readme\.md|pyproject\.toml|package\.json|main\.py|app\.py|cli\.py|index\.ts)$"
)
MAX_FILE_CHARS = 8000


class Snippet(BaseModel):
    path: str
    content: str
    truncated: bool = False


class Retriever(Protocol):
    async def retrieve(
        self,
        gateway: ToolGateway,
        workspace_id: str,
        query: str,
        *,
        budget: int,
        include: list[str] | None = None,
    ) -> list[Snippet]: ...


def keywords(query: str, limit: int = 8) -> list[str]:
    words = [w.lower() for w in _WORD.findall(query)]
    expanded = [w for word in words for w in [word, *_SYNONYMS.get(word, [])]]
    return list(dict.fromkeys(w for w in expanded if w not in _STOP))[:limit]


class LexicalRetriever:
    """Scores files by path and content matches against the request."""

    async def retrieve(
        self,
        gateway: ToolGateway,
        workspace_id: str,
        query: str,
        *,
        budget: int,
        include: list[str] | None = None,
    ) -> list[Snippet]:
        listed = await gateway.call("list_files", {"workspace_id": workspace_id})
        files = [f for f in listed["files"] if _TEXT.search(f) and not _NOISE.search(f)]
        scores: Counter[str] = Counter()
        lowered_query = query.lower()
        for path in files:
            scores[path] = 2 if _KEY_FILES.search(path) else 1
            if path.lower() in lowered_query or path in (include or []):
                scores[path] += 100
        for word in keywords(query):
            for path in files:
                if word in path.lower():
                    scores[path] += 6
            found = await gateway.call(
                "search_text", {"workspace_id": workspace_id, "query": word, "limit": 100}
            )
            for path, hits in Counter(m["path"] for m in found["matches"]).items():
                if path in scores:
                    scores[path] += min(hits, 5)

        snippets: list[Snippet] = []
        for path, _ in sorted(scores.items(), key=lambda item: (-item[1], item[0])):
            if budget <= 200:
                break
            try:
                data = await gateway.call("read_file", {"workspace_id": workspace_id, "path": path})
            except DevPilotError:
                continue  # binary, oversized or protected
            text = redact(data["content"])
            cut = min(MAX_FILE_CHARS, budget)
            snippets.append(Snippet(path=path, content=text[:cut], truncated=len(text) > cut))
            budget -= min(len(text), cut)
        return snippets
