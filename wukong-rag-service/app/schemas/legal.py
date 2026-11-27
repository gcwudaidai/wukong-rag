"""法务合同审查相关的请求/响应模型。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    """对外统一使用 camelCase，内部仍可传入 snake_case。"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ContractClause(CamelModel):
    id: str
    title: str
    content: str


class RiskItem(CamelModel):
    id: str
    clause_id: str
    clause_title: str
    level: Literal["high", "medium", "low"]
    title: str
    reason: str
    suggestion: str
    resolved: bool = False


class LegalContract(CamelModel):
    id: str
    title: str
    party_a: str
    party_b: str
    sign_date: str
    clauses: list[ContractClause]
    risks: list[RiskItem]
    file_name: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class ContractPatch(CamelModel):
    risk_id: str
    clause_id: str
    before: str
    after: str
    applied_at: str


class ContractPatchRequest(CamelModel):
    risk_ids: list[str] | None = Field(default=None, description="不传则应用全部未处理风险")


class ContractPatchResponse(CamelModel):
    contract: LegalContract
    patches: list[ContractPatch]


class ExportResponse(CamelModel):
    download_url: str
    file_name: str


class LegalKnowledgeIngestResponse(CamelModel):
    file_name: str
    status: Literal["success", "failed"]
    message: str | None = None
    chunks: int = 0
    doc_id: str | None = None
    knowledge_base_id: str
