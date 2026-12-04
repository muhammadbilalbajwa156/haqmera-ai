"""Export worker data and purge per-user metadata and private objects."""

import asyncio
from collections.abc import Iterator
from hashlib import sha256
from tempfile import TemporaryFile
from zipfile import ZipFile

from fastapi import Request
from fastapi.responses import StreamingResponse

from haqmera.api.phase3_common import diary_store
from haqmera.api.routes import Caller, services
from haqmera.assistant.account import DELETE_CONFIRMATION, ProtectedDemoAccount, delete_account
from haqmera.assistant.preferences import get_preferences
from haqmera.assistant.store import record_activity
from haqmera.complaints.service import ComplaintService
from haqmera.contracts.service import ContractService
from haqmera.core.localization import Locale
from haqmera.evidence.vault import EXTENSIONS
from haqmera.legal.registry import load_registry
from haqmera.reports.csv import report_format
from haqmera.runtime.errors import InvalidRequest, NotFound, RuntimeFailure, Unavailable
from haqmera.schemas.assistant import AccountDeletionResult, AccountExport
from haqmera.schemas.diary import ReportMeta
from haqmera.schemas.rights import Complaint, Contract
from haqmera.storage.collections import PHASE45_COLLECTIONS
from haqmera.storage.objects import user_prefix
from haqmera.storage.rights_store import build_rights_store, evidence_from_record


async def export_metadata(request: Request, principal: Caller, *, include_object_paths: bool = False) -> AccountExport:
    store = diary_store(request)
    uid = principal.user_id
    export = AccountExport(user_id=uid, data=await store.repo.export_user(uid))
    try:
        await record_activity(store.repo, uid, "data_exported")
    except NotFound:
        # A completed deletion can still be inspected by an authenticated local client.
        pass
    for collection in (*PHASE45_COLLECTIONS, "evidence"):
        export.data[collection] = [row for row in export.data[collection] if row.get("user_id") == uid]
    for row in export.data["reports"]:
        row["format"] = report_format(row["storage_path"])
    rights = build_rights_store(store.repo)
    for row in export.data["evidence"]:
        if "kind" not in row:
            if not include_object_paths:
                row.pop("storage_path", None)
            continue
        legacy = await rights.get_evidence_item(uid, row["evidence_id"])
        if legacy is not None:
            for field in ("case_ids", "extraction_ids"):
                if values := getattr(legacy, field):
                    row[field] = values
    if not include_object_paths:
        _remove_pdf_paths(export)
    return export


def _remove_pdf_paths(export: AccountExport) -> None:
    for collection in ("contracts", "complaints"):
        for row in export.data[collection]:
            for version in row["versions"]:
                version.pop("pdf_path", None)


async def export_archive(request: Request, principal: Caller) -> StreamingResponse:
    svc = services(request)
    uid = principal.user_id
    archive_file = TemporaryFile()
    try:
        async with svc.object_lock(uid):
            export = await export_metadata(request, principal, include_object_paths=True)
            rights = build_rights_store(svc.repo)
            evidence_prefix = user_prefix("evidence", uid)
            reports_prefix = user_prefix("reports", uid)
            deleted_evidence_paths: set[str] = set()
            with ZipFile(archive_file, "w") as archive:

                async def write(member: str, path: str, allowed_prefix: str, *, digest: str | None = None) -> None:
                    if not path.startswith(allowed_prefix):
                        raise Unavailable()
                    data = await svc.objects.get(path)
                    if data is None or (digest is not None and sha256(data).hexdigest() != digest):
                        raise Unavailable()
                    archive.writestr(member, data)

                for row in export.data["evidence"]:
                    item = evidence_from_record(
                        {k: v for k, v in row.items() if "kind" not in row or k not in {"case_ids", "extraction_ids"}}
                    )
                    if item.status == "deleted":
                        deleted_evidence_paths.add(item.storage_path)
                        row.pop("storage_path", None)
                        continue
                    extension = EXTENSIONS.get(item.content_type)
                    if item.user_id != uid or extension is None:
                        raise Unavailable()
                    await write(
                        f"evidence/{item.evidence_id}.{extension}",
                        item.storage_path,
                        evidence_prefix,
                    )
                    if "kind" not in row:
                        row.pop("storage_path", None)
                for row in export.data["reports"]:
                    report = ReportMeta.model_validate({key: value for key, value in row.items() if key != "format"})
                    if report.user_id != uid:
                        raise Unavailable()
                    extension = report_format(report.storage_path)
                    await write(
                        f"reports/{report.report_id}.{extension}",
                        report.storage_path,
                        reports_prefix,
                        digest=report.sha256,
                    )
                for collection, model, id_field, renderer in (
                    ("contracts", Contract, "contract_id", ContractService(rights, svc.objects)),
                    ("complaints", Complaint, "complaint_id", ComplaintService(rights, svc.objects, load_registry())),
                ):
                    for row in export.data[collection]:
                        item = model.model_validate(row)
                        if item.user_id != uid:
                            raise Unavailable()
                        for version in item.versions:
                            identifier = getattr(item, id_field)
                            member = f"{collection}/{identifier}-v{version.version}.pdf"
                            path = version.pdf_path
                            vault_copy = (
                                collection == "contracts" and path is not None and path.startswith(evidence_prefix)
                            )
                            if path is None or (vault_copy and path in deleted_evidence_paths):
                                archive.writestr(member, await renderer.render_pdf(uid, identifier, version.version))
                            else:
                                await write(member, path, evidence_prefix if vault_copy else reports_prefix)
                _remove_pdf_paths(export)
                archive.writestr("account.json", export.model_dump_json())
        size = archive_file.tell()
        archive_file.seek(0)
    except BaseException:
        archive_file.close()
        raise

    def read_archive() -> Iterator[bytes]:
        with archive_file:
            while chunk := archive_file.read(64 * 1024):
                yield chunk

    return StreamingResponse(
        read_archive(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="haqmera-account.zip"', "Content-Length": str(size)},
    )


async def purge_account(request: Request, principal: Caller, confirmation: str) -> AccountDeletionResult:
    svc = services(request)
    if principal.user_id in svc.settings.protected_demo_uids:
        locale = Locale()
        try:
            async with asyncio.timeout(0.25):
                prefs = await get_preferences(svc.repo, principal.user_id)
                locale = Locale(prefs.language, prefs.script)
        except (RuntimeFailure, TimeoutError):
            pass
        raise ProtectedDemoAccount(locale)
    if confirmation != DELETE_CONFIRMATION:
        raise InvalidRequest()
    store = diary_store(request)
    async with svc.object_lock(principal.user_id):
        firebase = svc.firebase if svc.settings.auth_mode == "firebase" else None
        return await delete_account(store.repo, svc.objects, principal, confirmation, firebase)
