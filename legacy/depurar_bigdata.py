#!/usr/bin/env python3
r"""
Depurar backups de BigData (.sql.gz) por mes en subcarpetas.

Características:
- Pide el mes a procesar (1-12) si no se pasa con --month.
- Solo procesa SUBCARPETAS bajo la carpeta raíz que le pases.
  - Por defecto procesa solo las subcarpetas inmediatas de `root`.
  - Con --recursive procesará todas las subcarpetas recursivamente.
- Elimina únicamente archivos con extensión .sql.gz cuya fecha de modificación
  (mtime) pertenezca al mes elegido.
- No borra carpetas ni otros tipos de archivos.
- Opciones:
  --dry-run       Mostrar lo que se eliminaría sin borrar nada
  --yes           No pedir confirmaciones (útil en ejecución automática)
  --confirm-each  Preguntar carpeta por carpeta (si no, se pregunta una vez para todo)
    --recursive     Recorrer subcarpetas recursivamente (por defecto: solo subcarpetas inmediatas)

Asunciones razonables:
    - `root` normalmente será la carpeta del AÑO (p.ej. "\\NAS\\share\\backups\\2025")
  y las subcarpetas dentro contienen backups por base/cliente. El script borrará
  archivos .sql.gz dentro de esas subcarpetas que tengan fecha del mes seleccionado.
- Usamos la fecha de modificación (mtime) como criterio.

Ejemplo:
  python depurar_bigdata.py "\\\\NAS\\share\\backups_bd\\Backups\\2025" --month 8 --recursive --confirm-each

"""
from pathlib import Path
import argparse
import sys
from datetime import datetime
from typing import List, Tuple
import os


def file_month(p: Path) -> int:
    try:
        ts = p.stat().st_mtime
    except Exception:
        return -1
    return datetime.fromtimestamp(ts).month


def find_subfolders(root: Path, recursive: bool) -> List[Path]:
    if recursive:
        return [p for p in root.rglob('*') if p.is_dir()]
    else:
        return [p for p in root.iterdir() if p.is_dir()]


def find_sqlgz_in_folder(folder: Path) -> List[Path]:
    return [p for p in folder.iterdir() if p.is_file() and p.name.lower().endswith('.sql.gz')]


def collect_targets(root: Path, month: int, recursive: bool) -> List[Tuple[Path, List[Path]]]:
    """Return list of (folder, [files_to_delete])"""
    folders = find_subfolders(root, recursive)
    result = []
    for f in sorted(folders):
        try:
            files = find_sqlgz_in_folder(f)
        except Exception:
            files = []
        to_del = [p for p in files if file_month(p) == month]
        if to_del:
            result.append((f, sorted(to_del)))
    return result


def confirm(prompt: str, default: bool = False) -> bool:
    r = input(prompt + ' ').strip().lower()
    if not r:
        return default
    return r in ('y', 's', 'yes', 'si')


def main():
    ap = argparse.ArgumentParser(description='Depurar archivos .sql.gz por mes en subcarpetas (BigData).')
    ap.add_argument('root', nargs='?', help='Carpeta raíz que contiene subcarpetas por procesar (si se omite, se pedirá)')
    ap.add_argument('--month', type=int, choices=range(1, 13), help='Número de mes (1=enero .. 12=diciembre)')
    ap.add_argument('--recursive', action='store_true', help='Procesar subcarpetas recursivamente (por defecto: solo subcarpetas inmediatas)')
    ap.add_argument('--dry-run', action='store_true', help='No borrar; sólo mostrar qué se eliminaría')
    ap.add_argument('--yes', action='store_true', help='No pedir confirmación (acepta todo)')
    ap.add_argument('--confirm-each', action='store_true', help='Pedir confirmación carpeta por carpeta en vez de una sola vez')
    args = ap.parse_args()

    # Si no se pasa `root`, usar la carpeta donde está este script (sin pedir entrada)
    if args.root:
        root = Path(args.root)
    else:
        # la carpeta del propio script es la raíz por defecto
        root = Path(__file__).resolve().parent
        print(f'Usando carpeta del script como raíz: {root}')
    if not root.exists() or not root.is_dir():
        print(f'Error: la ruta {root} no existe o no es una carpeta', file=sys.stderr)
        sys.exit(2)

    month = args.month
    if month is None:
        print('Seleccione el mes a depurar:')
        for i, name in enumerate(['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre'], start=1):
            print(f'{i}. {name.capitalize()}')
        try:
            resp = input('Mes (1-12): ').strip()
            month = int(resp)
            if not (1 <= month <= 12):
                raise ValueError()
        except Exception:
            print('Mes inválido. Salida.', file=sys.stderr)
            sys.exit(2)

    targets = collect_targets(root, month, args.recursive)
    total_files = sum(len(files) for _, files in targets)
    total_folders = len(targets)

    if total_files == 0:
        print(f'No se encontraron archivos .sql.gz del mes {month} bajo las subcarpetas de {root}. Nada que hacer.')
        return

    print(f'Se encontraron {total_files} archivos .sql.gz en {total_folders} carpetas que pertenecen al mes {month}.')

    if args.dry_run:
        print('\n[dry-run] Lista de archivos que se eliminarían:')
        for folder, files in targets:
            print(f'\nCarpeta: {folder} -> {len(files)} archivos')
            for p in files:
                print('  -', p)
        return

    # Confirmación: elegir modo (global o carpeta por carpeta) si no se pasó --yes
    confirm_each = args.confirm_each
    if not args.yes:
        if not confirm_each:
            # preguntar si el usuario prefiere confirmación carpeta por carpeta
            try:
                resp = input('¿Desea confirmar carpeta por carpeta en vez de una única confirmación global? [y/N]: ').strip().lower()
            except EOFError:
                resp = ''
            if resp in ('y', 's', 'yes', 'si'):
                confirm_each = True

        if not confirm_each:
            ok = confirm(f'¿Desea eliminar los {total_files} archivos ahora? [y/N]:', default=False)
            if not ok:
                print('Operación cancelada por el usuario.')
                return

    # Ejecutar borrado
    deleted = 0
    errors = []
    for folder, files in targets:
        if confirm_each and not args.yes:
            ok = confirm(f"Carpeta: {folder} -> eliminar {len(files)} archivos .sql.gz? [y/N]:", default=False)
            if not ok:
                print(f'Omitiendo carpeta {folder}')
                continue

        for p in files:
            try:
                p.unlink()
                deleted += 1
                print(f'Eliminado: {p}')
            except Exception as e:
                errors.append((p, str(e)))
                print(f'Error eliminando {p}: {e}')

    print('\nResumen:')
    print(f'  Eliminados: {deleted}')
    if errors:
        print(f'  Errores: {len(errors)}')
        for p, e in errors:
            print(f'    - {p}: {e}')


if __name__ == '__main__':
    main()
