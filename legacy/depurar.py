# !/usr/bin/env python3
"""
Depurar backups .nb3 en una carpeta.
- Usa la fecha de modificación del archivo para determinar su fecha.
- Para cada mes (año+mes) mantiene hasta 3 archivos: el primero (fecha mínima),
  el "del medio" (el cuyo día del mes está más cerca del día medio del mes),
  y el último (fecha máxima).
- Borra los demás .nb3 y no toca otros tipos de archivos ni carpetas.

Uso desde el Explorador: ejecutar este script pasando la carpeta como argumento
(o arrastrar la carpeta a un acceso directo que ejecute este script).

Opciones:
  path        Carpeta a procesar (por defecto, el directorio actual)
  --dry-run   Mostrar qué se eliminaría sin borrar nada
  --yes       Ejecutar sin pedir confirmación
  --recursive Buscar en subcarpetas (opcional; por defecto no)
    --archive   Crear archivos de archivado (ZIP o RAR). Si se procesan carpetas
                            objetivo por mes (con --month o selección interactiva), se creará
                            un archivo por cada carpeta de mes encontrada y se guardará en la
                            carpeta padre de esa carpeta de mes (p. ej. comprimir
                            '.../Nueva carpeta/Agosto' y guardar 'Agosto.zip' en
                            '.../Nueva carpeta'). Si no se especifica mes, el comportamiento
                            antiguo permanece: se archiva la carpeta donde está este script.
"""

from pathlib import Path
import argparse
import calendar
from datetime import datetime
from collections import defaultdict
import os
import sys
from typing import Iterable, Set
import zipfile
from datetime import datetime as _dt
import subprocess
import shutil


# Extensiones a procesar (clave legible -> patrón)
TARGET_PATTERNS = {
    'nb3': '*.nb3',
    'tmp': '*.tmp',
    'sql.gz': '*.sql.gz',
}


def find_files_by_ext(path: Path, recursive: bool):
    """Return a dict mapping extension-key -> list[Path] for files matching TARGET_PATTERNS.
    If recursive is True, use rglob for each pattern, otherwise glob in the given folder.
    """
    result = {}
    for key, pat in TARGET_PATTERNS.items():
        if recursive:
            result[key] = [p for p in path.rglob(pat) if p.is_file()]
        else:
            result[key] = [p for p in path.glob(pat) if p.is_file()]
    return result


def file_date(p: Path):
    # Usamos la fecha de modificación como la fecha del backup
    ts = p.stat().st_mtime
    return datetime.fromtimestamp(ts).date()


def group_by_month(files):
    groups = defaultdict(list)
    for p in files:
        d = file_date(p)
        key = (d.year, d.month)
        groups[key].append((p, d))
    return groups


MONTH_NAMES_ES = [
    'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'
]


def month_name_from_number(n: int) -> str:
    if 1 <= n <= 12:
        return MONTH_NAMES_ES[n - 1]
    raise ValueError('Número de mes inválido: debe estar entre 1 y 12')


def find_target_folders(root: Path, month_name: str) -> list:
    """Buscar carpetas bajo `root` (recursivamente) cuyo nombre sea exactamente `month_name` (caso-insensible).
    Devuelve una lista de Path.
    """
    found = []
    for p in root.rglob('*'):
        if p.is_dir() and p.name.lower() == month_name.lower():
            found.append(p)
    return found


