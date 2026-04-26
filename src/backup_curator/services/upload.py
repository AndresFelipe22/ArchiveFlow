from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

from ..models import ArchiveResult, CleanupResult, Profile, UploadResult


def upload_remaining(profile: Profile, cleanup: CleanupResult, archive: ArchiveResult, dry_run: bool = False) -> UploadResult:
    config = profile.upload
    if not config.enabled or config.provider == "none":
        return UploadResult(
            enabled=False,
            provider=config.provider,
            dry_run=dry_run,
            destination=config.destination,
        )

    candidates = _collect_candidates(profile, cleanup, archive)
    attempted_count = len(candidates)
    attempted_bytes = sum(path.stat().st_size for path in candidates if path.exists())

    if config.provider == "aws_cli":
        return _upload_with_aws_cli(profile, cleanup, archive, candidates, attempted_count, attempted_bytes, dry_run)
    if config.provider == "fastglacier_cli":
        return _upload_with_fastglacier(profile, cleanup, candidates, attempted_count, attempted_bytes, dry_run)
    raise ValueError(f"Proveedor de subida no soportado: {config.provider}")


def _collect_candidates(profile: Profile, cleanup: CleanupResult, archive: ArchiveResult) -> list[Path]:
    scope = profile.upload.scope
    files: list[Path] = []
    processed_folders = cleanup.processed_folders or ([] if profile.match_month_folders else [str(profile.resolved_root())])

    if scope in {"remaining_files", "remaining_and_archives"}:
        for folder_name in processed_folders:
            folder = Path(folder_name)
            if folder.exists():
                files.extend(path for path in folder.rglob("*") if path.is_file())

    if scope in {"archives", "remaining_and_archives"}:
        files.extend(Path(item.path) for item in archive.artifacts if Path(item.path).exists())

    unique_files = sorted({path.resolve() for path in files if path.exists()})
    return unique_files


def _upload_with_aws_cli(
    profile: Profile,
    cleanup: CleanupResult,
    archive: ArchiveResult,
    candidates: list[Path],
    attempted_count: int,
    attempted_bytes: int,
    dry_run: bool,
) -> UploadResult:
    root = profile.resolved_root()
    destination = profile.upload.destination.rstrip("/")
    command_path = profile.resolved_command_path()

    upload_commands: list[str] = []
    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []
    uploaded_paths: set[Path] = set()
    errors: list[str] = []

    sync_folders = _remaining_folders(profile, cleanup)
    for folder in sync_folders:
        relative = folder.relative_to(root) if folder != root else Path()
        remote = destination if str(relative) == "." else f"{destination}/{relative.as_posix()}"
        command = [command_path, "s3", "sync", str(folder), remote, *profile.upload.extra_args]
        if dry_run:
            command.append("--dryrun")
        upload_commands.append(_display_command(command))

        try:
            completed = subprocess.run(command, check=True, capture_output=True, text=True)
            stdout_chunks.append(completed.stdout)
            stderr_chunks.append(completed.stderr)
            uploaded_paths.update(_parse_aws_sync_output(completed.stdout))
        except subprocess.CalledProcessError as exc:
            stdout_chunks.append(exc.stdout or "")
            stderr_chunks.append(exc.stderr or "")
            errors.append(f"Fallo aws s3 sync sobre {folder}: {exc}")

    archive_files = _archive_files_for_upload(profile, archive)
    for archive_file in archive_files:
        remote = f"{destination}/{archive_file.name}"
        command = [command_path, "s3", "cp", str(archive_file), remote, *profile.upload.extra_args]
        if dry_run:
            command.append("--dryrun")
        upload_commands.append(_display_command(command))

        try:
            completed = subprocess.run(command, check=True, capture_output=True, text=True)
            stdout_chunks.append(completed.stdout)
            stderr_chunks.append(completed.stderr)
            uploaded_paths.update(_parse_aws_cp_output(completed.stdout))
        except subprocess.CalledProcessError as exc:
            stdout_chunks.append(exc.stdout or "")
            stderr_chunks.append(exc.stderr or "")
            errors.append(f"Fallo aws s3 cp sobre {archive_file}: {exc}")

    uploaded_count = 0
    uploaded_bytes = 0
    resolved_candidates = {candidate.resolve(): candidate for candidate in candidates}
    for uploaded_path in uploaded_paths:
        local = resolved_candidates.get(uploaded_path.resolve())
        if local and local.exists():
            uploaded_count += 1
            uploaded_bytes += local.stat().st_size

    return UploadResult(
        enabled=True,
        provider="aws_cli",
        dry_run=dry_run,
        destination=destination,
        attempted_count=attempted_count,
        attempted_bytes=attempted_bytes,
        uploaded_count=uploaded_count,
        uploaded_bytes=uploaded_bytes,
        commands=upload_commands,
        errors=errors,
        stdout="\n".join(chunk for chunk in stdout_chunks if chunk),
        stderr="\n".join(chunk for chunk in stderr_chunks if chunk),
    )


