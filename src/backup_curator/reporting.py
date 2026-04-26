from __future__ import annotations

import json
from pathlib import Path

from .models import PipelineResult, month_label
from .utils import format_bytes


def apply_reports(result: PipelineResult, report_dir: Path) -> PipelineResult:
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = result.started_at.replace(":", "-")
    json_path = report_dir / f"{result.profile_name}-{stamp}.json"
    html_path = report_dir / f"{result.profile_name}-{stamp}.html"
    result.report_json_path = str(json_path)
    result.report_html_path = str(html_path)

    result.email_subject = build_subject(result)
    result.email_text = build_plain_text(result)
    result.email_html = build_html(result)

    with json_path.open("w", encoding="utf-8") as handle:
        json.dump(result.to_dict(), handle, indent=2, ensure_ascii=False)
        handle.write("\n")

    with html_path.open("w", encoding="utf-8") as handle:
        handle.write(result.email_html)

    return result


def build_subject(result: PipelineResult) -> str:
    status_map = {
        "success": "OK",
        "warning": "Con advertencias",
        "error": "Con errores",
    }
    return f"[ArchiveFlow] {result.profile_name} - {status_map.get(result.status, result.status)}"


def build_plain_text(result: PipelineResult) -> str:
    return (
        f"Perfil: {result.profile_name}\n"
        f"Estado: {result.status}\n"
        f"Modo: {result.mode}\n"
        f"Mes: {month_label(result.month_number)}\n"
        f"Eliminados: {result.cleanup.deleted_count} archivos / {format_bytes(result.cleanup.deleted_bytes)}\n"
        f"Conservados: {result.cleanup.kept_count} archivos / {format_bytes(result.cleanup.kept_bytes)}\n"
        f"Subidos: {result.upload.uploaded_count} archivos / {format_bytes(result.upload.uploaded_bytes)}\n"
        f"Destino: {result.upload.destination or 'N/A'}\n"
        f"Errores: {len(result.errors)}\n"
        f"Advertencias: {len(result.warnings)}\n"
    )


def build_html(result: PipelineResult) -> str:
    error_html = "".join(f"<li>{item}</li>" for item in result.errors) or "<li>Sin errores</li>"
    warning_html = "".join(f"<li>{item}</li>" for item in result.warnings) or "<li>Sin advertencias</li>"
    commands_html = "".join(f"<li><code>{item}</code></li>" for item in result.upload.commands) or "<li>No aplica</li>"
    return f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>{build_subject(result)}</title>
  <style>
    body {{
      font-family: "Segoe UI", Arial, sans-serif;
      background: #f4f7fb;
      color: #1c2430;
      margin: 0;
      padding: 32px;
    }}
    .wrap {{
      max-width: 920px;
      margin: 0 auto;
      background: white;
      border-radius: 12px;
      padding: 32px;
      box-shadow: 0 12px 32px rgba(16, 24, 40, 0.08);
    }}
    .status {{
      display: inline-block;
      padding: 8px 12px;
      border-radius: 999px;
      background: {"#dcfce7" if result.status == "success" else "#fef3c7" if result.status == "warning" else "#fee2e2"};
      color: {"#166534" if result.status == "success" else "#92400e" if result.status == "warning" else "#991b1b"};
      font-weight: 700;
      margin-bottom: 16px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 20px 0;
    }}
    th, td {{
      border-bottom: 1px solid #e5e7eb;
      text-align: left;
      padding: 12px 10px;
    }}
    th {{
      font-size: 12px;
      color: #5b6575;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    code {{
      background: #eef2ff;
      border-radius: 6px;
      padding: 2px 6px;
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="status">{result.status.upper()}</div>
    <h1>{result.profile_name}</h1>
    <p>Proceso ejecutado sobre <code>{result.source_root}</code> en modo <strong>{result.mode}</strong>.</p>
    <table>
      <tr><th>Mes</th><td>{month_label(result.month_number)}</td></tr>
      <tr><th>Inicio</th><td>{result.started_at}</td></tr>
      <tr><th>Fin</th><td>{result.ended_at}</td></tr>
      <tr><th>Duracion</th><td>{result.duration_seconds:.2f} s</td></tr>
      <tr><th>Dry run</th><td>{'Si' if result.dry_run else 'No'}</td></tr>
      <tr><th>Destino upload</th><td>{result.upload.destination or 'N/A'}</td></tr>
    </table>
    <h2>Resumen</h2>
    <table>
      <tr><th>Metrica</th><th>Archivos</th><th>Peso</th></tr>
      <tr><td>Eliminados</td><td>{result.cleanup.deleted_count}</td><td>{format_bytes(result.cleanup.deleted_bytes)}</td></tr>
      <tr><td>Conservados</td><td>{result.cleanup.kept_count}</td><td>{format_bytes(result.cleanup.kept_bytes)}</td></tr>
      <tr><td>Subidos</td><td>{result.upload.uploaded_count}</td><td>{format_bytes(result.upload.uploaded_bytes)}</td></tr>
      <tr><td>Intentados</td><td>{result.upload.attempted_count}</td><td>{format_bytes(result.upload.attempted_bytes)}</td></tr>
      <tr><td>Archivos de archivo</td><td>{result.archive.count}</td><td>{format_bytes(result.archive.total_bytes)}</td></tr>
    </table>
    <h2>Comandos de subida</h2>
    <ul>{commands_html}</ul>
    <h2>Advertencias</h2>
    <ul>{warning_html}</ul>
    <h2>Errores</h2>
    <ul>{error_html}</ul>
  </div>
</body>
</html>
"""
