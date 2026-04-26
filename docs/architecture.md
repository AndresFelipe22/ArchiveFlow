# Arquitectura

## Objetivo

Convertir dos scripts locales en una aplicacion mantenible, automatizable y presentable para GitHub.

## Capas

### 1. Capa de entrada

- `run_gui.py`: abre la interfaz de escritorio.
- `run_cli.py`: ejecuta el motor desde terminal.
- `backup_curator/cli.py`: subcomandos `run`, `list-profiles` y `gui`.

### 2. Capa de configuracion

- `backup_curator/config.py`
- `backup_curator/models.py`

Responsabilidad:

- Cargar perfiles JSON.
- Resolver rutas relativas.
- Separar configuracion de limpieza, archivado y subida.

### 3. Capa de dominio

- `services/cleanup.py`
- `services/archive.py`
- `services/upload.py`
- `pipeline.py`

Responsabilidad:

- Aplicar la logica de negocio.
- Mantener la ejecucion desacoplada de la interfaz.
- Permitir orquestacion tanto manual como por n8n.

### 4. Capa de salida

- `reporting.py`
- reportes `HTML` y `JSON`

Responsabilidad:

- Preparar evidencia de la ejecucion.
- Facilitar correo, auditoria y seguimiento.

## Flujo interno

```text
Perfil JSON
   -> Carga/validacion
   -> Cleanup
   -> Archivado opcional
   -> Subida opcional
   -> Reporte HTML/JSON
   -> GUI / CLI / n8n / Email
```

## Decisiones tecnicas

- Python puro para no duplicar stack ni meter dependencias pesadas.
- GUI con `ttkbootstrap` para un look moderno sin Electron.
- Reporte JSON como contrato estable con n8n.
- Estrategia por perfiles para soportar varios clientes o carpetas.
- Integracion AWS por CLI para no acoplar credenciales al codigo.

## Evolucion recomendada

Cuando ya tengas credenciales y rutas reales, los siguientes pasos naturales serian:

1. Añadir validacion mas estricta de configuracion.
2. Guardar historico de ejecuciones en SQLite.
3. Adjuntar el HTML como archivo o cuerpo del correo en n8n.
4. Empaquetar ejecutable con `pyinstaller` si lo quieres distribuir internamente.
