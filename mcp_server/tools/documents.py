"""Documents of the leases, properties and rental applications.

The file of a new document never goes through the model: it reserves the
document with prepare_document_upload, then the client posts the file to the
returned URL (see ``mcp_server.uploads``).
"""

import datetime
from typing import Literal

import mcp_server.uploads  # noqa: F401  (registers the upload route)
from base.models import Document
from base.services.documents import documents_of
from mcp_server.models import DocumentUpload
from mcp_server.serializers import ref, to_json
from mcp_server.server import (
    UPLOAD_PATH,
    ToolInputError,
    current_key,
    glad_tool,
    public_url,
)
from mcp_server.tools.common import confirm_delete, update_fields
from property.models import Lease, Property
from rental.forms import APPLICATION_DOCUMENT_KINDS, LEASE_DOCUMENT_KINDS
from rental.models import RentalApplication

Target = Literal["lease", "property", "application"]
TARGETS = {"lease": Lease, "property": Property, "application": RentalApplication}
#: Kinds of document each target takes.
KINDS = {
    "lease": [str(kind) for kind in LEASE_DOCUMENT_KINDS],
    "property": [str(kind) for kind in Document.Kind.values],
    "application": [str(kind) for kind in APPLICATION_DOCUMENT_KINDS],
}


def document_json(document: Document) -> dict:
    return {
        "id": document.pk,
        "kind": document.kind,
        "title": document.title,
        "valid_until": to_json(document.valid_until),
        "expired": document.is_expired,
        "file_name": document.original_name,
        "size": document.size,
        "added_on": to_json(document.created_at),
        "notes": document.notes,
    }


def _target(target: Target, target_id: int):
    return TARGETS[target].objects.get(pk=target_id)


@glad_tool()
def list_documents(target: Target, target_id: int) -> list[dict]:
    """Documents attached to a lease, a property (diagnostics…) or a rental
    application, newest first: kind, title, validity end and whether it is
    past."""
    return [document_json(d) for d in documents_of(_target(target, target_id))]


def prepare_document_upload(
    target: Target,
    target_id: int,
    kind: str,
    title: str = "",
    valid_until: datetime.date | None = None,
    notes: str = "",
) -> dict:
    """Reserve a new document (an insurance certificate, a diagnostic, a
    signed lease…) of a lease, a property or a rental application, then send
    its file with the returned curl command (PDF, JPEG, PNG, WebP or HEIC),
    within 15 minutes; the URL works once. *kind* is one of: {kinds}.
    A diagnostic of a lease goes to its property. *valid_until* is the end of
    validity of a certificate or a diagnostic: the lease checklist reads it.
    *title* defaults to the file name."""
    obj = _target(target, target_id)
    if target == "lease" and kind == Document.Kind.DIAGNOSTIC:
        obj, target = obj.property, "property"
    if kind not in KINDS[target]:
        raise ToolInputError(f"A {target} takes the kinds: {', '.join(KINDS[target])}.")
    key = current_key.get()
    assert key is not None  # Checked by glad_tool.
    upload, token = DocumentUpload.reserve(
        key,
        obj,
        kind=kind,
        title=title.strip()[:200],
        valid_until=valid_until,
        notes=notes,
    )
    url = f"{public_url()}{UPLOAD_PATH}{token}"
    return {
        "target": {"type": target, **(ref(obj) or {})},
        "kind": kind,
        "upload_url": url,
        "command": f"curl -sS -F 'file=@<path of the file>' {url}",
        "expires_at": upload.expires_at.isoformat(timespec="seconds"),
    }


def _document(document_id: int) -> Document:
    document = Document.objects.get(pk=document_id)
    if not isinstance(document.content_object, tuple(TARGETS.values())):
        # Receipts, photos of inventories… are managed by the application.
        raise ToolInputError("This document is not one of a lease or a property.")
    return document


@glad_tool(write=True)
def update_document(
    document_id: int,
    kind: str | None = None,
    title: str | None = None,
    valid_until: datetime.date | Literal[""] | None = None,
    notes: str | None = None,
) -> dict:
    """Correct the kind, title, end of validity ("" clears it) or notes of
    a document. The arguments left out keep their value."""
    document = _document(document_id)
    saved = update_fields(
        document,
        {"kind": kind, "title": title, "valid_until": valid_until, "notes": notes},
    )
    return {"target": ref(saved.content_object), **document_json(saved)}


@glad_tool(write=True, destructive=True)
def delete_document(document_id: int, confirm: bool = False) -> dict:
    """Delete a document and its file. Without *confirm*, only describe it:
    show it to the user and call again with confirm=true once they agree."""
    document = _document(document_id)
    described = {"target": ref(document.content_object), **document_json(document)}
    return confirm_delete(document, "document", described, confirm)


prepare_document_upload.__doc__ = (prepare_document_upload.__doc__ or "").replace(
    "{kinds}",
    "; ".join(f"{target}: {', '.join(kinds)}" for target, kinds in KINDS.items()),
)
glad_tool(write=True)(prepare_document_upload)
