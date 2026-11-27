"""文件上传、知识库与切片相关的请求/响应模型。"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class FileUploadResult(BaseModel):
    """单个文件的处理结果。"""

    file_name: str
    status: Literal["success", "failed"]
    message: str | None = None
    chunks: int = Field(default=0, ge=0)
    doc_id: str | None = None


class BatchUploadResponse(BaseModel):
    """一次批量上传的汇总结果。"""

    total: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    results: list[FileUploadResult]


class KnowledgeBaseCreate(BaseModel):
    """新建知识库请求。"""

    name: str = Field(..., min_length=1, max_length=50, description="知识库名称")
    description: str = Field(default="", max_length=200, description="用途说明")
    department_id: str = Field(default="dept_wukong", min_length=1, description="所属部门 ID")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("知识库名称不能为空")
        return value

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        return value.strip()


class KnowledgeBaseUpdate(BaseModel):
    """修改知识库请求；未提供的字段保持不变。"""

    name: str | None = Field(default=None, min_length=1, max_length=50, description="知识库名称")
    description: str | None = Field(default=None, max_length=200, description="用途说明")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("知识库名称不能为空")
        return value

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def validate_payload(self) -> "KnowledgeBaseUpdate":
        if self.name is None and self.description is None:
            raise ValueError("至少提供一个要修改的字段")
        return self


class KnowledgeBaseDTO(BaseModel):
    """知识库返回结构。"""

    id: str
    name: str
    description: str = ""
    department_id: str | None = None
    doc_count: int = Field(default=0, ge=0)
    size: int = Field(default=0, ge=0, description="知识库内文档总字节数")
    created_at: str
    updated_at: str


class FileMetaDTO(BaseModel):
    """文档元信息，字段与前端 FileMeta 对齐。"""

    id: str
    folderId: str
    name: str
    ext: str
    size: int = Field(ge=0)
    chunks: int = Field(ge=0)
    updatedAt: str
    folderName: str
    status: Literal["success", "processing", "failed"] = "success"
    uploadedAt: str
    pages: int = Field(default=1, ge=1)
    tokens: int = Field(default=0, ge=0)
    hash: str = ""


class ChunkItemDTO(BaseModel):
    """切片条目，字段与前端 ChunkItem 对齐。"""

    index: int = Field(ge=1)
    title: str | None = None
    content: str
    tokens: int = Field(default=0, ge=0)
    page: int = Field(default=1, ge=1)


class ChunkPageDTO(BaseModel):
    """切片分页结果。"""

    total: int = Field(ge=0)
    page: int = Field(ge=1)
    pageSize: int = Field(ge=1)
    items: list[ChunkItemDTO]


class FileContentDTO(BaseModel):
    """文档原文预览。"""

    type: Literal["markdown", "text", "unsupported"]
    content: str
    truncated: bool = False


class FileDeleteRequest(BaseModel):
    """批量删除文档请求。"""

    ids: list[str] = Field(..., min_length=1)


class FileMoveRequest(BaseModel):
    """移动文档到另一个知识库。"""

    folder_id: str = Field(..., min_length=1, description="目标知识库 ID")
