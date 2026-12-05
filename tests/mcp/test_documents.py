"""Tests of the document tools and of the upload of their files."""

import datetime
import json

import httpx
import pytest
from asgiref.sync import async_to_sync
from django.core.files.base import ContentFile
from django.test import override_settings
from django.utils import timezone

from base.models import Document
from base.services.documents import attach_upload, documents_of
from glad.asgi import Application
from mcp_server.models import ApiKey, DocumentUpload, McpCallLog
from mcp_server.tests.conftest import ToolFailed, call_tool
from mcp_server.tests.test_http import post, tool_call
from mcp_server.uploads import store_upload
from property.models import Lease
from rental.models import RentalApplication

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"
NEXT_YEAR = datetime.date.today() + datetime.timedelta(days=365)


def _lease() -> Lease:
    return Lease.objects.filter(status=Lease.Status.ACTIVE)[0]


def _prepare(key, **arguments) -> tuple[dict, str]:
    result = call_tool(key, "prepare_document_upload", **arguments)
    return result, result["upload_url"].rsplit("/", 1)[1]


def upload(url_path: str, content: bytes | None, name: str = "certificate.pdf"):
    """POST *content* as the multipart field file to a fresh application."""

    async def run():
        app = Application()
        transport = httpx.ASGITransport(app=app, client=("203.0.113.7", 1234))
        files = None if content is None else {"file": (name, content)}
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            return await client.post(url_path, files=files)

    return async_to_sync(run)()


@pytest.mark.django_db
def test_prepare_document_upload_returns_a_single_use_url(write_key):
    lease = _lease()
    result, token = _prepare(
        write_key,
        target="lease",
        target_id=lease.pk,
        kind="insurance",
        title="Home insurance",
        valid_until=NEXT_YEAR.isoformat(),
    )
    assert result["target"] == {"type": "lease", "id": lease.pk, "label": str(lease)}
    assert result["upload_url"].endswith(f"/mcp/upload/{token}")
    assert f"file=@<path of the file>' {result['upload_url']}" in result["command"]
    upload_row = DocumentUpload.objects.get()
    assert upload_row.target == lease
    assert upload_row.kind == Document.Kind.INSURANCE
    assert upload_row.valid_until == NEXT_YEAR
    assert token not in upload_row.token_hash


@pytest.mark.django_db
@override_settings(APP_URL="https://glad.example.com")
def test_prepare_document_upload_uses_the_app_url(write_key):
    result, _token = _prepare(
        write_key, target="lease", target_id=_lease().pk, kind="insurance"
    )
    assert result["upload_url"].startswith("https://glad.example.com/mcp/upload/")


@pytest.mark.django_db
def test_a_diagnostic_of_a_lease_goes_to_its_property(write_key):
    lease = _lease()
    result, _token = _prepare(
        write_key, target="lease", target_id=lease.pk, kind="diagnostic"
    )
    assert result["target"]["type"] == "property"
    assert DocumentUpload.objects.get().target == lease.property


@pytest.mark.django_db
def test_prepare_document_upload_refuses_a_kind_of_another_target(write_key):
    application = RentalApplication.objects.first()
    if application is None:
        pytest.skip("No rental application in the fixtures.")
    with pytest.raises(ToolFailed, match="application takes the kinds"):
        _prepare(
            write_key, target="application", target_id=application.pk, kind="lease"
        )


@pytest.mark.django_db
def test_prepare_document_upload_expires_the_old_uploads(write_key):
    lease = _lease()
    _prepare(write_key, target="lease", target_id=lease.pk, kind="insurance")
    DocumentUpload.objects.update(expires_at=timezone.now())
    _prepare(write_key, target="lease", target_id=lease.pk, kind="insurance")
    assert DocumentUpload.objects.count() == 1


@pytest.mark.django_db
def test_upload_stores_the_document_once(write_key):
    lease = _lease()
    _result, token = _prepare(
        write_key,
        target="lease",
        target_id=lease.pk,
        kind="insurance",
        valid_until=NEXT_YEAR.isoformat(),
    )
    response = upload(f"/mcp/upload/{token}", PDF)
    assert response.status_code == 201, response.text
    body = response.json()
    document = Document.objects.get(pk=body["id"])
    assert document.content_object == lease
    assert document.kind == Document.Kind.INSURANCE
    assert document.valid_until == NEXT_YEAR
    assert document.title == "certificate"
    assert document.uploaded_by == write_key.user
    assert DocumentUpload.objects.get().document == document
    log = McpCallLog.objects.get(tool="upload_document")
    assert log.success and log.is_write
    assert log.arguments["file_name"] == "certificate.pdf"
    # The token works once.
    assert upload(f"/mcp/upload/{token}", PDF).status_code == 404

    lease_result = call_tool(write_key, "get_lease", lease_id=lease.pk)
    assert [d["id"] for d in lease_result["documents"]] == [document.pk]
    insurance = next(c for c in lease_result["checklist"] if c["key"] == "insurance")
    assert insurance["status"] == "ok"


