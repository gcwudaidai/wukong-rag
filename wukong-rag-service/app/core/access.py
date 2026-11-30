"""认证、入库和检索共用的身份、角色与密级辅助函数。

用户身份以 MongoDB 当前记录为权威；JWT 只证明登录身份并携带 ACL 版本。
这些函数统一规范化数据记录，确保 SQL 与 Milvus 的 ACL 过滤使用相同规则。
"""

from __future__ import annotations

from typing import Any, Iterable

CLEARANCE_LEVELS: tuple[str, ...] = (
    "public",
    "internal",
    "confidential",
    "regulation",
)
_CLEARANCE_RANK = {level: rank for rank, level in enumerate(CLEARANCE_LEVELS)}

ROLE_LABELS: dict[str, str] = {
    "admin": "管理员",
    "legal": "法务",
    "hr": "人事",
    "user": "普通用户",
}
CLEARANCE_LABELS: dict[str, str] = {
    "public": "公开",
    "internal": "内部",
    "confidential": "机密",
    "regulation": "法规",
}
CLEARANCE_DESCRIPTIONS: dict[str, str] = {
    "public": "公开文档",
    "internal": "内部文档（默认）",
    "confidential": "部门级",
    "regulation": "公司核心级",
}

def role_label(roles: Iterable[str] | None) -> str:
    """根据角色 ID 生成中文显示名（角色 ID 仍是权限判断依据）。"""
    selected = set(roles or [])
    labels = [label for role, label in ROLE_LABELS.items() if role in selected]
    return "、".join(labels) if labels else ROLE_LABELS["user"]


def clearance_label(value: Any) -> str:
    """根据密级 ID 生成中文显示名。"""
    level = normalize_security_level(value, default="")
    return CLEARANCE_LABELS.get(level, level or CLEARANCE_LABELS["internal"])


def clearance_description(value: Any) -> str:
    """管理员下拉框和文档中使用的中文密级含义与范围。"""
    level = normalize_security_level(value, default="")
    return CLEARANCE_DESCRIPTIONS.get(
        level, CLEARANCE_DESCRIPTIONS["internal"]
    )


def access_meta() -> dict[str, list[dict[str, str]]]:
    """管理员用户编辑器的下拉选项。"""
    return {
        "roles": [
            {"id": role, "name": label} for role, label in ROLE_LABELS.items()
        ],
        "clearances": [
            {
                "id": level,
                "name": CLEARANCE_LABELS[level],
                "description": CLEARANCE_DESCRIPTIONS[level],
            }
            for level in CLEARANCE_LEVELS
        ],
    }


_ROLE_ALIASES = {
    "admin": "admin",
    "administrator": "admin",
    "管理员": "admin",
    "user": "user",
    "普通用户": "user",
    "employee": "user",
    "legal": "legal",
    "法务": "legal",
    "法务部": "legal",
    "hr": "hr",
    "人事": "hr",
    "人事部": "hr",
}

_LEGAL_KEYWORDS = (
    "法规", "条例", "法律", "合规", "监管", "司法解释", "法条", "行政许可",
    "regulation", "compliance",
)
_CONFIDENTIAL_KEYWORDS = (
    "合同", "协议", "简历", "薪酬", "工资", "财务", "报价", "客户", "个人信息",
    "身份证", "保密", "内部", "contract", "resume", "salary", "confidential",
)


def normalize_security_level(value: Any, default: str = "public") -> str:
    """返回有效的文件密级；非法/缺失按当前策略回落 public。

    文件仍受部门边界约束：public 只代表同部门内不再按密级拦截，
    不代表跨部门可见。
    """
    level = str(value or "").strip().lower()
    return level if level in _CLEARANCE_RANK else default


def is_valid_clearance(value: Any) -> bool:
    """判断用户密级是否为四个合法 ID 之一。"""
    return str(value or "").strip().lower() in _CLEARANCE_RANK


def normalize_user_clearance(value: Any) -> str:
    """规范化用户密级；非法或缺失时回落到最低权限 public。

    用户密级的 public 表示“用户可见范围最小”；文件密级的 public
    表示“文件在部门内不按密级拦截”，两者语义方向相反。
    """
    level = str(value or "").strip().lower()
    return level if level in _CLEARANCE_RANK else "public"


def clearance_rank(value: Any) -> int:
    """返回密级等级序号；未知或为空时只能看公开数据。"""
    level = str(value or "").strip().lower()
    return _CLEARANCE_RANK.get(level, 0)


def allowed_clearances(value: Any) -> list[str]:
    """返回用户可读的密级列表：截至其密级的全部层级。"""
    rank = clearance_rank(value)
    return list(CLEARANCE_LEVELS[: rank + 1])


def normalize_roles(
    value: Any,
    *,
    role: Any = None,
    department_id: Any = None,
) -> list[str]:
    """规范化角色列表或字符串，补充部门默认角色并去重。"""
    raw: list[Any] = []
    if isinstance(value, (list, tuple, set)):
        raw.extend(value)
    elif value:
        raw.extend(str(value).replace("|", ",").split(","))

    if role:
        raw.append(role)
    if str(department_id or "").strip() == "dept_legal":
        raw.append("legal")

    result: list[str] = []
    for item in raw:
        text = str(item or "").strip().lower()
        canonical = _ROLE_ALIASES.get(text)
        if canonical and canonical not in result:
            result.append(canonical)
    if not result:
        result.append("user")
    return result


