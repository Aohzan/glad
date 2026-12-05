"""Upload of the files of the documents reserved through the MCP.

``prepare_document_upload`` reserves a document and returns the URL
``/mcp/upload/<token>``; the client then posts the file there as the
multipart field ``file``. The token is the only credential of the request:
it is used once, expires, and stays tied to the key that reserved it, which
must still be allowed to write.
"""

import logging
from dataclasses import dataclass

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import close_old_connections, transaction
from django.utils import timezone
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from accounts.backends import HouseholdModelBackend
from base.services.documents import attach_upload
from mcp_server.models import DocumentUpload, McpCallLog
from mcp_server.serializers import ref, to_json
from mcp_server.server import UPLOAD_PATH, error_message, mcp

_LOGGER = logging.getLogger(__name__)

#: Room left for the multipart envelope around the file.
_ENVELOPE = 64 * 1024


@dataclass
class Answer:
    status: int
    body: dict


def _error(status: int, message: str) -> Answer:
    return Answer(status, {"error": message})


def usable_upload(token: str) -> DocumentUpload | Answer:
    """The upload reserved with *token*, or why it cannot be used."""
    upload = DocumentUpload.lookup(token)
    if upload is None or upload.used_at is not None:
        return _error(404, "Unknown or already used upload.")
    if upload.is_expired:
        return _error(410, "This upload has expired: prepare a new one.")
    key = upload.api_key
    if not (
        key.is_active
        and key.can_write
        and HouseholdModelBackend().user_can_authenticate(key.user)
    ):
        return _error(403, "The API key of this upload can no longer write.")
    if upload.target is None:
        return _error(404, "The object of this upload no longer exists.")
    return upload


def store_upload(token: str, name: str, content: bytes) -> Answer:
    """Store *content* as the document reserved with *token*."""
    upload = usable_upload(token)
    if isinstance(upload, Answer):
        return upload
    key, target = upload.api_key, upload.target
    assert target is not None  # Checked by usable_upload.
    log = McpCallLog(
        api_key=key,
        tool="upload_document",
        arguments={"upload_id": upload.pk, "file_name": name, "size": len(content)},
        is_write=True,
    )
    try:
        with transaction.atomic():
            # Taken once: a second upload with the same token finds it used.
            if not DocumentUpload.objects.filter(
                pk=upload.pk, used_at__isnull=True
            ).update(used_at=timezone.now()):
                return _error(404, "Unknown or already used upload.")
            document = attach_upload(
                target,
                ContentFile(content, name=name),
                title=upload.title,
                kind=upload.kind,
                valid_until=upload.valid_until,
                notes=upload.notes,
                user=key.user,
            )
            DocumentUpload.objects.filter(pk=upload.pk).update(document=document)
    except ValidationError as exc:
        log.success = False
        log.error = error_message(exc)
        log.save()
        return _error(400, log.error)
    log.save()
    return Answer(
        201,
        {
            "id": document.pk,
            "target": ref(target),
            "kind": document.kind,
            "title": document.title,
            "valid_until": to_json(document.valid_until),
            "size": document.size,
        },
    )


def _in_django(func, *args) -> Answer | DocumentUpload:
    close_old_connections()
    try:
        return func(*args)
    except Exception:
        _LOGGER.exception("MCP upload failed")
        return _error(500, "Internal error, see the logs of the application.")
    finally:
        close_old_connections()


def _too_large(limit: int) -> JSONResponse:
    return JSONResponse(
        {"error": f"The file is too large ({limit // (1024 * 1024)} MB maximum)."},
        status_code=413,
    )


@mcp.custom_route(f"{UPLOAD_PATH}{{token}}", methods=["POST"])
async def upload_document(request: Request) -> JSONResponse:
    """Receive the file of a reserved document: multipart field ``file``."""
    limit = settings.DOCUMENT_MAX_SIZE
    length = request.headers.get("content-length", "")
    if not length.isdigit():
        # Without it, the body would be read whatever its size.
        return JSONResponse({"error": "Content-Length is required."}, status_code=411)
    if int(length) > limit + _ENVELOPE:
        return _too_large(limit)
    token = request.path_params["token"]
    # The token is checked before the body is read and stored.
    checked = await sync_to_async(_in_django, thread_sensitive=True)(
        usable_upload, token
    )
    if isinstance(checked, Answer):
        return JSONResponse(checked.body, status_code=checked.status)
    try:
        async with request.form(max_files=1, max_fields=0) as form:
            file = form.get("file")
            if not isinstance(file, UploadFile):
                return JSONResponse(
                    {"error": "Send the file as the multipart field 'file'."},
                    status_code=400,
                )
            content = await file.read(limit + 1)
            name = file.filename or "file"
    except HTTPException:  # A malformed multipart body.
        return JSONResponse(
            {"error": "Send the file as the multipart field 'file'."}, status_code=400
        )
    if len(content) > limit:
        return _too_large(limit)
    answer = await sync_to_async(_in_django, thread_sensitive=True)(
        store_upload, token, name, content
    )
    assert isinstance(answer, Answer)
    return JSONResponse(answer.body, status_code=answer.status)