def _parse_aws_sync_output(stdout: str) -> set[Path]:
    matches: set[Path] = set()
    pattern = re.compile(r"(?:dryrun:\s*)?upload:\s+(.+?)\s+to\s+s3://", re.IGNORECASE)
    for line in stdout.splitlines():
        match = pattern.search(line.strip())
        if match:
            matches.add(Path(match.group(1).strip().strip('"')).resolve())
    return matches


def _parse_aws_cp_output(stdout: str) -> set[Path]:
    matches: set[Path] = set()
    pattern = re.compile(r"(?:dryrun:\s*)?upload:\s+(.+?)\s+to\s+s3://", re.IGNORECASE)
    for line in stdout.splitlines():
        match = pattern.search(line.strip())
        if match:
            matches.add(Path(match.group(1).strip().strip('"')).resolve())
    return matches


def _remaining_folders(profile: Profile, cleanup: CleanupResult) -> list[Path]:
    if profile.upload.scope not in {"remaining_files", "remaining_and_archives"}:
        return []
    folder_names = cleanup.processed_folders or ([] if profile.match_month_folders else [str(profile.resolved_root())])
    return [Path(folder) for folder in folder_names if Path(folder).exists()]


def _archive_files_for_upload(profile: Profile, archive: ArchiveResult) -> list[Path]:
    if profile.upload.scope not in {"archives", "remaining_and_archives"}:
        return []
    return [Path(item.path) for item in archive.artifacts if Path(item.path).exists()]


def _upload_with_fastglacier(
    profile: Profile,
    cleanup: CleanupResult,
    candidates: list[Path],
    attempted_count: int,
    attempted_bytes: int,
    dry_run: bool,
) -> UploadResult:
    command_path = profile.resolved_command_path()
    destination = profile.upload.destination.strip("/")
    account = profile.upload.fastglacier_account
    if not account:
        raise ValueError("FastGlacier requiere fastglacier_account configurado.")
    if profile.upload.fastglacier_password:
        account = f"{account}:{profile.upload.fastglacier_password}"

    root = profile.resolved_root()
    commands: list[str] = []
    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []
    errors: list[str] = []

    folders = cleanup.processed_folders or [str(root)]
    for folder_name in folders:
        folder = Path(folder_name)
        relative = folder.relative_to(root) if folder != root else Path()
        remote = destination if str(relative) == "." else f"{destination}/{relative.as_posix()}"
        command = [
            command_path,
            "upload",
            account,
            str(folder),
            profile.upload.region,
            remote,
            *profile.upload.extra_args,
        ]
        commands.append(_display_command(command))
        if dry_run:
            continue

        try:
            completed = subprocess.run(command, check=True, capture_output=True, text=True)
            stdout_chunks.append(completed.stdout)
            stderr_chunks.append(completed.stderr)
        except subprocess.CalledProcessError as exc:
            stdout_chunks.append(exc.stdout or "")
            stderr_chunks.append(exc.stderr or "")
            errors.append(f"Fallo FastGlacier sobre {folder}: {exc}")

    uploaded_count = attempted_count if not errors else 0
    uploaded_bytes = attempted_bytes if not errors else 0
    return UploadResult(
        enabled=True,
        provider="fastglacier_cli",
        dry_run=dry_run,
        destination=destination,
        attempted_count=attempted_count,
        attempted_bytes=attempted_bytes,
        uploaded_count=uploaded_count,
        uploaded_bytes=uploaded_bytes,
        commands=commands,
        errors=errors,
        warnings=["Las metricas de FastGlacier se calculan como intento total cuando el comando termina bien."],
        stdout="\n".join(chunk for chunk in stdout_chunks if chunk),
        stderr="\n".join(chunk for chunk in stderr_chunks if chunk),
    )


def _display_command(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)
