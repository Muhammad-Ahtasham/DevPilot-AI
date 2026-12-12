from enum import StrEnum


class RiskLevel(StrEnum):
    READ = "read"
    WORKSPACE_WRITE = "workspace_write"
    GIT_WRITE = "git_write"
    GITHUB_WRITE = "github_write"
