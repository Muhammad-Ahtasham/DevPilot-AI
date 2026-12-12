"""Run the API with a fake GitHub, a scripted model and a throwaway repository.

Lets you try the whole dashboard without a GitHub token or Ollama:

    cd backend && uv run python ../scripts/demo.py

Then connect "octo/demo". Model output is canned; everything else (MCP, git, checks,
approvals, database) is real. Nothing leaves your machine.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "tests"))

import uvicorn  # noqa: E402
from fake_github import FakeGitHub, serve  # noqa: E402
from harness import make_settings  # noqa: E402
from sample_repo import make_remote  # noqa: E402
from scripted_model import ScriptedModel  # noqa: E402

from devpilot.main import create_app  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        tmp = Path(directory)
        remote = make_remote(tmp)
        with serve(FakeGitHub()) as url:
            settings = make_settings(tmp, url, remote)
            app = create_app(settings, ScriptedModel())
            print("Demo API on http://127.0.0.1:8000 (connect 'octo/demo')")
            uvicorn.run(app, host="127.0.0.1", port=8000, log_config=None)


if __name__ == "__main__":
    main()
