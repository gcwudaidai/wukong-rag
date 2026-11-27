"""法务合同审查接口。"""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.api.v1.deps import get_current_user
from app.schemas.legal import (
    ContractPatchRequest,
    ContractPatchResponse,
    ExportResponse,
    LegalContract,
    LegalKnowledgeIngestResponse,
)
from app.service import legal_service
from app.service.legal_service import LegalNotFoundError, LegalValidationError

router = APIRouter(prefix="/legal", tags=["法务"])


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


def _bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


@router.get("/contracts", response_model=list[LegalContract], summary="合同列表（最新在前）")
def list_contracts(user: dict = Depends(get_current_user)) -> list[dict]:
    return legal_service.list_contracts()


@router.post("/contracts", response_model=LegalContract, status_code=201, summary="上传 docx 合同并审查")
async def upload_contract(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        return await legal_service.upload_docx(file)
    except LegalValidationError as exc:
        raise _bad_request(exc) from exc


@router.get("/contracts/{contract_id}", response_model=LegalContract, summary="合同详情")
def get_contract(contract_id: str, user: dict = Depends(get_current_user)) -> dict:
    try:
        return legal_service.get_contract(contract_id)
    except LegalNotFoundError as exc:
        raise _not_found(exc) from exc


@router.post(
    "/contracts/{contract_id}/patches",
    response_model=ContractPatchResponse,
    summary="生成并应用修订补丁",
)
def apply_patches(
    contract_id: str,
    payload: ContractPatchRequest | None = None,
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        contract, patches = legal_service.apply_patches(
            contract_id, payload.risk_ids if payload else None
        )
    except LegalNotFoundError as exc:
        raise _not_found(exc) from exc
    except LegalValidationError as exc:
        raise _bad_request(exc) from exc
    return {"contract": contract, "patches": patches}


@router.post(
    "/contracts/{contract_id}/export",
    response_model=ExportResponse,
    summary="生成审查意见 docx",
)
def export_contract(contract_id: str, user: dict = Depends(get_current_user)) -> dict:
    try:
        path, name = legal_service.export_contract(contract_id)
    except LegalNotFoundError as exc:
        raise _not_found(exc) from exc
    return {"download_url": f"/api/legal/contracts/{contract_id}/download", "file_name": name}


@router.get("/contracts/{contract_id}/download", summary="下载审查意见 docx")
def download_contract(contract_id: str, user: dict = Depends(get_current_user)) -> FileResponse:
    try:
        path, name = legal_service.download_path(contract_id)
    except LegalNotFoundError as exc:
        raise _not_found(exc) from exc
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=name,
    )


@router.post(
    "/knowledge/ingest",
    response_model=LegalKnowledgeIngestResponse,
    status_code=201,
    summary="法规文档向量化入库（dept_legal 隔离）",
)
async def ingest_knowledge(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
) -> dict:
    try:
        return await legal_service.ingest_knowledge(file)
    except LegalValidationError as exc:
        raise _bad_request(exc) from exc
    except Exception as exc:  # noqa: BLE001 - 入库链路的第三方错误统一转 500
        raise HTTPException(status_code=500, detail=f"法规入库失败：{exc}") from exc
