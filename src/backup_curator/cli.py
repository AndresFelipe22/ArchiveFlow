from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_project_config
from .pipeline import run_profile
from .utils import format_bytes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ArchiveFlow CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Ejecuta un perfil")
    run_parser.add_argument("--config", required=True, help="Ruta al archivo JSON de configuracion")
    run_parser.add_argument("--profile", help="Nombre del perfil a ejecutar")
    run_parser.add_argument("--dry-run", action="store_true", help="Solo simula")
    run_parser.add_argument("--json", action="store_true", help="Devuelve el reporte en JSON")

    list_parser = subparsers.add_parser("list-profiles", help="Lista perfiles disponibles")
    list_parser.add_argument("--config", required=True, help="Ruta al archivo JSON de configuracion")

    gui_parser = subparsers.add_parser("gui", help="Abre la interfaz grafica")
    gui_parser.add_argument("--config", help="Ruta al archivo JSON de configuracion")

    args = parser.parse_args(argv)
    if args.command == "list-profiles":
        return _list_profiles(args.config)
    if args.command == "gui":
        from .ui.app import main as gui_main

        gui_main(config_path=args.config)
        return 0
    return _run_command(args.config, args.profile, args.dry_run, args.json)


def _list_profiles(config_path: str) -> int:
    config = load_project_config(config_path)
    for profile in config.profiles:
        marker = "*" if profile.name == config.default_profile else " "
        print(f"{marker} {profile.name} ({profile.mode}) -> {profile.root_path}")
    return 0


def _run_command(config_path: str, profile_name: str | None, dry_run: bool, emit_json: bool) -> int:
    try:
        config = load_project_config(config_path)
        profile = config.get_profile(profile_name)
        result = run_profile(profile, dry_run=dry_run)
        if emit_json:
            print(json.dumps(result.to_dict(), ensure_ascii=False))
        else:
            _print_summary(result)
        return 1 if result.status == "error" else 0
    except Exception as exc:  # noqa: BLE001
        if emit_json:
            payload = {
                "status": "error",
                "error": str(exc),
                "config": str(Path(config_path).resolve()),
                "profile": profile_name,
            }
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1


def _print_summary(result) -> None:
    print(f"Perfil: {result.profile_name}")
    print(f"Estado: {result.status}")
    print(f"Eliminados: {result.cleanup.deleted_count} ({format_bytes(result.cleanup.deleted_bytes)})")
    print(f"Conservados: {result.cleanup.kept_count} ({format_bytes(result.cleanup.kept_bytes)})")
    print(f"Subidos: {result.upload.uploaded_count} ({format_bytes(result.upload.uploaded_bytes)})")
    if result.errors:
        print("Errores:")
        for item in result.errors:
            print(f"  - {item}")