def process_folder(root: Path, recursive: bool):
    """Procesa una carpeta concreta igual que la lógica previa del main.
    Devuelve la tupla (to_delete, protected_dirs, summary_message)
    """
    files_by_ext = find_files_by_ext(root, recursive)
    protected_dirs = []
    to_keep = set()

    if not recursive:
        # Aplicar la regla por cada tipo de fichero por separado
        for ext, files in files_by_ext.items():
            if len(files) <= 3:
                # No se aplicará la regla de borrado para este tipo
                continue
            groups = group_by_month(files)
            keep_ext = set()
            for key, flist in groups.items():
                keep = choose_keepers(flist)
                keep_ext.update(keep)
            to_keep.update(keep_ext)

        all_files = set(p for fl in files_by_ext.values() for p in fl)
        to_delete = sorted(list(all_files - to_keep))
        return to_delete, protected_dirs
    else:
        # Recursivo: procesar por cada directorio y por cada extensión por separado
        # Construir lista plana de todos archivos
        all_files = [p for fl in files_by_ext.values() for p in fl]

        # Para cada extensión, procesar por directorio
        for ext, flist_all in files_by_ext.items():
            per_dir = defaultdict(list)
            for p in flist_all:
                per_dir[p.parent].append((p, file_date(p)))

            for d, flist in per_dir.items():
                files_list = [item[0] for item in flist]

                # contar archivos de esta extensión recursivamente bajo este directorio
                d_str = str(d)
                recursive_files = [p for p in flist_all if os.path.commonpath([str(p), d_str]) == d_str]
                recursive_count = len(recursive_files)

                if recursive_count <= 3:
                    # Proteger este directorio para esta extensión
                    for p in recursive_files:
                        to_keep.add(p)
                    # marcar directorio protegido (puede repetirse)
                    protected_dirs.append(d)
                    continue

                groups = group_by_month(files_list)
                keep_dir = set()
                for key, gflist in groups.items():
                    keep = choose_keepers(gflist)
                    keep_dir.update(keep)

                if len(keep_dir) < 3:
                    overall = choose_keepers([(p, file_date(p)) for p in files_list])
                    keep_dir.update(overall)

                to_keep.update(keep_dir)

        all_files_set = set(all_files)
        to_delete = sorted(list(all_files_set - to_keep))
        # eliminar duplicados en protected_dirs
        protected_dirs = sorted(set(protected_dirs))
        return to_delete, protected_dirs


def _is_under(path: Path, directory: Path) -> bool:
    """Return True if path is the same as or a descendant of directory."""
    try:
        return path.resolve().is_relative_to(directory.resolve())
    except AttributeError:
        # Fallback for Python < 3.9
        try:
            p = str(path.resolve())
            d = str(directory.resolve())
            return os.path.commonpath([p, d]) == d
        except Exception:
            return False


def build_protected_files(files: Iterable[Path], threshold: int = 6) -> Set[Path]:
    """
    Return set of files that must not be deleted because their immediate parent directory
    contains fewer than `threshold` .nb3 files. If a directory is protected, all files under it
    (including in subdirectories) are considered protected.
    """
    per_dir = defaultdict(int)
    for p in files:
        per_dir[p.parent.resolve()] += 1

    protected_dirs = {d for d, c in per_dir.items() if c < threshold}

    protected_files = set()
    if not protected_dirs:
        return protected_files

    for p in files:
        for d in protected_dirs:
            if _is_under(p, d):
                protected_files.add(p)
                break

    return protected_files


def choose_keepers(file_date_list):
    # file_date_list: list of (Path, date)
    # devuelve set de Paths a mantener
    if not file_date_list:
        return set()
    # ordenar por fecha
    file_date_list = sorted(file_date_list, key=lambda x: x[1])
    dates = [d for _, d in file_date_list]
    files = [p for p, _ in file_date_list]
    # primero
    first = files[0]
    # último
    last = files[-1]
    # calcular día medio basado en los días presentes (min..max)
    min_day = min(d.day for d in dates)
    max_day = max(d.day for d in dates)
    mid_target = (min_day + max_day) / 2.0
    # elegir dos archivos cuyo day esté más cerca de mid_target
    def mid_key(item):
        p, d = item
        return (abs(d.day - mid_target), d)  # segunda clave para estabilidad

    sorted_by_mid = sorted(file_date_list, key=mid_key)
    mids = [p for p, _ in sorted_by_mid[:1]]  # tomar hasta dos más cercanos

    return set([first, last] + mids)


def summarize(groups):
    total = sum(len(v) for v in groups.values())
    months = len(groups)
    return total, months


