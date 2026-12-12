"""Structured outputs the model must produce."""

from typing import Literal

from pydantic import BaseModel, Field


class Plan(BaseModel):
    summary: str
    steps: list[str] = Field(max_length=15)
    files: list[str] = []
    risks: list[str] = []


class Replacement(BaseModel):
    search: str = Field(min_length=1)
    replace: str


class FileEdit(BaseModel):
    path: str
    action: Literal["create", "update", "delete"]
    content: str | None = None
    replacements: list[Replacement] = []


class ChangeSet(BaseModel):
    summary: str
    commit_message: str = Field(min_length=3, max_length=200)
    edits: list[FileEdit] = Field(min_length=1, max_length=20)


class Finding(BaseModel):
    title: str
    severity: Literal["critical", "high", "medium", "low"]
    confidence: float = Field(ge=0, le=1)
    category: str = "quality"
    file_path: str
    evidence: str
    explanation: str
    suggested_fix: str = ""


class FindingList(BaseModel):
    findings: list[Finding] = Field(max_length=25)


class IssueAnalysis(BaseModel):
    summary: str
    problem: str
    affected_modules: list[str] = []
    relevant_files: list[str] = []
    root_cause_hypotheses: list[str] = []
    suggested_fix: str
    complexity: Literal["low", "medium", "high"]
    risks: list[str] = []
    suggested_tests: list[str] = []


class ReviewReport(BaseModel):
    summary: str
    findings: list[Finding] = Field(default=[], max_length=25)
    verdict: Literal["comment", "approve", "request_changes"] = "comment"


class PullRequestDraft(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    summary: str
    motivation: str = ""
    changes: list[str] = []
    tests: str = ""
    risks: str = ""


class IssueDraft(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str
