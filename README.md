# ArchiveFlow

Proyecto para depurar backups, archivarlos si hace falta y subir el resultado a AWS desde una interfaz ligera o desde CLI, dejando la automatizacion lista para n8n.

## Lo que resuelve

- Unifica la logica de tus dos scripts originales en perfiles reutilizables.
- Mantiene una estructura profesional para subir a GitHub.
- Incluye GUI de escritorio ligera en Python.
- Genera reportes JSON y HTML listos para correo.
- Permite subir los archivos restantes con `aws s3 sync/cp`.
- Soporta FastGlacier CLI como alternativa para Glacier Vaults.
- Se integra con n8n para ejecucion cada 15 dias y correo automatizado.

## Estructura

```text
archiveflow/
├─ docs/
│  ├─ architecture.md
│  └─ n8n-setup.md
├─ examples/
│  └─ config.example.json
├─ legacy/
│  ├─ depurar.py
│  └─ depurar_bigdata.py
├─ n8n/
│  └─ build_email_payload.js
├─ src/
│  └─ backup_curator/
│     ├─ services/
│     └─ ui/
├─ tests/
├─ run_cli.py
├─ run_gui.py
└─ pyproject.toml
```

## Modos de trabajo

### `curate_monthly`

Replica la idea del script `depurar.py`:

- Busca patrones como `*.nb3`, `*.tmp`, `*.sql.gz`.
- Agrupa por mes usando fecha de modificacion.
- Conserva `primero + medio + ultimo` por mes.
- Puede trabajar por carpeta raiz o buscando carpetas con nombre del mes.

### `delete_month_from_subfolders`

Replica la idea del script `depurar_bigdata.py`:

- Recorre subcarpetas.
- Elimina archivos del mes configurado.
- Es util para limpiezas tipo BigData por lote mensual.

## Instalacion

```powershell
cd "C:\Users\Felipe\Desktop\Subir y depurar n8n"
python -m venv .venv
.venv\Scripts\activate
pip install -e .
```

## Uso rapido

Interfaz grafica:

```powershell
python run_gui.py
```

CLI en simulacion:

```powershell
python run_cli.py run --config examples/config.example.json --profile curacion_mensual --dry-run
```

CLI con salida JSON para n8n:

```powershell
python run_cli.py run --config config.local.json --profile curacion_mensual --json
```

## Configuracion

Parte de una copia de [examples/config.example.json](./examples/config.example.json).

Campos importantes:

- `root_path`: carpeta real donde estan tus backups.
- `report_dir`: donde se guardan los reportes HTML y JSON.
- `upload.provider`: `aws_cli` o `fastglacier_cli`.
- `upload.destination`: `s3://bucket/prefijo` para AWS CLI o `Vault/Carpeta` para FastGlacier.
- `month_selection.kind`: `all`, `current`, `previous` o `explicit`.

## Subida a AWS

### AWS CLI

Pensado para S3 normal o clases de almacenamiento como Glacier / Deep Archive via S3:

- `upload.provider = "aws_cli"`
- `upload.command_path = "aws"`
- `upload.destination = "s3://mi-bucket/backups/n8n"`
- `upload.extra_args = ["--storage-class", "DEEP_ARCHIVE"]`

### FastGlacier CLI

Pensado para Glacier Vaults con `glacier-con.exe`:

- `upload.provider = "fastglacier_cli"`
- `upload.command_path = "C:\\Program Files\\FastGlacier\\glacier-con.exe"`
- `upload.fastglacier_account = "cuenta-configurada-en-fastglacier"`
- `upload.region = "us-east-1"`
- `upload.destination = "MiVault/backups"`

## n8n

La guia completa esta en [docs/n8n-setup.md](./docs/n8n-setup.md).

Flujo recomendado:

1. `Schedule Trigger` cada 15 dias.
2. `Execute Command` para lanzar `python run_cli.py ... --json`.
3. `Code` para parsear el JSON y preparar asunto/cuerpo.
4. `Send Email` por SMTP.

## Credenciales

El repo no guarda credenciales.

- AWS CLI: configuralo con `aws configure`, SSO o variables de entorno.
- FastGlacier: deja la cuenta creada en la aplicacion y luego usa el alias.
- n8n: guarda SMTP y cualquier secreto dentro de sus credenciales.

## Pruebas

```powershell
python -m unittest discover -s tests -v
```

## Nota importante

FastGlacier no es un cliente S3 general; es una ruta alternativa hacia Glacier Vaults. Si tu objetivo real es un bucket S3, la opcion mas limpia para automatizar y medir cargas suele ser `aws s3`.
