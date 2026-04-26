from __future__ import annotations

import os
import shutil
import subprocess
import zipfile
from pathlib import Path

from ..models import ArchiveArtifact, ArchiveResult, Profile


def create_archives(profile: Profile, processed_folders: list[str], dry_run: bool = False) -> ArchiveResult:
    config = profile.archive
    if not config.enabled:
        return ArchiveResult(enabled=False, dry_run=dry_run)

    folders = _folders_to_archive(profile, processed_folders)
    artifacts: list[ArchiveArtifact] = []
    warnings: list[str] = []
    errors: list[str] = []
    rar_executable = _find_rar()

    for folder in folders:
        try:
            preferred = config.format_preference
            use_rar = preferred in {"auto", "rar"} and rar_executable is not None
            if preferred == "rar" and rar_executable is None:
                warnings.append("RAR no esta instalado; se usara ZIP como respaldo.")

            extension = "rar" if use_rar else "zip"
            destination = folder.parent / f"{folder.name}.{extension}"
            if destination.exists() and not config.overwrite:
                warnings.append(f"Se omitio archivado porque ya existe: {destination}")
                continue

            if dry_run:
                artifacts.append(ArchiveArtifact(path=str(destination), size=0))
                continue

            if destination.exists():
                destination.unlink()

            if use_rar and rar_executable:
                _create_rar(rar_executable, folder, destination, config.password)
            else:
                _create_zip(folder, destination)

            artifacts.append(ArchiveArtifact(path=str(destination), size=destination.stat().st_size))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"No se pudo archivar '{folder}': {exc}")

    return ArchiveResult(
        enabled=True,
        dry_run=dry_run,
        artifacts=artifacts,
        warnings=warnings,
        errors=errors,
    )


def _folders_to_archive(profile: Profile, processed_folders: list[str]) -> list[Path]:
    scope = profile.archive.scope
    root = profile.resolved_root()
    if scope == "root":
        return [root]
    if scope == "processed_folders":
        return [Path(folder) for folder in processed_folders] or [root]
    raise ValueError(f"Scope de archivado no soportado: {scope}")


def _find_rar() -> str | None:
    in_path = shutil.which("rar")
    if in_path:
        return in_path

    if os.name != "nt":
        return None

    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WinRAR" / "rar.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "WinRAR" / "rar.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _create_rar(rar_executable: str, folder: Path, destination: Path, password: str) -> None:
    command = [rar_executable, "a", "-r"]
    if password:
        command.extend([f"-p{password}", "-y"])
    command.extend([str(destination), folder.name])
    subprocess.run(command, cwd=str(folder.parent), check=True, capture_output=True, text=True)


def _create_zip(folder: Path, destination: Path) -> None:
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for item in folder.rglob("*"):
            if item.is_file():
                archive.write(item, arcname=str(Path(folder.name) / item.relative_to(folder)))
