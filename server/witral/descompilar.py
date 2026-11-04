"""
Descompilar APK / JAR / AAR / DEX con jadx, como TRABAJO asíncrono.

Para leer cómo hace algo una app ajena (un launcher, un SDK cerrado) cuando no
hay documentación: firmas, tópicos, formatos de mensaje (ronda 21).

jadx vive FUERA del repo, en la carpeta de herramientas del lugar:
    <raiz>/.witral/herramientas/jadx/bin/jadx(.bat)
(`.witral/` no se versiona). Se puede apuntar a otra instalación con la
variable de entorno WITRAL_JADX (ruta al ejecutable). Requiere Java en el PATH.

Solo lugar LOCAL: el APK y el código resultante se leen después con
buscar_contenido / leer, que en local no tienen tope de transporte.
"""

from __future__ import annotations

import os
from pathlib import Path

from .config import Lugar
from .seguridad import normalizar
from . import trabajos as TR

EXTENSIONES = {".apk", ".jar", ".aar", ".dex", ".aab", ".xapk", ".apks"}

_COMO_INSTALAR = (
    "Instalarlo (una vez, desde la raíz del lugar), con run_async en PowerShell:\n"
    "  $d='.witral\\herramientas'; New-Item -ItemType Directory -Force $d | Out-Null;\n"
    "  Invoke-WebRequest -UseBasicParsing -OutFile \"$d\\jadx.zip\" "
    "-Uri 'https://github.com/skylot/jadx/releases/download/v1.5.1/jadx-1.5.1.zip';\n"
    "  Expand-Archive -Force \"$d\\jadx.zip\" \"$d\\jadx\"; Remove-Item \"$d\\jadx.zip\"\n"
    "O fijar WITRAL_JADX con la ruta a un jadx ya instalado."
)


def ruta_jadx(lugar: Lugar) -> Path | None:
    """El ejecutable de jadx a usar, o None si no está instalado."""
    env = os.environ.get("WITRAL_JADX", "").strip()
    if env:
        p = Path(env)
        return p if p.exists() else None
    nombre = "jadx.bat" if os.name == "nt" else "jadx"
    p = Path(lugar.raiz) / ".witral" / "herramientas" / "jadx" / "bin" / nombre
    return p if p.exists() else None


def _vacia(p: Path) -> bool:
    return not p.exists() or not any(p.iterdir())


def descompilar(lugar: Lugar, archivo: str, destino: str = "",
                recursos: bool = False, rehacer: bool = False) -> str:
    """
    Lanza jadx sobre 'archivo' y devuelve el id del trabajo. El código queda en
    '<destino>/sources'. Por defecto destino = _qa_out/<nombre>-src.

    Si el destino ya tiene contenido no se vuelve a descompilar (salvo
    rehacer=True): descompilar un APK grande toma minutos y el resultado no
    cambia mientras el archivo sea el mismo.
    """
    if not lugar.es_local:
        return ("error: descompilar solo corre en el lugar local (el código "
                "resultante se lee con buscar_contenido/leer).")
    jadx = ruta_jadx(lugar)
    if jadx is None:
        return "error: jadx no está instalado.\n" + _COMO_INSTALAR

    src = normalizar(lugar.raiz, archivo)
    if not src.is_file():
        return f"error: no existe el archivo {src}"
    if src.suffix.lower() not in EXTENSIONES:
        return (f"error: extensión '{src.suffix}' no soportada; "
                f"se acepta {', '.join(sorted(EXTENSIONES))}.")

    if destino:
        dst = normalizar(lugar.raiz, destino)
    else:
        dst = normalizar(lugar.raiz, f"_qa_out/{src.stem}-src")
    rel = os.path.relpath(dst, lugar.raiz)

    if not _vacia(dst) and not rehacer:
        return (f"Ya descompilado en {rel} (no se repite; rehacer=True para "
                f"forzar).\nBuscar con buscar_contenido(objetivo=\"{rel}\\sources\", "
                f"patron=..., incluir=\"*.java\").")

    log = dst.parent / f"{dst.name}.jadx.log"
    opciones = "" if recursos else "--no-res "
    # -j 4: hilos. --show-bad-code: deja el código de los métodos que jadx no
    # logra reconstruir, en vez de omitirlos (es justo lo que a veces importa).
    cmd = (f'"{jadx}" {opciones}--show-bad-code -j 4 -d "{dst}" "{src}" '
           f'> "{log}" 2>&1')
    jid = TR.lanzar(lugar, cmd)
    return (
        f"Descompilación lanzada como trabajo: id {jid}\n"
        f"  archivo: {os.path.relpath(src, lugar.raiz)}\n"
        f"  destino: {rel}\\sources   (log: {os.path.relpath(log, lugar.raiz)})\n"
        f"Seguirlo con run_esperar(id=\"{jid}\"); un APK de ~10 MB toma 1-2 min.\n"
        f"OJO: jadx termina con código 1 si alguna clase no se pudo reconstruir "
        f"('finished with errors, count: N' al final del log). Eso es normal: el "
        f"resto del código está bien.\n"
        f"Después: buscar_contenido(objetivo=\"{rel}\\sources\", patron=..., "
        f"incluir=\"*.java\") y leer(...)."
    )
