from __future__ import annotations

from datetime import datetime

from .models import PipelineResult, Profile
from .reporting import apply_reports
from .services.archive import create_archives
from .services.cleanup import execute_cleanup
from .services.upload import upload_remaining


def run_profile(profile: Profile, dry_run: bool = False) -> PipelineResult:
    start = datetime.now()
    cleanup = execute_cleanup(profile, dry_run=dry_run)
    archive = create_archives(profile, cleanup.processed_folders, dry_run=dry_run)
    upload = upload_remaining(profile, cleanup, archive, dry_run=dry_run)
    end = datetime.now()

    warnings = [*cleanup.warnings, *archive.warnings, *upload.warnings]
    errors = [*cleanup.errors, *archive.errors, *upload.errors]
    status = "success"
    if errors:
        status = "error"
    elif warnings:
        status = "warning"

    result = PipelineResult(
        profile_name=profile.name,
        status=status,
        started_at=start.isoformat(timespec="seconds"),
        ended_at=end.isoformat(timespec="seconds"),
        duration_seconds=(end - start).total_seconds(),
        dry_run=dry_run,
        mode=profile.mode,
        month_number=cleanup.month_number,
        source_root=str(profile.resolved_root()),
        cleanup=cleanup,
        archive=archive,
        upload=upload,
        warnings=warnings,
        errors=errors,
    )
    return apply_reports(result, profile.resolved_report_dir())
