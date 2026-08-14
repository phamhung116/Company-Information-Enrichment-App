import uuid
from typing import Annotated

from fastapi import APIRouter, File, Response, UploadFile, status

from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.errors import AppProblem, documented_errors
from app.imports.schemas import ImportConfirmRequest, ImportPreviewResponse
from app.imports.service import (
    cancel_import,
    confirm_import,
    create_preview,
    get_import_report,
)
from app.infrastructure.settings import get_settings

router = APIRouter(prefix="/imports", tags=["Imports"])


async def _read_bounded(upload: UploadFile) -> bytes:
    limit = get_settings().csv_max_bytes
    content = await upload.read(limit + 1)
    if len(content) > limit:
        raise AppProblem(
            400,
            "CSV_TOO_LARGE",
            "File CSV không hợp lệ",
            "File CSV vượt quá giới hạn dung lượng cho phép.",
        )
    return content


@router.post(
    "/preview",
    response_model=ImportPreviewResponse,
    status_code=status.HTTP_201_CREATED,
    responses=documented_errors(400, 401, 422, 500, 503),
)
async def preview_csv(
    current_user: CurrentUser,
    session: DatabaseSession,
    file: Annotated[UploadFile, File()],
) -> ImportPreviewResponse:
    content = await _read_bounded(file)
    import_record = await create_preview(
        session,
        content=content,
        filename=file.filename or "upload.csv",
        user_id=current_user.id,
    )
    await session.commit()
    return await get_import_report(session, import_record.id)


@router.get(
    "/{import_id}",
    response_model=ImportPreviewResponse,
    responses=documented_errors(401, 404, 422, 500, 503),
)
async def import_report(
    import_id: uuid.UUID, current_user: CurrentUser, session: DatabaseSession
) -> ImportPreviewResponse:
    return await get_import_report(session, import_id)


@router.post(
    "/{import_id}/confirm",
    response_model=ImportPreviewResponse,
    responses=documented_errors(401, 404, 409, 422, 500, 503),
)
async def confirm_csv(
    import_id: uuid.UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
    payload: ImportConfirmRequest,
) -> ImportPreviewResponse:
    await confirm_import(
        session,
        import_id,
        selected_row_numbers=payload.selected_row_numbers,
    )
    await session.commit()
    return await get_import_report(session, import_id)


@router.post(
    "/{import_id}/cancel",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=documented_errors(401, 404, 409, 422, 500, 503),
)
async def cancel_csv(
    import_id: uuid.UUID, current_user: CurrentUser, session: DatabaseSession
) -> Response:
    await cancel_import(session, import_id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
