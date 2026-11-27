"""评测集 CRUD、题目维护与运行评测接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.v1.deps import get_current_user
from app.schemas.eval import (
    EvalCaseCreate,
    EvalDatasetDTO,
    EvalRunDTO,
    EvalRunPage,
    EvalSetCreate,
    EvalSetUpdate,
)
from app.service import eval_service

router = APIRouter(prefix="/eval", tags=["评测"])


def _raise(exc: Exception) -> None:
    if isinstance(exc, eval_service.EvalNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, eval_service.EvalValidationError):
        detail = str(exc)
        code = (
            status.HTTP_409_CONFLICT
            if "已存在" in detail
            else status.HTTP_422_UNPROCESSABLE_ENTITY
        )
        raise HTTPException(status_code=code, detail=detail)
    raise exc


@router.get("/sets", response_model=list[EvalDatasetDTO], summary="评测集列表")
def list_sets(_user: dict = Depends(get_current_user)) -> list[dict]:
    return eval_service.list_datasets()


@router.post(
    "/sets",
    response_model=EvalDatasetDTO,
    status_code=status.HTTP_201_CREATED,
    summary="创建评测集",
)
def create_set(payload: EvalSetCreate, _user: dict = Depends(get_current_user)) -> dict:
    try:
        return eval_service.create_dataset(payload.name, payload.description)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.get("/sets/{set_id}", response_model=EvalDatasetDTO, summary="评测集详情")
def get_set(set_id: str, _user: dict = Depends(get_current_user)) -> dict:
    try:
        return eval_service._public_dataset(eval_service.get_dataset(set_id))
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.put("/sets/{set_id}", response_model=EvalDatasetDTO, summary="更新评测集")
def update_set(
    set_id: str,
    payload: EvalSetUpdate,
    _user: dict = Depends(get_current_user),
) -> dict:
    try:
        return eval_service.update_dataset(set_id, payload.name, payload.description)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.delete("/sets/{set_id}", summary="删除评测集")
def delete_set(set_id: str, _user: dict = Depends(get_current_user)) -> dict:
    try:
        eval_service.delete_dataset(set_id)
        return {"deleted": True}
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.post(
    "/sets/{set_id}/cases",
    response_model=EvalDatasetDTO,
    status_code=status.HTTP_201_CREATED,
    summary="添加评测题目",
)
def add_case(
    set_id: str,
    payload: EvalCaseCreate,
    _user: dict = Depends(get_current_user),
) -> dict:
    try:
        return eval_service.add_case(set_id, payload.question, payload.expected)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.delete("/sets/{set_id}/cases/{case_id}", response_model=EvalDatasetDTO, summary="删除评测题目")
def remove_case(
    set_id: str,
    case_id: str,
    _user: dict = Depends(get_current_user),
) -> dict:
    try:
        return eval_service.remove_case(set_id, case_id)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.post(
    "/sets/{set_id}/runs",
    response_model=EvalRunDTO,
    status_code=status.HTTP_201_CREATED,
    summary="运行评测",
)
def run_set(
    set_id: str,
    user: dict = Depends(get_current_user),
) -> dict:
    department_id = str(user.get("department_id") or "").strip()
    try:
        return eval_service.start_run(
            set_id,
            department_id,
            roles=list(user.get("roles") or []),
            clearance=str(user.get("clearance") or ""),
        )
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.get("/runs", response_model=EvalRunPage, summary="评测运行历史")
def list_runs(
    dataset_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    _user: dict = Depends(get_current_user),
) -> dict:
    return eval_service.list_runs(
        dataset_id=dataset_id,
        page=page,
        page_size=page_size,
    )


@router.get("/runs/{run_id}", response_model=EvalRunDTO, summary="评测运行详情")
def get_run(run_id: str, _user: dict = Depends(get_current_user)) -> dict:
    try:
        return eval_service.get_run(run_id)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)


@router.post("/runs/{run_id}/stop", response_model=EvalRunDTO, summary="停止评测")
def stop_run(run_id: str, _user: dict = Depends(get_current_user)) -> dict:
    try:
        return eval_service.stop_run(run_id)
    except Exception as exc:  # noqa: BLE001
        _raise(exc)
