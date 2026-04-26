from __future__ import annotations

import shlex
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

try:
    import ttkbootstrap as tb
    from ttkbootstrap import ttk
    from ttkbootstrap.scrolled import ScrolledText
except ImportError:  # pragma: no cover
    tb = None
    from tkinter import ttk
    from tkinter.scrolledtext import ScrolledText

from ..config import load_project_config, save_project_config
from ..models import ArchiveConfig, MonthSelection, Profile, ProjectConfig, UploadConfig
from ..pipeline import run_profile
from ..utils import dumps_pretty


def _style(style_name: str) -> dict[str, str]:
    return {"bootstyle": style_name} if tb else {}


def _default_project(base_dir: str) -> ProjectConfig:
    profile = Profile(
        name="perfil-local",
        mode="curate_monthly",
        root_path=r"C:\Ruta\A\Tus\Backups",
        recursive=True,
        patterns=["*.nb3", "*.tmp", "*.sql.gz"],
        month_selection=MonthSelection(kind="all"),
        match_month_folders=False,
        keep_per_month=3,
        report_dir="reports",
        archive=ArchiveConfig(enabled=False, scope="processed_folders", format_preference="auto", overwrite=True),
        upload=UploadConfig(
            enabled=False,
            provider="aws_cli",
            scope="remaining_files",
            command_path="aws",
            destination="s3://mi-bucket/backups",
            region="us-east-1",
        ),
        base_dir=base_dir,
    )
    return ProjectConfig(default_profile=profile.name, profiles=[profile], base_dir=base_dir)