def main():
    ap = argparse.ArgumentParser(description='Depurar archivos .nb3 por mes (mantener 1/medio/último).')
    ap.add_argument('path', nargs='?', default='.', help='Carpeta a procesar (por defecto: directorio actual)')
    ap.add_argument('--dry-run', action='store_true', help='No borrar, solo mostrar lo que se eliminaría')
    ap.add_argument('--yes', action='store_true', help='No preguntar confirmación')
    ap.add_argument('--recursive', action='store_true', help='Incluir subcarpetas')
    ap.add_argument('--archive', action='store_true', help='Crear un ZIP de la carpeta procesada y guardarlo en la carpeta padre')
    ap.add_argument('--month', type=int, help='Número de mes (1=enero .. 12=diciembre). Si se especifica, el script buscará carpetas cuyo nombre contenga el mes y procesará solo esas carpetas.')
    ap.add_argument('--rar-password', default='examplepassword123', help='Contraseña para proteger archivos .rar al crearlos (por defecto: examplepassword123). Use an empty string to disable.')
    args = ap.parse_args()

    root = Path(args.path).resolve()
    if not root.exists() or not root.is_dir():
        print(f'Error: la ruta {root} no existe o no es una carpeta', file=sys.stderr)
        sys.exit(2)

    # Si no se pasó --month por CLI, pedirlo interactivamente al usuario
    target_folders = None
    month_name = None
    if args.month is None:
        # Mostrar enumeración de meses y pedir número
        print('Seleccione el mes a procesar:')
        for i, m in enumerate(MONTH_NAMES_ES, start=1):
            print(f'{i}. {m.capitalize()}')
        try:
            resp = input('Mes (número 1-12, o ENTER para procesar la carpeta indicada sin filtrar por mes): ').strip()
        except EOFError:
            resp = ''

        if resp:
            try:
                mn = int(resp)
            except ValueError:
                print('Entrada inválida: se esperaba un número entre 1 y 12.', file=sys.stderr)
                sys.exit(2)
            try:
                month_name = month_name_from_number(mn)
            except ValueError as e:
                print(str(e), file=sys.stderr)
                sys.exit(2)
            target_folders = find_target_folders(root, month_name)
            if not target_folders:
                print(f'No se encontraron carpetas con "{month_name}" bajo {root}. Ninguna acción realizada.')
                return
        else:
            # usuario presionó ENTER: no filtramos por mes
            target_folders = None
    else:
        # month provisto por CLI
        try:
            month_name = month_name_from_number(args.month)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            sys.exit(2)

        target_folders = find_target_folders(root, month_name)
        if not target_folders:
            print(f'No se encontraron carpetas con "{month_name}" bajo {root}. Ninguna acción realizada.')
            return

    files_by_ext = find_files_by_ext(root, args.recursive) if target_folders is None else {}
    # lista plana de todos los archivos encontrados (para mensajes y conteos generales)
    files_all = [p for fl in files_by_ext.values() for p in fl]

    # Si tenemos carpetas objetivo, procesarlas una por una y acumular los resultados
    if target_folders is not None:
        all_to_delete = []
        all_protected = []
        for folder in sorted(target_folders):
            print(f'Procesando carpeta objetivo: {folder}')
            td, prot = process_folder(folder, args.recursive)
            all_to_delete.extend(td)
            all_protected.extend(prot)

        to_delete = sorted(set(all_to_delete))
        protected_dirs = sorted(set(all_protected))

        if protected_dirs:
            print('Directorios protegidos encontrados dentro de las carpetas objetivo (no se borrará nada en ellos):')
            for d in protected_dirs:
                print(f'  - {d}')
    else:
        # Comportamiento original sobre `root`
        if not args.recursive:
            # Comportamiento: aplicar las reglas por cada extensión por separado
            total_count = len(files_all)
            if total_count == 0:
                print(f'No se encontraron archivos con las extensiones objetivo en la carpeta {root}.')
                to_delete = []
            else:
                print(f'Encontrados {total_count} archivos de tipos {list(files_by_ext.keys())} en la carpeta {root}.')

            to_keep = set()
            for ext, flist in files_by_ext.items():
                if len(flist) <= 3:
                    # No aplicar borrado para este tipo
                    print(f'  - {ext}: {len(flist)} archivo(s) (<=3) — no se aplicará la regla de borrado para este tipo.')
                    for p in flist:
                        to_keep.add(p)
                    continue

                groups = group_by_month(flist)
                total_files, months = summarize(groups)
                print(f'  - {ext}: {total_files} archivos en {months} meses')

                for key, flist_month in groups.items():
                    keep = choose_keepers(flist_month)
                    to_keep.update(keep)

            all_files = set(files_all)
            to_delete = sorted(list(all_files - to_keep))
        else:
            td, protected_dirs = process_folder(root, True)
            to_delete = td

    if not to_delete:
        print('No hay archivos .nb3 para eliminar según la regla.')
        print('Se procederá al paso de archivado si el usuario lo solicita.')

    print('\n=== Archivos que se eliminarían ({count}) ==='.format(count=len(to_delete)))
    for p in to_delete:
        d = file_date(p)
        print(f'{p}  (fecha: {d.isoformat()})')

    if args.dry_run:
        print('\nModo dry-run: no se eliminará nada.')
    # continuar para mostrar la intención de archivado incluso si no se pasó --archive
    # función de compresión (prefiere RAR si hay `rar` en PATH, si no usa ZIP)
    def compress_folder_rar_or_zip(folder: Path, dest_parent: Path, prefer_rar: bool = True) -> Path:
        # ruta del script que queremos excluir del archivo
        script_path = Path(__file__).resolve()
        script_name = script_path.name

        rar_exe = shutil.which('rar')
        # si no está en PATH, buscar en rutas típicas de WinRAR en Windows
        if not rar_exe and os.name == 'nt':
            possible = [
                os.path.join(os.environ.get('ProgramFiles', 'C:\\Program Files'), 'WinRAR', 'rar.exe'),
                os.path.join(os.environ.get('ProgramFiles(x86)', 'C:\\Program Files (x86)'), 'WinRAR', 'rar.exe'),
            ]
            for p in possible:
                if os.path.exists(p):
                    rar_exe = p
                    break

        if prefer_rar and rar_exe:
            dest = dest_parent / f"{folder.name}.rar"
            # Ejecutar rar desde la carpeta padre y añadir la carpeta por nombre para evitar rutas absolutas
            # si existe, eliminar para sobrescribir
            try:
                if dest.exists():
                    dest.unlink()
            except Exception:
                pass
            # excluir el script del archivado (patrón relativo "FolderName/script_name")
            excl_pattern = str(Path(folder.name) / script_name)
            # Preparar comando RAR; si se pasó --rar-password, usarlo
            cmd = [rar_exe, 'a', '-r']
            if getattr(args, 'rar_password', None):
                # usar -pPassword (sin espacio) y -y para respuestas afirmativas
                cmd.append(f"-p{args.rar_password}")
                cmd.append('-y')
            cmd.extend([str(dest), folder.name, f'-x{excl_pattern}'])
            subprocess.check_call(cmd, cwd=str(folder.parent))
            return dest

        dest = dest_parent / f"{folder.name}.zip"
        # En el ZIP, añadir la carpeta como raíz (folder.name/...) para evitar rutas absolutas
        with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            for p in folder.rglob('*'):
                try:
                    if not p.is_file():
                        continue
                    # excluir el propio script
                    try:
                        if p.resolve() == script_path:
                            continue
                    except Exception:
                        pass
                    arc = Path(folder.name) / p.relative_to(folder)
                    zf.write(p, arcname=str(arc))
                except Exception:
                    pass
        return dest

    # Confirmación y borrado (si hay archivos y no es dry-run)
    if to_delete:
        if not args.yes:
            resp = input('\n¿Desea eliminar estos archivos? [y/N]: ').strip().lower()
            if resp != 'y':
                print('Operación cancelada por el usuario (borrado).')
        if not args.dry_run:
            # proceder a borrar
            deleted = 0
            errors = []
            for p in to_delete:
                try:
                    p.unlink()
                    deleted += 1
                except Exception as e:
                    errors.append((p, str(e)))

            print(f'\nEliminados: {deleted}. Errores: {len(errors)}')
            if errors:
                print('Errores:')
                for p, e in errors:
                    print(f' - {p}: {e}')
        else:
            print('\nDry-run activo: no se eliminó ningún archivo.')

    # Después del borrado: opción de archivado
    # Si el usuario indicó carpetas objetivo por mes (target_folders), queremos
    # crear un archivo por cada carpeta de mes procesada y guardarlo en su carpeta padre.
    # Si no hay carpetas objetivo, mantenemos el comportamiento previo (archivar la
    # carpeta donde está este script).
    if target_folders is not None:
        folders_to_archive = sorted(target_folders)
    else:
        script_folder = Path(__file__).resolve().parent
        folders_to_archive = [script_folder]

    # Si dry-run, mostrar lo que se crearía y terminar
    if args.dry_run:
        rar_exe = shutil.which('rar')
        if not rar_exe and os.name == 'nt':
            possible = [
                os.path.join(os.environ.get('ProgramFiles', 'C:\\Program Files'), 'WinRAR', 'rar.exe'),
                os.path.join(os.environ.get('ProgramFiles(x86)', 'C:\\Program Files (x86)'), 'WinRAR', 'rar.exe'),
            ]
            for p in possible:
                if os.path.exists(p):
                    rar_exe = p
                    break
        ext = 'rar' if rar_exe else 'zip'
        print('\n[dry-run] Si procede, se crearían archivos de archivado:')
        for f in folders_to_archive:
            parent = f.parent
            print(f"  - {parent / (f.name + '.' + ext)}  (archivo de '{f}' guardado en '{parent}')")
        return

    # En ejecución real: decidir si se crea archivo(s)
    do_archive = args.archive
    if not do_archive and not args.yes:
        if len(folders_to_archive) == 1:
            single = folders_to_archive[0]
            resp = input(f"\n¿Desea crear el archivo de archivado de la carpeta '{single}'? [y/N]: ").strip().lower()
            do_archive = (resp == 'y')
        else:
            print('\nSe procesaron las siguientes carpetas objetivo para archivado:')
            for f in folders_to_archive:
                print(f'  - {f}')
            resp = input('\n¿Desea crear archivos de archivado para estas carpetas? [y/N]: ').strip().lower()
            do_archive = (resp == 'y')

    if do_archive:
        any_errors = False
        for folder in folders_to_archive:
            try:
                dest_parent = folder.parent
                # Determinar nombres posibles de archivo
                rar_path = dest_parent / f"{folder.name}.rar"
                zip_path = dest_parent / f"{folder.name}.zip"

                # Si existe ya alguno, preguntar si se desea recomprimir (a menos que --yes)
                existing = None
                if rar_path.exists():
                    existing = rar_path
                elif zip_path.exists():
                    existing = zip_path

                recompress = True
                if existing:
                    if args.dry_run:
                        print(f"[dry-run] Archivo existente encontrado, se saltaría o preguntaría: {existing}")
                        recompress = False
                    elif not args.yes:
                        resp = input(f"Ya existe el archivo '{existing.name}'. ¿Desea volver a comprprimir? [y/N]: ").strip().lower()
                        recompress = (resp == 'y')
                    else:
                        # --yes fuerza recompresión
                        recompress = True

                if not recompress:
                    print(f"Omitiendo recompresión de '{folder}' (archivo existente: {existing})")
                    continue

                # Si llegamos aquí y existía un archivo y se decidió recomprimir, eliminar el existente antes
                if existing and recompress:
                    try:
                        existing.unlink()
                        print(f"Archivo existente eliminado: {existing}")
                    except Exception as e:
                        print(f"No se pudo eliminar el archivo existente {existing}: {e}")

                final_archive = compress_folder_rar_or_zip(folder, dest_parent)
                print(f"Archivado: {final_archive}")
            except subprocess.CalledProcessError as e:
                any_errors = True
                print(f"Error ejecutando 'rar' al archivar '{folder}': {e}")
            except Exception as e:
                any_errors = True
                print(f"Error al crear el archivo de archivado para '{folder}': {e}")
        if not any_errors:
            print('Archivado completado.')
    else:
        print('Archivado no solicitado.')


if __name__ == '__main__':
    main()
