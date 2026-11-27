"""评测集、评测运行与结果模型（字段与前端 eval.ts 对齐）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class EvalCaseDTO(BaseModel):
    id: str
    question: str
    expected: str


class EvalDatasetDTO(BaseModel):
    id: str
    name: str
    description: str = ""
    cases: list[EvalCaseDTO] = Field(default_factory=list)
    updatedAt: str


class EvalSetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    description: str = Field(default="", max_length=200)

    @field_validator("name", "description")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class EvalSetUpdate(EvalSetCreate):
    pass


class EvalCaseCreate(BaseModel):
    question: str = Field(..., min_length=1, max_length=200)
    expected: str = Field(..., min_length=1, max_length=500)

    @field_validator("question", "expected")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class EvalResultDTO(BaseModel):
    id: str
    question: str
    expected: str
    answer: str = ""
    score: float = 0.0
    passed: bool = False
    keywordCoverage: float | None = None
    answerMatch: float | None = None
    textSimilarity: float | None = None
    recall: bool = False
    citationOk: bool = False
    latencyMs: int = 0


class EvalRunDTO(BaseModel):
    id: str
    datasetId: str
    datasetName: str
    status: Literal["running", "stopping", "completed", "stopped", "failed"]
    startedAt: str
    finishedAt: str | None = None
    total: int = 0
    processed: int = 0
    passed: int = 0
    avgScore: float = 0.0
    recallRate: float = 0.0
    citationRate: float = 0.0
    avgLatencyMs: float = 0.0
    results: list[EvalResultDTO] = Field(default_factory=list)
    error: str | None = None


class EvalRunPage(BaseModel):
    total: int
    items: list[EvalRunDTO]
