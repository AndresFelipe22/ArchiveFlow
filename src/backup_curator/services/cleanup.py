from __future__ import annotations

import os
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from ..models import CleanupResult, FileRecord, MONTH_NAMES_ES, Profile


def execute_cleanup(profile: Profile, dry_run: bool = False, reference_date: date | None = None) -> CleanupResult:
    root = profile.resolved_root()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"La ruta configurada no existe o no es carpeta: {root}")

    month_number = profile.month_selection.resolve(reference=reference_date)
    if profile.mode == "curate_monthly":
        return _execute_curate_monthly(profile, root, dry_run=dry_run, month_number=month_number)
    if profile.mode == "delete_month_from_subfolders":
        if month_number is None:
            raise ValueError("El modo delete_month_from_subfolders requiere un mes especifico.")
        return _execute_delete_month_from_subfolders(profile, root, dry_run=dry_run, month_number=month_number)
    raise ValueError(f"Modo no soportado: {profile.mode}")


def _scan_by_pattern(root: Path, patterns: list[str], recursive: bool) -> dict[str, list[Path]]:
    results: dict[str, list[Path]] = {}
    for pattern in patterns:
        finder = root.rglob if recursive else root.glob
        results[pattern] = sorted(path for path in finder(pattern) if path.is_file())
    return results


def _file_date(path: Path) -> date:
    return datetime.fromtimestamp(path.stat().st_mtime).date()


def _group_by_month(files: list[Path]) -> dict[tuple[int, int], list[tuple[Path, date]]]:
    grouped: dict[tuple[int, int], list[tuple[Path, date]]] = defaultdict(list)
    for file_path in files:
        file_day = _file_date(file_path)
        grouped[(file_day.year, file_day.month)].append((file_path, file_day))
    return grouped


def _choose_keepers(file_date_list: list[tuple[Path, date]], keep_per_month: int) -> set[Path]:
    if not file_date_list:
        return set()

    sorted_items = sorted(file_date_list, key=lambda item: item[1])
    if len(sorted_items) <= keep_per_month:
        return {path for path, _ in sorted_items}

    files = [path for path, _ in sorted_items]
    dates = [day for _, day in sorted_items]
    first = files[0]
    last = files[-1]

    min_day = min(item.day for item in dates)
    max_day = max(item.day for item in dates)
    mid_target = (min_day + max_day) / 2.0

    middle_candidates = sorted(
        sorted_items,
        key=lambda item: (abs(item[1].day - mid_target), item[1]),
    )

    keepers = [first]
    for candidate, _ in middle_candidates:
        if candidate not in keepers and len(keepers) < max(keep_per_month - 1, 1):
            keepers.append(candidate)
    if last not in keepers:
        keepers.append(last)
    return set(keepers[:keep_per_month])


def _month_name(month_number: int | None) -> str | None:
    if month_number is None:
        return None
    return MONTH_NAMES_ES[month_number - 1]


def _find_month_folders(root: Path, month_number: int | None) -> list[Path]:
    month_name = _month_name(month_number)
    if not month_name:
        return []
    return sorted(
        folder
        for folder in root.rglob("*")
        if folder.is_dir() and folder.name.lower() == month_name.lower()
    )


def _is_under(path: Path, directory: Path) -> bool:
    try:
        return path.resolve().is_relative_to(directory.resolve())
    except AttributeError:
        path_str = str(path.resolve())
        dir_str = str(directory.resolve())
        return os.path.commonpath([path_str, dir_str]) == dir_str


def _plan_curate_folder(folder: Path, profile: Profile) -> tuple[list[Path], list[Path], list[Path]]:
    files_by_pattern = _scan_by_pattern(folder, profile.patterns, profile.recursive)
    protected_dirs: list[Path] = []
    to_keep: set[Path] = set()

    if not profile.recursive:
        for _, files in files_by_pattern.items():
            if len(files) <= profile.keep_per_month:
                to_keep.update(files)
                continue

            for monthly_files in _group_by_month(files).values():
                to_keep.update(_choose_keepers(monthly_files, profile.keep_per_month))

        all_files = {file_path for files in files_by_pattern.values() for file_path in files}
        to_delete = sorted(all_files - to_keep)
        return to_delete, sorted(to_keep), protected_dirs

    all_files = [file_path for files in files_by_pattern.values() for file_path in files]
    for _, files in files_by_pattern.items():
        per_dir: dict[Path, list[tuple[Path, date]]] = defaultdict(list)
        for file_path in files:
            per_dir[file_path.parent].append((file_path, _file_date(file_path)))

        for directory, items in per_dir.items():
            files_list = [item[0] for item in items]
            directory_str = str(directory)
            subtree_files = [path for path in files if os.path.commonpath([str(path), directory_str]) == directory_str]
            if len(subtree_files) <= profile.keep_per_month:
                to_keep.update(subtree_files)
                protected_dirs.append(directory)
                continue

            keep_dir: set[Path] = set()
            for monthly_files in _group_by_month(files_list).values():
                keep_dir.update(_choose_keepers(monthly_files, profile.keep_per_month))

            if len(keep_dir) < profile.keep_per_month:
                keep_dir.update(
                    _choose_keepers([(item, _file_date(item)) for item in files_list], profile.keep_per_month)
                )

            to_keep.update(keep_dir)

    all_files_set = set(all_files)
    to_delete = sorted(all_files_set - to_keep)
    return to_delete, sorted(to_keep), sorted(set(protected_dirs))