def normalize_clearance(
    value: Any,
    *,
    roles: Iterable[str] | None = None,
    role: Any = None,
) -> str:
    """用户密级兼容入口：非法或缺失统一回落到 public。

    ``roles/role`` 仅为兼容旧调用签名保留，不再用于推导或提升密级。
    """
    return normalize_user_clearance(value)


def validate_claims(claims: dict[str, Any]) -> bool:
    """校验携带新格式 claims 的 token 字段类型。

    旧 token 可能缺少 roles/clearance/dept_id，会在查询 Mongo 用户后再
    转换并校验；一旦字段存在但类型错误，始终拒绝。
    """
    if "roles" in claims:
        roles = claims["roles"]
        if not isinstance(roles, list) or not all(isinstance(item, str) for item in roles):
            return False
    if "clearance" in claims and not isinstance(claims["clearance"], str):
        return False
    if "dept_id" in claims and claims["dept_id"] is not None:
        if not isinstance(claims["dept_id"], str):
            return False
    if "ver" in claims:
        version = claims["ver"]
        if isinstance(version, bool) or not isinstance(version, int) or version < 0:
            return False
    if "typ" in claims and not isinstance(claims["typ"], str):
        return False
    return True


def derive_identity(user: dict[str, Any], claims: dict[str, Any] | None = None) -> tuple[list[str], str, str | None]:
    """以 MongoDB 用户记录为权威，返回 (roles, clearance, department_id)。

    ``claims`` 仅为兼容旧调用签名保留：权限可能已被管理员修改，
    token 中的 roles/clearance 不能继续作为业务授权依据。
    """
    del claims
    roles = normalize_roles(
        user.get("roles"),
        role=user.get("role"),
        department_id=user.get("department_id"),
    )
    clearance = normalize_user_clearance(user.get("clearance"))
    department_id = user.get("department_id")
    department_id = str(department_id).strip() if department_id else None
    return roles, clearance, department_id


def classify_security_level(
    ext: str,
    file_name: str,
    department_id: str | None = None,
) -> str:
    """按文件类型、文件名和部门为上传文件分类密级。

    该逻辑刻意保持服务端确定性：浏览器无法通过额外表单字段
    把文件标成更低密级。
    """
    extension = str(ext or "").lower().lstrip(".")
    name = str(file_name or "").lower()
    department = str(department_id or "").strip()

    if "public" in name or "公开" in name:
        return "public"
    if any(keyword in name for keyword in _LEGAL_KEYWORDS):
        return "regulation"
    if extension in {"xlsx", "xls"}:
        return "confidential"
    if any(keyword in name for keyword in _CONFIDENTIAL_KEYWORDS):
        return "confidential"
    if department == "dept_legal" and extension in {"pdf", "docx"}:
        return "confidential"
    return "internal"


def acl_roles_for_level(security_level: str) -> list[str]:
    """历史兼容字段。

    文档可见性现在只由部门边界和用户密级决定。``acl_roles`` 仍保留在
    元数据中供旧辅助函数读取，但它本身不再授予或拒绝访问。
    """
    return ["all"]


SUPER_ADMIN_DEPARTMENT_ID = "dept_wukong"


def is_super_admin(
    *,
    roles: Iterable[str] | None,
    department_id: str | None,
) -> bool:
    """只有主部门的管理员可以跨部门。

    这是临时规则：``dept_wukong`` 的管理员可以查看和管理所有部门，
    其他部门的管理员只能留在本部门。
    """
    role_set = {str(item) for item in (roles or [])}
    return (
        "admin" in role_set
        and str(department_id or "").strip() == SUPER_ADMIN_DEPARTMENT_ID
    )


def can_access_knowledge_base(
    record: dict[str, Any],
    *,
    roles: Iterable[str] | None,
    department_id: str | None,
) -> bool:
    """知识库按部门隔离；文档才携带更细粒度的 ACL。"""
    if is_super_admin(roles=roles, department_id=department_id):
        return True
    record_dept = str(record.get("department_id") or "").strip()
    return not record_dept or str(department_id or "").strip() == record_dept


def can_access_record(
    record: dict[str, Any],
    *,
    roles: Iterable[str] | None,
    clearance: str | None,
    department_id: str | None,
) -> bool:
    """根据当前身份检查单条文档/知识库记录。

    文件可见性刻意保持简单、可预测：
    * 超级管理员（``dept_wukong`` 的 admin）可以读取所有部门；
    * 其他所有用户（包括其他部门管理员）必须与文档部门一致；
    * 用户密级不得低于文档密级。

    角色不是额外的文档门槛。角色控制管理能力（例如 ``/admin/*``），
    并只为新建用户的密级提供默认值。
    """
    if is_super_admin(roles=roles, department_id=department_id):
        return True
    record_dept = str(record.get("department_id") or "").strip()
    if record_dept and str(department_id or "").strip() not in {"", record_dept}:
        return False
    level = normalize_security_level(record.get("security_level"))
    return clearance_rank(clearance) >= clearance_rank(level)


def build_permissions(
    *,
    department_id: str,
    knowledge_base_id: str | None,
    security_level: str,
    source: str = "document_upload",
) -> dict[str, Any]:
    """构建同时存入 PG 和 Milvus 的标准权限对象。"""
    level = normalize_security_level(security_level)
    roles = acl_roles_for_level(level)
    department = str(department_id or "").strip()
    return {
        "visibility": "public" if level == "public" else "department",
        "department_id": department,
        "allowed_departments": [department] if department else [],
        "knowledge_base_id": knowledge_base_id,
        "security_level": level,
        "acl_roles": roles,
        "source": source,
    }
