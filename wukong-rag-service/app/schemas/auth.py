"""认证相关的请求与响应模型。"""

import re

from pydantic import BaseModel, Field, field_validator

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,20}$")


class RegisterRequest(BaseModel):
    """注册请求：用户名 + 密码（display_name / department_id 为可选扩展字段）。"""

    username: str = Field(..., description="用户名：3-20 位字母、数字或下划线")
    password: str = Field(..., description="密码：6-32 位")
    display_name: str | None = Field(default=None, max_length=20, description="显示名，默认同用户名")
    department_id: str | None = Field(default=None, description="部门 ID，可选")

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        value = value.strip()
        if not _USERNAME_RE.fullmatch(value):
            raise ValueError("用户名需为 3-20 位字母、数字或下划线")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not 6 <= len(value) <= 32:
            raise ValueError("密码长度需为 6-32 位")
        return value


class LoginRequest(BaseModel):
    """登录请求：用户名 + 密码。"""

    username: str = Field(..., min_length=1, max_length=50, description="用户名")
    password: str = Field(..., min_length=1, max_length=128, description="密码")

    @field_validator("username")
    @classmethod
    def strip_username(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("用户名不能为空")
        return value


class UserOut(BaseModel):
    """返回给前端的用户信息（字段名与前端约定一致，使用 camelCase）。"""

    id: str
    username: str
    displayName: str
    role: str
    departmentId: str | None = None
    departmentName: str | None = None
    roles: list[str] = Field(default_factory=list)
    clearance: str | None = None
    clearanceName: str | None = None


class RefreshRequest(BaseModel):
    """刷新令牌请求。"""

    refresh_token: str = Field(..., min_length=1, max_length=512, description="登录时返回的刷新令牌")


class TokenResponse(BaseModel):
    """注册 / 登录 / 刷新成功后的响应。"""

    token: str
    token_type: str = "bearer"
    refresh_token: str
    expires_in: int = Field(..., description="访问令牌有效秒数")
    refresh_expires_in: int = Field(..., description="刷新令牌有效秒数")
    user: UserOut