def _delete_files(paths: list[Path]) -> tuple[list[Path], list[str]]:
    deleted: list[Path] = []
    errors: list[str] = []
    for path in paths:
        try:
            path.unlink()
            deleted.append(path)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"No se pudo eliminar {path}: {exc}")
    return deleted, errors


def _execute_curate_monthly(profile: Profile, root: Path, dry_run: bool, month_number: int | None) -> CleanupResult:
    processed_folders = _find_month_folders(root, month_number) if profile.match_month_folders else [root]
    if profile.match_month_folders and not processed_folders:
        return CleanupResult(
            mode=profile.mode,
            root_path=str(root),
            dry_run=dry_run,
            month_number=month_number,
            warnings=[f"No se encontraron carpetas del mes '{_month_name(month_number)}' bajo {root}."],
        )

    deleted_records: list[FileRecord] = []
    kept_records: list[FileRecord] = []
    protected_dirs: list[str] = []
    errors: list[str] = []

    for folder in processed_folders:
        planned_delete, planned_keep, protected = _plan_curate_folder(folder, profile)
        protected_dirs.extend(str(item) for item in protected)
        planned_delete_records = {path.resolve(): FileRecord.from_path(path) for path in planned_delete}

        if not dry_run:
            deleted_paths, delete_errors = _delete_files(planned_delete)
            errors.extend(delete_errors)
            deleted_records.extend(planned_delete_records[path.resolve()] for path in deleted_paths)
        else:
            deleted_records.extend(planned_delete_records.values())
        for path in planned_keep:
            if path.exists():
                kept_records.append(FileRecord.from_path(path))

    return CleanupResult(
        mode=profile.mode,
        root_path=str(root),
        dry_run=dry_run,
        month_number=month_number,
        processed_folders=[str(folder) for folder in processed_folders],
        protected_dirs=sorted(set(protected_dirs)),
        deleted_files=deleted_records,
        kept_files=kept_records,
        errors=errors,
    )


def _execute_delete_month_from_subfolders(
    profile: Profile,
    root: Path,
    dry_run: bool,
    month_number: int,
) -> CleanupResult:
    folders = [path for path in (root.rglob("*") if profile.recursive else root.iterdir()) if path.is_dir()]
    deleted_records: list[FileRecord] = []
    kept_records: list[FileRecord] = []
    errors: list[str] = []
    processed_folders: list[str] = []

    for folder in sorted(folders):
        folder_files: list[Path] = []
        for pattern in profile.patterns or ["*.sql.gz"]:
            folder_files.extend(path for path in folder.glob(pattern) if path.is_file())
        folder_files = sorted(set(folder_files))
        if not folder_files:
            continue

        processed_folders.append(str(folder))
        planned_delete = [path for path in folder_files if _file_date(path).month == month_number]
        kept_paths = [path for path in folder_files if path not in planned_delete]
        planned_delete_records = {path.resolve(): FileRecord.from_path(path) for path in planned_delete}

        if dry_run:
            deleted_records.extend(planned_delete_records.values())
        else:
            deleted_paths, delete_errors = _delete_files(planned_delete)
            deleted_records.extend(planned_delete_records[path.resolve()] for path in deleted_paths)
            errors.extend(delete_errors)

        for path in kept_paths:
            if path.exists():
                kept_records.append(FileRecord.from_path(path))

    return CleanupResult(
        mode=profile.mode,
        root_path=str(root),
        dry_run=dry_run,
        month_number=month_number,
        processed_folders=processed_folders,
        deleted_files=deleted_records,
        kept_files=kept_records,
        errors=errors,
    )