@pytest.mark.django_db
def test_upload_refuses_an_invalid_file_and_keeps_the_token(write_key):
    _result, token = _prepare(
        write_key, target="lease", target_id=_lease().pk, kind="insurance"
    )
    response = upload(f"/mcp/upload/{token}", b"not a pdf")
    assert response.status_code == 400
    assert "PDF" in response.json()["error"]
    assert not McpCallLog.objects.get(tool="upload_document").success
    # The upload can be retried with the right file.
    assert upload(f"/mcp/upload/{token}", PDF).status_code == 201


@pytest.mark.django_db
def test_upload_needs_the_file_field(write_key):
    _result, token = _prepare(
        write_key, target="lease", target_id=_lease().pk, kind="insurance"
    )
    assert upload(f"/mcp/upload/{token}", None).status_code == 400


@pytest.mark.django_db
@override_settings(DOCUMENT_MAX_SIZE=10)
def test_upload_refuses_a_file_too_large(write_key):
    _result, token = _prepare(
        write_key, target="lease", target_id=_lease().pk, kind="insurance"
    )
    assert upload(f"/mcp/upload/{token}", PDF).status_code == 413


@pytest.mark.django_db
def test_upload_with_an_unknown_token():
    assert upload("/mcp/upload/unknown", PDF).status_code == 404


@pytest.mark.django_db
def test_upload_checks_the_token_before_the_body(write_key):
    """A body is not read for a token that cannot be used."""
    _result, token = _prepare(
        write_key, target="lease", target_id=_lease().pk, kind="insurance"
    )
    DocumentUpload.objects.update(
        expires_at=timezone.now() - datetime.timedelta(seconds=1)
    )
    assert upload(f"/mcp/upload/{token}", b"not even multipart").status_code == 410


def test_upload_needs_the_content_length():
    async def run():
        app = Application()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:

            async def body():
                yield PDF

            return await client.post("/mcp/upload/token", content=body())

    assert async_to_sync(run)().status_code == 411


@pytest.mark.django_db
def test_upload_after_the_expiry(write_key):
    _result, token = _prepare(
        write_key, target="lease", target_id=_lease().pk, kind="insurance"
    )
    DocumentUpload.objects.update(
        expires_at=timezone.now() - datetime.timedelta(seconds=1)
    )
    assert store_upload(token, "a.pdf", PDF).status == 410


@pytest.mark.django_db
@pytest.mark.parametrize(
    "change", [{"is_active": False}, {"can_write": False}], ids=["disabled", "read"]
)
def test_upload_with_a_key_that_can_no_longer_write(write_key, change):
    _result, token = _prepare(
        write_key, target="lease", target_id=_lease().pk, kind="insurance"
    )
    ApiKey.objects.filter(pk=write_key.pk).update(**change)
    assert store_upload(token, "a.pdf", PDF).status == 403
    assert not Document.objects.exists()


@pytest.mark.django_db
def test_upload_of_a_deleted_target(write_key):
    lease = _lease()
    _result, token = _prepare(
        write_key, target="property", target_id=lease.property.pk, kind="statement"
    )
    DocumentUpload.objects.update(object_id=0)
    assert store_upload(token, "a.pdf", PDF).status == 404


def _document(lease, **kwargs) -> Document:
    return attach_upload(
        lease, ContentFile(PDF, name="old.pdf"), kind=Document.Kind.INSURANCE, **kwargs
    )


@pytest.mark.django_db
def test_list_update_and_delete_documents(write_key):
    lease = _lease()
    document = _document(lease, valid_until=datetime.date(2020, 1, 1))
    listed = call_tool(write_key, "list_documents", target="lease", target_id=lease.pk)
    assert listed[0]["id"] == document.pk
    assert listed[0]["expired"] is True

    updated = call_tool(
        write_key,
        "update_document",
        document_id=document.pk,
        title="Insurance 2027",
        valid_until="",
    )
    assert updated["title"] == "Insurance 2027"
    assert updated["valid_until"] is None
    assert updated["kind"] == "insurance"

    described = call_tool(write_key, "delete_document", document_id=document.pk)
    assert described["deleted"] is False
    assert documents_of(lease).exists()
    call_tool(write_key, "delete_document", document_id=document.pk, confirm=True)
    assert not documents_of(lease).exists()


@pytest.mark.django_db
def test_document_tools_leave_the_other_documents_alone(write_key, user):
    document = attach_upload(user, ContentFile(PDF, name="a.pdf"))
    with pytest.raises(ToolFailed, match="not one of a lease"):
        call_tool(write_key, "delete_document", document_id=document.pk, confirm=True)


@pytest.mark.django_db
@override_settings(APP_URL="")
def test_prepare_then_upload_over_http(user):
    """The URL follows the host the client used, without APP_URL."""
    _key, raw = ApiKey.create(user, "Agent", can_write=True)
    lease = _lease()
    (called,) = post(
        [
            tool_call(
                "prepare_document_upload",
                {"target": "lease", "target_id": lease.pk, "kind": "insurance"},
            )
        ],
        raw,
    )
    result = json.loads(called.json()["result"]["content"][0]["text"])
    assert result["upload_url"].startswith("http://testserver/mcp/upload/")
    path = result["upload_url"].removeprefix("http://testserver")
    assert upload(path, PDF).status_code == 201
    assert documents_of(lease).get().kind == Document.Kind.INSURANCE
