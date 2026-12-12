# Image that runs a repository's tests. It has no network at run time, so add the
# target project's dependencies here if its tests need them.
FROM python:3.12-slim
RUN pip install --no-cache-dir pytest pytest-asyncio ruff mypy
WORKDIR /work
