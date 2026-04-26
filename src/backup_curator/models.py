from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


MONTH_NAMES_ES = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]


def month_label(month_number: int | None) -> str:
    if month_number is None:
        return "todos"
    return MONTH_NAMES_ES[month_number - 1]


@dataclass
class MonthSelection:
    kind: str = "all"
    value: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "MonthSelection":
        payload = data or {}
        return cls(
            kind=payload.get("kind", "all"),
            value=payload.get("value"),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def resolve(self, reference: date | None = None) -> int | None:
        today = reference or date.today()
        if self.kind == "all":
            return None
        if self.kind == "current":
            return today.month
        if self.kind == "previous":
            return (today.replace(day=1) - timedelta(days=1)).month
        if self.kind == "explicit":
            if self.value is None or not 1 <= self.value <= 12:
                raise ValueError("La seleccion explicita de mes requiere un valor entre 1 y 12.")
            return self.value
        raise ValueError(f"Tipo de seleccion de mes no soportado: {self.kind}")


@dataclass
class ArchiveConfig:
    enabled: bool = False
    scope: str = "processed_folders"
    format_preference: str = "auto"
    password: str = ""
    overwrite: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "ArchiveConfig":
        payload = data or {}
        return cls(
            enabled=bool(payload.get("enabled", False)),
            scope=payload.get("scope", "processed_folders"),
            format_preference=payload.get("format_preference", "auto"),
            password=payload.get("password", ""),
            overwrite=bool(payload.get("overwrite", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UploadConfig:
    enabled: bool = False
    provider: str = "none"
    scope: str = "remaining_files"
    command_path: str = ""
    destination: str = ""
    region: str = ""
    fastglacier_account: str = ""
    fastglacier_password: str = ""
    extra_args: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "UploadConfig":
        payload = data or {}
        extra_args = payload.get("extra_args", [])
        if isinstance(extra_args, str):
            extra_args = [part for part in extra_args.split(" ") if part]
        return cls(
            enabled=bool(payload.get("enabled", False)),
            provider=payload.get("provider", "none"),
            scope=payload.get("scope", "remaining_files"),
            command_path=payload.get("command_path", ""),
            destination=payload.get("destination", ""),
            region=payload.get("region", ""),
            fastglacier_account=payload.get("fastglacier_account", ""),
            fastglacier_password=payload.get("fastglacier_password", ""),
            extra_args=list(extra_args),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Profile:
    name: str
    mode: str
    root_path: str
    recursive: bool = False
    patterns: list[str] = field(default_factory=lambda: ["*.nb3", "*.tmp", "*.sql.gz"])
    month_selection: MonthSelection = field(default_factory=MonthSelection)
    match_month_folders: bool = False
    keep_per_month: int = 3
    report_dir: str = "reports"
    archive: ArchiveConfig = field(default_factory=ArchiveConfig)
    upload: UploadConfig = field(default_factory=UploadConfig)
    base_dir: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any], base_dir: str = "") -> "Profile":
        return cls(
            name=data["name"],
            mode=data["mode"],
            root_path=data["root_path"],
            recursive=bool(data.get("recursive", False)),
            patterns=list(data.get("patterns", ["*.nb3", "*.tmp", "*.sql.gz"])),
            month_selection=MonthSelection.from_dict(data.get("month_selection")),
            match_month_folders=bool(data.get("match_month_folders", False)),
            keep_per_month=int(data.get("keep_per_month", 3)),
            report_dir=data.get("report_dir", "reports"),
            archive=ArchiveConfig.from_dict(data.get("archive")),
            upload=UploadConfig.from_dict(data.get("upload")),
            base_dir=base_dir,
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload.pop("base_dir", None)
        payload["month_selection"] = self.month_selection.to_dict()
        payload["archive"] = self.archive.to_dict()
        payload["upload"] = self.upload.to_dict()
        return payload

    def resolve_path(self, value: str) -> Path:
        path = Path(value).expanduser()
        if path.is_absolute():
            return path
        base = Path(self.base_dir) if self.base_dir else Path.cwd()
        return (base / path).resolve()

    def resolved_root(self) -> Path:
        return self.resolve_path(self.root_path)

    def resolved_report_dir(self) -> Path:
        return self.resolve_path(self.report_dir)

    def resolved_command_path(self) -> str:
        if not self.upload.command_path:
            defaults = {
                "aws_cli": "aws",
                "fastglacier_cli": "glacier-con.exe",
            }
            return defaults.get(self.upload.provider, "")

        candidate = Path(self.upload.command_path)
        if candidate.is_absolute():
            return str(candidate)
        if len(candidate.parts) > 1:
            return str(self.resolve_path(self.upload.command_path))
        return self.upload.command_path


@dataclass
class ProjectConfig:
    default_profile: str | None = None
    profiles: list[Profile] = field(default_factory=list)
    base_dir: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any], base_dir: str) -> "ProjectConfig":
        profiles = [Profile.from_dict(item, base_dir=base_dir) for item in data.get("profiles", [])]
        return cls(
            default_profile=data.get("default_profile"),
            profiles=profiles,
            base_dir=base_dir,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "default_profile": self.default_profile,
            "profiles": [profile.to_dict() for profile in self.profiles],
        }

    def get_profile(self, name: str | None = None) -> Profile:
        target_name = name or self.default_profile
        if not target_name and self.profiles:
            return self.profiles[0]
        for profile in self.profiles:
            if profile.name == target_name:
                return profile
        raise KeyError(f"No existe el perfil '{target_name}'.")


@dataclass
class FileRecord:
    path: str
    size: int
    modified_at: str

    @classmethod
    def from_path(cls, path: Path) -> "FileRecord":
        stat = path.stat()
        return cls(
            path=str(path),
            size=stat.st_size,
            modified_at=datetime.fromtimestamp(stat.st_mtime).isoformat(),
        )


@dataclass
class CleanupResult:
    mode: str
    root_path: str
    dry_run: bool
    month_number: int | None
    processed_folders: list[str] = field(default_factory=list)
    protected_dirs: list[str] = field(default_factory=list)
    deleted_files: list[FileRecord] = field(default_factory=list)
    kept_files: list[FileRecord] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def deleted_count(self) -> int:
        return len(self.deleted_files)

    @property
    def deleted_bytes(self) -> int:
        return sum(item.size for item in self.deleted_files)

    @property
    def kept_count(self) -> int:
        return len(self.kept_files)

    @property
    def kept_bytes(self) -> int:
        return sum(item.size for item in self.kept_files)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ArchiveArtifact:
    path: str
    size: int


@dataclass
class ArchiveResult:
    enabled: bool
    dry_run: bool
    artifacts: list[ArchiveArtifact] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.artifacts)

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.artifacts)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UploadResult:
    enabled: bool
    provider: str
    dry_run: bool
    destination: str
    attempted_count: int = 0
    attempted_bytes: int = 0
    uploaded_count: int = 0
    uploaded_bytes: int = 0
    commands: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PipelineResult:
    profile_name: str
    status: str
    started_at: str
    ended_at: str
    duration_seconds: float
    dry_run: bool
    mode: str
    month_number: int | None
    source_root: str
    cleanup: CleanupResult
    archive: ArchiveResult
    upload: UploadResult
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    report_json_path: str = ""
    report_html_path: str = ""
    email_subject: str = ""
    email_html: str = ""
    email_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
