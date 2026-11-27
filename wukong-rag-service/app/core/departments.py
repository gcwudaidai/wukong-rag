"""部门定义：注册时根据 department_id 解析部门名称。

当前部门数量少且相对固定，先用常量映射；后续如果改成后台维护，
只需要替换 resolve_department_name 的实现，认证接口无需改动。
"""

DEPARTMENT_NAMES: dict[str, str] = {
    "dept_wukong": "悟空 RAG 工作台",
    "dept_cs": "客户成功部",
    "dept_legal": "法务部",
    "dept_ops": "运维部",
}


def resolve_department_name(department_id: str | None) -> str | None:
    """把部门 ID 转成展示名称；未知或未传部门时返回 None。"""
    if not department_id:
        return None
    return DEPARTMENT_NAMES.get(department_id.strip())