class BackupCuratorApp:
    def __init__(self, root: tk.Tk, config_path: str | None = None) -> None:
        self.root = root
        self.root.title("ArchiveFlow")
        self.root.geometry("1180x860")
        self.project_config: ProjectConfig | None = None
        self._active_profile_name: str | None = None
        self._build_variables(config_path)
        self._build_layout()
        self._load_initial_config()

    def _build_variables(self, config_path: str | None) -> None:
        default_path = Path(config_path).expanduser().resolve() if config_path else Path.cwd() / "config.local.json"
        self.config_path_var = tk.StringVar(value=str(default_path))
        self.profile_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Listo")

        self.name_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="curate_monthly")
        self.root_path_var = tk.StringVar()
        self.recursive_var = tk.BooleanVar(value=True)
        self.patterns_var = tk.StringVar(value="*.nb3, *.tmp, *.sql.gz")
        self.month_kind_var = tk.StringVar(value="all")
        self.month_value_var = tk.IntVar(value=1)
        self.match_month_folders_var = tk.BooleanVar(value=False)
        self.keep_per_month_var = tk.IntVar(value=3)
        self.report_dir_var = tk.StringVar(value="reports")

        self.archive_enabled_var = tk.BooleanVar(value=False)
        self.archive_scope_var = tk.StringVar(value="processed_folders")
        self.archive_format_var = tk.StringVar(value="auto")
        self.archive_overwrite_var = tk.BooleanVar(value=True)
        self.archive_password_var = tk.StringVar()

        self.upload_enabled_var = tk.BooleanVar(value=False)
        self.upload_provider_var = tk.StringVar(value="aws_cli")
        self.upload_scope_var = tk.StringVar(value="remaining_files")
        self.upload_command_path_var = tk.StringVar(value="aws")
        self.upload_destination_var = tk.StringVar()
        self.upload_region_var = tk.StringVar(value="us-east-1")
        self.fastglacier_account_var = tk.StringVar()
        self.fastglacier_password_var = tk.StringVar()
        self.upload_extra_args_var = tk.StringVar()

    def _build_layout(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        header = ttk.Frame(self.root, padding=20)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        title = ttk.Label(header, text="ArchiveFlow", font=("Segoe UI Semibold", 22))
        title.grid(row=0, column=0, sticky="w")
        subtitle = ttk.Label(
            header,
            text="Depura backups, genera reportes y deja listo el proceso para n8n y subida a AWS.",
        )
        subtitle.grid(row=1, column=0, sticky="w", pady=(4, 0))
        status = ttk.Label(header, textvariable=self.status_var, **_style("info"))
        status.grid(row=0, column=1, rowspan=2, sticky="e")

        toolbar = ttk.Frame(self.root, padding=(20, 0, 20, 12))
        toolbar.grid(row=1, column=0, sticky="ew")
        toolbar.columnconfigure(1, weight=1)
        ttk.Label(toolbar, text="Config JSON").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(toolbar, textvariable=self.config_path_var).grid(row=0, column=1, sticky="ew")
        ttk.Button(toolbar, text="Buscar", command=self._browse_config).grid(row=0, column=2, padx=6)
        ttk.Button(toolbar, text="Cargar", command=self._load_initial_config).grid(row=0, column=3, padx=6)
        ttk.Button(toolbar, text="Guardar", command=self._save_config).grid(row=0, column=4, padx=6)

        body = ttk.Panedwindow(self.root, orient="vertical")
        body.grid(row=2, column=0, sticky="nsew", padx=20, pady=(0, 20))

        top = ttk.Frame(body, padding=8)
        bottom = ttk.Frame(body, padding=8)
        body.add(top, weight=4)
        body.add(bottom, weight=2)

        top.columnconfigure(0, weight=1)
        top.rowconfigure(1, weight=1)

        profile_bar = ttk.Frame(top)
        profile_bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        profile_bar.columnconfigure(1, weight=1)
        ttk.Label(profile_bar, text="Perfil").grid(row=0, column=0, padx=(0, 8))
        self.profile_combo = ttk.Combobox(profile_bar, textvariable=self.profile_var, state="readonly")
        self.profile_combo.grid(row=0, column=1, sticky="ew")
        self.profile_combo.bind("<<ComboboxSelected>>", self._on_profile_selected)
        ttk.Button(profile_bar, text="Nuevo", command=self._new_profile).grid(row=0, column=2, padx=6)
        ttk.Button(profile_bar, text="Eliminar", command=self._delete_profile).grid(row=0, column=3, padx=6)
        ttk.Button(profile_bar, text="Simular", command=lambda: self._run_profile(True), **_style("secondary")).grid(
            row=0, column=4, padx=(18, 6)
        )
        ttk.Button(profile_bar, text="Ejecutar", command=lambda: self._run_profile(False), **_style("success")).grid(
            row=0, column=5
        )

        notebook = ttk.Notebook(top)
        notebook.grid(row=1, column=0, sticky="nsew")

        general_tab = ttk.Frame(notebook, padding=16)
        archive_tab = ttk.Frame(notebook, padding=16)
        upload_tab = ttk.Frame(notebook, padding=16)
        notebook.add(general_tab, text="General")
        notebook.add(archive_tab, text="Archivado")
        notebook.add(upload_tab, text="Subida")

        self._build_general_tab(general_tab)
        self._build_archive_tab(archive_tab)
        self._build_upload_tab(upload_tab)

        bottom.columnconfigure(0, weight=1)
        bottom.rowconfigure(1, weight=1)
        ttk.Label(bottom, text="Salida del proceso").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.output = ScrolledText(bottom, height=18, autohide=True) if tb else ScrolledText(bottom, height=18)
        self.output.grid(row=1, column=0, sticky="nsew")

    def _build_general_tab(self, parent: ttk.Frame) -> None:
        for col in range(4):
            parent.columnconfigure(col, weight=1)

        ttk.Label(parent, text="Nombre del perfil").grid(row=0, column=0, sticky="w")
        ttk.Entry(parent, textvariable=self.name_var).grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=(4, 12))
        ttk.Label(parent, text="Modo").grid(row=0, column=1, sticky="w")
        ttk.Combobox(
            parent,
            textvariable=self.mode_var,
            values=["curate_monthly", "delete_month_from_subfolders"],
            state="readonly",
        ).grid(row=1, column=1, sticky="ew", padx=(0, 10), pady=(4, 12))
        ttk.Label(parent, text="Reportes").grid(row=0, column=2, sticky="w")
        ttk.Entry(parent, textvariable=self.report_dir_var).grid(row=1, column=2, sticky="ew", padx=(0, 10), pady=(4, 12))
        ttk.Checkbutton(parent, text="Recursivo", variable=self.recursive_var, **_style("round-toggle")).grid(
            row=1, column=3, sticky="w", pady=(4, 12)
        )

        ttk.Label(parent, text="Carpeta a procesar").grid(row=2, column=0, sticky="w")
        ttk.Entry(parent, textvariable=self.root_path_var).grid(row=3, column=0, columnspan=3, sticky="ew", pady=(4, 12))
        ttk.Button(parent, text="Seleccionar carpeta", command=self._browse_root).grid(row=3, column=3, sticky="ew", pady=(4, 12))

        ttk.Label(parent, text="Patrones").grid(row=4, column=0, sticky="w")
        ttk.Entry(parent, textvariable=self.patterns_var).grid(row=5, column=0, columnspan=4, sticky="ew", pady=(4, 12))

        ttk.Label(parent, text="Politica de mes").grid(row=6, column=0, sticky="w")
        ttk.Combobox(
            parent,
            textvariable=self.month_kind_var,
            values=["all", "current", "previous", "explicit"],
            state="readonly",
        ).grid(row=7, column=0, sticky="ew", padx=(0, 10), pady=(4, 12))
        ttk.Label(parent, text="Mes explicito").grid(row=6, column=1, sticky="w")
        ttk.Spinbox(parent, from_=1, to=12, textvariable=self.month_value_var, width=8).grid(
            row=7, column=1, sticky="w", pady=(4, 12)
        )
        ttk.Label(parent, text="Conservar por mes").grid(row=6, column=2, sticky="w")
        ttk.Spinbox(parent, from_=2, to=12, textvariable=self.keep_per_month_var, width=8).grid(
            row=7, column=2, sticky="w", pady=(4, 12)
        )
        ttk.Checkbutton(
            parent,
            text="Buscar carpetas por nombre del mes",
            variable=self.match_month_folders_var,
            **_style("round-toggle"),
        ).grid(row=7, column=3, sticky="w", pady=(4, 12))

    def _build_archive_tab(self, parent: ttk.Frame) -> None:
        for col in range(4):
            parent.columnconfigure(col, weight=1)

        ttk.Checkbutton(parent, text="Activar archivado", variable=self.archive_enabled_var, **_style("round-toggle")).grid(
            row=0, column=0, sticky="w", pady=(0, 14)
        )
        ttk.Checkbutton(
            parent,
            text="Sobrescribir si ya existe",
            variable=self.archive_overwrite_var,
            **_style("round-toggle"),
        ).grid(row=0, column=1, sticky="w", pady=(0, 14))

        ttk.Label(parent, text="Scope").grid(row=1, column=0, sticky="w")
        ttk.Combobox(
            parent,
            textvariable=self.archive_scope_var,
            values=["processed_folders", "root"],
            state="readonly",
        ).grid(row=2, column=0, sticky="ew", padx=(0, 10), pady=(4, 12))

        ttk.Label(parent, text="Formato").grid(row=1, column=1, sticky="w")
        ttk.Combobox(
            parent,
            textvariable=self.archive_format_var,
            values=["auto", "zip", "rar"],
            state="readonly",
        ).grid(row=2, column=1, sticky="ew", padx=(0, 10), pady=(4, 12))

        ttk.Label(parent, text="Password RAR opcional").grid(row=1, column=2, sticky="w")
        ttk.Entry(parent, textvariable=self.archive_password_var, show="*").grid(
            row=2, column=2, sticky="ew", padx=(0, 10), pady=(4, 12)
        )

        help_text = (
            "Si WinRAR no existe en la maquina, el proyecto cae automaticamente a ZIP. "
            "Con scope=processed_folders se comporta parecido al script original cuando procesas carpetas objetivo."
        )
        ttk.Label(parent, text=help_text, wraplength=820, justify="left").grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(8, 0)
        )

    def _build_upload_tab(self, parent: ttk.Frame) -> None:
        for col in range(4):
            parent.columnconfigure(col, weight=1)

        ttk.Checkbutton(parent, text="Activar subida", variable=self.upload_enabled_var, **_style("round-toggle")).grid(
            row=0, column=0, sticky="w", pady=(0, 14)
        )

        ttk.Label(parent, text="Proveedor").grid(row=1, column=0, sticky="w")
        ttk.Combobox(
            parent,
            textvariable=self.upload_provider_var,
            values=["aws_cli", "fastglacier_cli", "none"],
            state="readonly",
        ).grid(row=2, column=0, sticky="ew", padx=(0, 10), pady=(4, 12))

        ttk.Label(parent, text="Scope").grid(row=1, column=1, sticky="w")
        ttk.Combobox(
            parent,
            textvariable=self.upload_scope_var,
            values=["remaining_files", "archives", "remaining_and_archives"],
            state="readonly",
        ).grid(row=2, column=1, sticky="ew", padx=(0, 10), pady=(4, 12))

        ttk.Label(parent, text="Ejecutable").grid(row=1, column=2, sticky="w")
        ttk.Entry(parent, textvariable=self.upload_command_path_var).grid(
            row=2, column=2, sticky="ew", padx=(0, 10), pady=(4, 12)
        )

        ttk.Label(parent, text="Region").grid(row=1, column=3, sticky="w")
        ttk.Entry(parent, textvariable=self.upload_region_var).grid(row=2, column=3, sticky="ew", pady=(4, 12))

        ttk.Label(parent, text="Destino").grid(row=3, column=0, sticky="w")
        ttk.Entry(parent, textvariable=self.upload_destination_var).grid(
            row=4, column=0, columnspan=4, sticky="ew", pady=(4, 12)
        )

        ttk.Label(parent, text="Cuenta FastGlacier").grid(row=5, column=0, sticky="w")
        ttk.Entry(parent, textvariable=self.fastglacier_account_var).grid(
            row=6, column=0, sticky="ew", padx=(0, 10), pady=(4, 12)
        )
        ttk.Label(parent, text="Password FastGlacier").grid(row=5, column=1, sticky="w")
        ttk.Entry(parent, textvariable=self.fastglacier_password_var, show="*").grid(
            row=6, column=1, sticky="ew", padx=(0, 10), pady=(4, 12)
        )
        ttk.Label(parent, text="Argumentos extra").grid(row=5, column=2, sticky="w")
        ttk.Entry(parent, textvariable=self.upload_extra_args_var).grid(
            row=6, column=2, columnspan=2, sticky="ew", pady=(4, 12)
        )

        help_text = (
            "AWS CLI espera un destino tipo s3://bucket/prefijo. "
            "FastGlacier usa glacier-con.exe upload account ruta region vault/carpeta, "
            "asi que el destino debe ser algo como MiVault/backups-cliente."
        )
        ttk.Label(parent, text=help_text, wraplength=820, justify="left").grid(
            row=7, column=0, columnspan=4, sticky="w", pady=(8, 0)
        )

    def _browse_config(self) -> None:
        selected = filedialog.asksaveasfilename(
            title="Selecciona o crea un config JSON",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile=Path(self.config_path_var.get()).name,
        )
        if selected:
            self.config_path_var.set(selected)

    def _browse_root(self) -> None:
        selected = filedialog.askdirectory(title="Selecciona la carpeta de backups")
        if selected:
            self.root_path_var.set(selected)

    def _load_initial_config(self) -> None:
        config_path = Path(self.config_path_var.get()).expanduser().resolve()
        base_dir = str(config_path.parent)
        if config_path.exists():
            self.project_config = load_project_config(config_path)
        else:
            self.project_config = _default_project(base_dir)
            self.project_config.base_dir = base_dir
        self._refresh_profile_combo()
        profile = self.project_config.get_profile(self.project_config.default_profile)
        self._load_profile_into_form(profile)
        self._log(f"Configuracion lista: {config_path}")

    def _refresh_profile_combo(self) -> None:
        if not self.project_config:
            return
        names = [profile.name for profile in self.project_config.profiles]
        self.profile_combo["values"] = names
        if names:
            current = self.project_config.default_profile if self.project_config.default_profile in names else names[0]
            self.profile_var.set(current)
            self._active_profile_name = current

    def _on_profile_selected(self, _event=None) -> None:
        if not self.project_config:
            return
        self._persist_current_profile()
        selected = self.profile_var.get()
        profile = self.project_config.get_profile(selected)
        self._load_profile_into_form(profile)

    def _load_profile_into_form(self, profile: Profile) -> None:
        self._active_profile_name = profile.name
        self.profile_var.set(profile.name)
        self.name_var.set(profile.name)
        self.mode_var.set(profile.mode)
        self.root_path_var.set(profile.root_path)
        self.recursive_var.set(profile.recursive)
        self.patterns_var.set(", ".join(profile.patterns))
        self.month_kind_var.set(profile.month_selection.kind)
        self.month_value_var.set(profile.month_selection.value or 1)
        self.match_month_folders_var.set(profile.match_month_folders)
        self.keep_per_month_var.set(profile.keep_per_month)
        self.report_dir_var.set(profile.report_dir)

        self.archive_enabled_var.set(profile.archive.enabled)
        self.archive_scope_var.set(profile.archive.scope)
        self.archive_format_var.set(profile.archive.format_preference)
        self.archive_overwrite_var.set(profile.archive.overwrite)
        self.archive_password_var.set(profile.archive.password)

        self.upload_enabled_var.set(profile.upload.enabled)
        self.upload_provider_var.set(profile.upload.provider)
        self.upload_scope_var.set(profile.upload.scope)
        self.upload_command_path_var.set(profile.upload.command_path or "")
        self.upload_destination_var.set(profile.upload.destination)
        self.upload_region_var.set(profile.upload.region)
        self.fastglacier_account_var.set(profile.upload.fastglacier_account)
        self.fastglacier_password_var.set(profile.upload.fastglacier_password)
        self.upload_extra_args_var.set(" ".join(profile.upload.extra_args))

    def _persist_current_profile(self) -> None:
        if not self.project_config or not self.name_var.get().strip():
            return
        updated = self._profile_from_form()
        for index, profile in enumerate(self.project_config.profiles):
            if profile.name == self._active_profile_name:
                self.project_config.profiles[index] = updated
                if self.project_config.default_profile == self._active_profile_name:
                    self.project_config.default_profile = updated.name
                break
        else:
            self.project_config.profiles.append(updated)
        self._active_profile_name = updated.name
        if not self.project_config.default_profile:
            self.project_config.default_profile = updated.name
        self._refresh_profile_combo()
        self.profile_var.set(updated.name)

    def _profile_from_form(self) -> Profile:
        base_dir = str(Path(self.config_path_var.get()).expanduser().resolve().parent)
        extra_args = shlex.split(self.upload_extra_args_var.get(), posix=False) if self.upload_extra_args_var.get().strip() else []
        return Profile(
            name=self.name_var.get().strip(),
            mode=self.mode_var.get().strip(),
            root_path=self.root_path_var.get().strip(),
            recursive=self.recursive_var.get(),
            patterns=[item.strip() for item in self.patterns_var.get().split(",") if item.strip()],
            month_selection=MonthSelection(kind=self.month_kind_var.get(), value=int(self.month_value_var.get())),
            match_month_folders=self.match_month_folders_var.get(),
            keep_per_month=int(self.keep_per_month_var.get()),
            report_dir=self.report_dir_var.get().strip(),
            archive=ArchiveConfig(
                enabled=self.archive_enabled_var.get(),
                scope=self.archive_scope_var.get(),
                format_preference=self.archive_format_var.get(),
                password=self.archive_password_var.get(),
                overwrite=self.archive_overwrite_var.get(),
            ),
            upload=UploadConfig(
                enabled=self.upload_enabled_var.get(),
                provider=self.upload_provider_var.get(),
                scope=self.upload_scope_var.get(),
                command_path=self.upload_command_path_var.get().strip(),
                destination=self.upload_destination_var.get().strip(),
                region=self.upload_region_var.get().strip(),
                fastglacier_account=self.fastglacier_account_var.get().strip(),
                fastglacier_password=self.fastglacier_password_var.get(),
                extra_args=extra_args,
            ),
            base_dir=base_dir,
        )

    def _new_profile(self) -> None:
        if not self.project_config:
            self._load_initial_config()
        self._persist_current_profile()
        assert self.project_config is not None
        name = f"perfil-{len(self.project_config.profiles) + 1}"
        profile = _default_project(self.project_config.base_dir).profiles[0]
        profile.name = name
        self.project_config.profiles.append(profile)
        self.project_config.default_profile = profile.name
        self._refresh_profile_combo()
        self._load_profile_into_form(profile)

    def _delete_profile(self) -> None:
        if not self.project_config or not self.project_config.profiles:
            return
        selected = self.profile_var.get()
        if not selected:
            return
        if len(self.project_config.profiles) == 1:
            messagebox.showinfo("Perfiles", "Debe existir al menos un perfil.")
            return
        self.project_config.profiles = [profile for profile in self.project_config.profiles if profile.name != selected]
        if self.project_config.default_profile == selected:
            self.project_config.default_profile = self.project_config.profiles[0].name
        self._refresh_profile_combo()
        self._load_profile_into_form(self.project_config.get_profile(self.project_config.default_profile))

    def _save_config(self) -> None:
        if not self.project_config:
            self._load_initial_config()
        self._persist_current_profile()
        assert self.project_config is not None
        self.project_config.default_profile = self.profile_var.get()
        saved_path = save_project_config(self.config_path_var.get(), self.project_config)
        self.status_var.set("Configuracion guardada")
        self._log(f"Configuracion guardada en {saved_path}")

    def _run_profile(self, dry_run: bool) -> None:
        self._persist_current_profile()
        profile = self._profile_from_form()
        self.status_var.set("Ejecutando..." if not dry_run else "Simulando...")
        self._log(f"Iniciando {'dry-run' if dry_run else 'ejecucion real'} para {profile.name}")

        def worker() -> None:
            try:
                result = run_profile(profile, dry_run=dry_run)
                payload = dumps_pretty(result.to_dict())
                self.root.after(0, lambda: self._finish_run(result.status, payload))
            except Exception as exc:  # noqa: BLE001
                self.root.after(0, lambda: self._finish_run("error", str(exc)))

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

    def _finish_run(self, status: str, payload: str) -> None:
        status_map = {
            "success": "Proceso completado",
            "warning": "Proceso completado con advertencias",
            "error": "Proceso finalizo con errores",
        }
        self.status_var.set(status_map.get(status, status))
        self._log(payload)

    def _log(self, text: str) -> None:
        self.output.insert("end", text + "\n\n")
        self.output.see("end")


def main(config_path: str | None = None) -> None:
    if tb:
        root = tb.Window(themename="flatly")
    else:  # pragma: no cover
        root = tk.Tk()
    BackupCuratorApp(root, config_path=config_path)
    root.mainloop()
