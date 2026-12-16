"""
Operaciones de sistema con el eje `donde`, ramificando por el SO del lugar
(windows vs unix). La misma tool produce el comando correcto según `lugar.so`,
así quien la usa no piensa en taskkill vs pkill ni en sc vs systemctl.

Todo corre vía el transporte del lugar (subprocess local o SSH remoto).
"""

from __future__ import annotations

from .config import Lugar
from . import transporte as T


# --- Procesos ---------------------------------------------------------------

def procesos(lugar: Lugar, filtro: str = "") -> T.Resultado:
    """Lista procesos. Opcionalmente filtra por nombre/patrón."""
    if lugar.es_windows:
        cmd = "tasklist"
        if filtro:
            cmd += f' | findstr /I "{filtro}"'
    else:
        cmd = "ps aux"
        if filtro:
            cmd += f" | grep -i {_q(filtro)} | grep -v grep"
    return T.ejecutar(lugar, cmd)


def matar_proceso(lugar: Lugar, patron: str) -> T.Resultado:
    """Mata procesos cuyo nombre/línea coincide con 'patron'."""
    if lugar.es_windows:
        # Por nombre de imagen (ej. "node.exe"); /F fuerza, /T incluye hijos.
        cmd = f'taskkill /F /T /IM "{patron}"'
    else:
        cmd = f"pkill -f {_q(patron)}"
    return T.ejecutar(lugar, cmd)


# --- Servicios --------------------------------------------------------------

_ACCIONES = {"status", "start", "stop", "restart"}


def servicio(lugar: Lugar, accion: str, nombre: str) -> T.Resultado:
    """Controla un servicio: status | start | stop | restart."""
    accion = accion.lower()
    if accion not in _ACCIONES:
        return T.Resultado(2, "", f"acción inválida: {accion}. Usar: {', '.join(sorted(_ACCIONES))}")
    if lugar.es_windows:
        if accion == "restart":
            r1 = T.ejecutar(lugar, f'sc stop "{nombre}"')
            r2 = T.ejecutar(lugar, f'sc start "{nombre}"')
            salida = (r1.salida + "\n" + r2.salida).strip()
            return T.Resultado(r2.codigo, salida, (r1.error + r2.error).strip())
        mapa = {"status": "query", "start": "start", "stop": "stop"}
        cmd = f'sc {mapa[accion]} "{nombre}"'
    else:
        cmd = f"systemctl {accion} {_q(nombre)}"
    return T.ejecutar(lugar, cmd)


# --- Helpers ----------------------------------------------------------------

_q = T.comillas  # comilla POSIX: origen único en transporte.comillas


# --- Limpieza de .witral ------------------------------------------------------

def _peso_y_fecha(ruta) -> tuple[int, float]:
    """(bytes, modificación más reciente) de un archivo o de un árbol entero."""
    try:
        if ruta.is_file():
            st = ruta.stat()
            return st.st_size, st.st_mtime
        peso, fecha = 0, ruta.stat().st_mtime
        for p in ruta.rglob("*"):
            try:
                st = p.stat()
            except OSError:
                continue
            if p.is_file():
                peso += st.st_size
            fecha = max(fecha, st.st_mtime)
        return peso, fecha
    except OSError:
        return 0, float("inf")       # ilegible: se trata como reciente, no se borra


def _mb(n: int) -> str:
    return f"{n / 1048576:.1f} MB"


def candidatos_limpieza(base, limite: float) -> dict[str, list[tuple]]:
    """
    Qué se borraría bajo 'base' (.witral de un lugar): {carpeta: [(ruta, bytes)]}.
    Lógica pura sobre el disco, sin borrar nada (la cubren las pruebas).

    - jobs: una carpeta por trabajo; se salta la que no tiene 'codigo', porque
      ese trabajo puede seguir corriendo.
    - tmp: cada elemento del primer nivel, entero.
    'bak' queda afuera: ya tiene su propia rotación (12 por archivo, 30 días).
    'papelera' también: para eso está vaciar_papelera.
    """
    hallado: dict[str, list[tuple]] = {"jobs": [], "tmp": []}
    jobs = base / "jobs"
    if jobs.is_dir():
        for d in jobs.iterdir():
            if d.is_dir() and (d / "codigo").exists():
                peso, fecha = _peso_y_fecha(d)
                if fecha < limite:
                    hallado["jobs"].append((d, peso))
    tmp = base / "tmp"
    if tmp.is_dir():
        for p in tmp.iterdir():
            peso, fecha = _peso_y_fecha(p)
            if fecha < limite:
                hallado["tmp"].append((p, peso))
    return hallado


def limpiar_witral(lugar: Lugar, dias: int = 30, confirmado: bool = False) -> str:
    import shutil
    import time
    from pathlib import Path

    if not lugar.es_local:
        return (f"error: limpiar_witral corre solo en lugares locales; "
                f"'{lugar.nombre}' es remoto.")
    dias = max(1, int(dias))
    base = Path(lugar.raiz) / ".witral"
    if not base.is_dir():
        return f"No hay carpeta .witral en {lugar.nombre}: nada que limpiar."
    hallado = candidatos_limpieza(base, time.time() - dias * 86400)

    partes, total_n, total_b, fallos = [], 0, 0, []
    for carpeta, items in hallado.items():
        peso = sum(b for _p, b in items)
        total_n += len(items)
        total_b += peso
        partes.append(f"{carpeta}: {len(items)} elemento(s), {_mb(peso)}")
        for p, b in sorted(items, key=lambda x: x[1], reverse=True)[:5]:
            partes.append(f"    {_mb(b):>10}  {p.relative_to(base)}")
        if confirmado:
            for p, _b in items:
                try:
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
                except OSError as e:
                    fallos.append(f"{p.relative_to(base)}: {e}")
    cabeza = (f"{'BORRADO' if confirmado else 'ENSAYO (no se borró nada)'} en "
              f"{base}: lo que lleva más de {dias} día(s) sin modificarse.\n"
              f"Total: {total_n} elemento(s), {_mb(total_b)}.")
    cuerpo = "\n".join(partes)
    pie = ""
    if fallos:
        pie = "\nNo se pudo borrar:\n  " + "\n  ".join(fallos[:10])
    elif not confirmado and total_n:
        pie = ("\nPara borrar: limpiar_witral(dias=" + str(dias) + ", donde=\""
               + lugar.nombre + "\", confirmado=True). Es definitivo.")
    return f"{cabeza}\n{cuerpo}{pie}"
