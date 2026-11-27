"""管理员用户管理相关的请求/响应模型。"""

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.access import CLEARANCE_LEVELS, ROLE_LABELS, normalize_clearance, normalize_roles


class AdminUserOut(BaseModel):
    id: str
    username: str
    displayName: str
    role: str
    roles: list[str] = Field(default_factory=list)
    departmentId: str | None = None
    departmentName: str | None = None
    clearance: str | None = None
    clearanceName: str | None = None
    createdAt: str | None = None


class AdminUserPage(BaseModel):
    items: list[AdminUserOut]
    total: int


class AdminUserUpdate(BaseModel):
    """只允许管理员改动角色/密级/部门；中文展示字段由服务端派生。"""

    roles: list[str] | None = None
    clearance: str | None = None
    department_id: str | None = None

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        normalized = normalize_roles(value)
        known = set(ROLE_LABELS) | set(ROLE_LABELS.values())
        unknown = [
            item
            for item in value
            if str(item).strip() not in known
            and str(item).strip().lower() not in known
        ]
        if unknown:
            raise ValueError(f"未知角色：{', '.join(unknown)}")
        return normalized

    @field_validator("clearance")
    @classmethod
    def validate_clearance(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_clearance(value)
        if value.strip().lower() not in CLEARANCE_LEVELS:
            raise ValueError("未知密级")
        return normalized

    @field_validator("department_id")
    @classmethod
    def strip_department(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def require_one(self) -> "AdminUserUpdate":
        if self.roles is None and self.clearance is None and self.department_id is None:
            raise ValueError("至少提供一个修改字段")
        return self


class AccessOption(BaseModel):
    id: str
    name: str
    description: str | None = None


class AccessMeta(BaseModel):
    roles: list[AccessOption]
    clearances: list[AccessOption]
    departments: list[AccessOption]
