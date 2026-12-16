"""
Descargas: bajar el audio o el video de un enlace de YouTube (ronda 23).

Witral no descarga nada por sí mismo: arma la línea de yt-dlp y la lanza como
TRABAJO (trabajos.lanzar), porque un video largo pasa de largo el tope de una
llamada MCP. Mismo molde que audio.transcribir.

- yt-dlp sale del extra `descargas` del pyproject y corre con el python del
  venv de Witral (`python -m yt_dlp`).
- ffmpeg es un programa aparte. Sin él solo funciona formato="original"; mp3,
  wav y mp4 lo necesitan (convertir, y unir video con audio).
- Solo en lugares locales: la descarga sale de esta máquina.
"""

from __future__ import annotations

import importlib.util
import os
import secrets
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

from .config import Lugar
from .seguridad import normalizar
from . import trabajos as TR
from . import transporte as T

FORMATOS = ("original", "mp3", "wav", "mp4")

# Carpeta por defecto, relativa a la raíz del lugar.
CARPETA = "referencias"

_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")

# Nombre del archivo: título + id del video. El id evita que dos videos con el
# mismo título se pisen.
_PLANTILLA = "%(title)s [%(id)s].%(ext)s"

# Marca que deja el trabajo en out.log con la ruta final: es lo que se espera
# con run_esperar(hasta_patron=...).
MARCA = "LISTO"


def _es_youtube(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    host = u.hostname.lower()
    return any(host == h or host.endswith("." + h) for h in _HOSTS)


def _buscar_programa(nombre: str, patron_winget: str) -> str:
    """Ruta de un programa, o "" si no está. Además del PATH mira dónde lo deja
    winget: un programa recién instalado no aparece en el PATH de un servidor
    que ya estaba corriendo. winget lo deja enlazado en Links o, si no pudo
    crear el enlace, solo dentro de Packages (y agrega esa carpeta al PATH)."""
    ruta = shutil.which(nombre)
    if ruta:
        return ruta
    base = os.environ.get("LOCALAPPDATA", "")
    if base:
        winget = Path(base) / "Microsoft" / "WinGet"
        cand = winget / "Links" / f"{nombre}.exe"
        if cand.is_file():
            return str(cand)
        halladas = sorted((winget / "Packages").glob(patron_winget))
        if halladas:
            return str(halladas[-1])
    return ""


def buscar_ffmpeg() -> str:
    return _buscar_programa("ffmpeg", "Gyan.FFmpeg*/*/bin/ffmpeg.exe")


def buscar_deno() -> str:
    """deno es el runtime de JavaScript que yt-dlp usa para YouTube. Sin él
    todavía baja, pero avisa que ese camino está en retirada y que pueden
    faltar formatos."""
    return _buscar_programa("deno", "DenoLand.Deno*/deno.exe")


def _carpeta_temporal(lugar: Lugar) -> Path:
    """Carpeta de intermedios para UN trabajo, bajo .witral/tmp del lugar. No
    se crea aquí (la crea yt-dlp). De paso borra las de trabajos anteriores que
    quedaron vacías: yt-dlp limpia sus intermedios pero deja la carpeta."""
    base = Path(lugar.raiz) / ".witral" / "tmp"
    if base.is_dir():
        for vieja in base.glob("bajar-*"):
            try:
                vieja.rmdir()          # solo borra si está vacía
            except OSError:
                pass
    return base / f"bajar-{secrets.token_hex(3)}"


def _arg_cmd(x: str) -> str:
    """Un argumento para un .cmd: SIEMPRE entre comillas dobles (un & suelto en
    la URL cortaría la línea en dos comandos) y con % duplicado (en un .cmd el
    % se expande aunque esté entre comillas)."""
    return '"' + x.replace("%", "%%") + '"'


def argumentos(url: str, formato: str, destino: str, ffmpeg: str,
               calidad: int = 0, resolucion: int = 0,
               temporal: str = "", deno: str = "") -> list[str]:
    """Argumentos de yt-dlp para un formato. Lógica pura (la cubren las pruebas)."""
    args = ["--no-playlist", "--windows-filenames", "--newline",
            "--progress-delta", "5", "--no-quiet",
            "--print", f"after_move:{MARCA} %(filepath)s",
            "-P", destino, "-o", _PLANTILLA]
    if temporal:
        # Los archivos intermedios van a una carpeta PROPIA de este trabajo.
        # Sin esto, dos descargas simultáneas del mismo video (una en mp3 y
        # otra en wav) escriben el mismo intermedio y se lo corrompen entre sí.
        args += ["-P", f"temp:{temporal}"]
    if ffmpeg:
        args += ["--ffmpeg-location", ffmpeg]
    if deno:
        args += ["--js-runtimes", f"deno:{deno}"]
    if formato == "mp4":
        tope = f"[height<={resolucion}]" if resolucion else ""
        # Mejor resolución primero; a igual resolución, h264 + aac, que es lo
        # que abre cualquier editor. Sobre 1080p YouTube solo ofrece VP9/AV1.
        args += ["-f", f"bv*{tope}+ba/b{tope}",
                 "-S", "res,vcodec:h264,acodec:m4a",
                 "--merge-output-format", "mp4"]
    else:
        args += ["-f", "bestaudio/best"]
        if formato == "mp3":
            args += ["-x", "--audio-format", "mp3",
                     "--audio-quality", f"{calidad or 320}K"]
        elif formato == "wav":
            args += ["-x", "--audio-format", "wav"]
        elif ffmpeg:
            # original: -x sin formato NO recomprime; solo saca el audio de su
            # contenedor (webm -> .opus; el m4a queda m4a).
            args += ["-x"]
    return args + [url]


def bajar_youtube(lugar: Lugar, url: str, formato: str = "original",
                  salida: str = "", calidad: int = 0, resolucion: int = 0) -> str:
    url = (url or "").strip()
    formato = (formato or "original").strip().lower()
    if formato not in FORMATOS:
        return f"error: formato '{formato}' no existe. Opciones: {', '.join(FORMATOS)}."
    if not lugar.es_local:
        return (f"error: bajar_youtube corre solo en lugares locales; "
                f"'{lugar.nombre}' es remoto.")
    if not _es_youtube(url):
        return ("error: la URL no es de YouTube (se esperaba youtube.com o "
                "youtu.be, con http/https).")
    if '"' in url:
        return "error: la URL no puede llevar comillas dobles."
    if calidad and formato != "mp3":
        return "error: 'calidad' (kbps) aplica solo a formato=\"mp3\"."
    if resolucion and formato != "mp4":
        return "error: 'resolucion' (alto en píxeles) aplica solo a formato=\"mp4\"."
    if calidad and not 32 <= calidad <= 320:
        return "error: 'calidad' va entre 32 y 320 (kbps)."
    if resolucion and not 144 <= resolucion <= 4320:
        return "error: 'resolucion' va entre 144 y 4320 (alto en píxeles)."
    if importlib.util.find_spec("yt_dlp") is None:
        return ("error: falta yt-dlp en el venv de Witral. Instalarlo desde "
                "server/ con: uv sync --extra descargas --inexact")
    ffmpeg = buscar_ffmpeg()
    if not ffmpeg and formato != "original":
        return (f"error: formato=\"{formato}\" necesita ffmpeg y no está en esta "
                f"máquina (en Windows: winget install Gyan.FFmpeg). Sin ffmpeg "
                f"solo funciona formato=\"original\".")

    destino = normalizar(lugar.raiz, salida or CARPETA)
    destino.mkdir(parents=True, exist_ok=True)
    args = argumentos(url, formato, str(destino), ffmpeg, calidad, resolucion,
                      str(_carpeta_temporal(lugar)), buscar_deno())
    partes = [sys.executable, "-X", "utf8", "-m", "yt_dlp"] + args
    if lugar.es_windows:
        cmd = " ".join(_arg_cmd(x) for x in partes)
    else:
        cmd = " ".join(T.comillas(x) for x in partes)

    jid = TR.lanzar(lugar, cmd)
    detalle = formato
    if formato == "mp3":
        detalle += f" {calidad or 320} kbps"
    elif formato == "mp4":
        detalle += f" hasta {resolucion}p" if resolucion else " mejor resolución"
    aviso = ("" if ffmpeg else
             "\nSin ffmpeg: el audio queda en el contenedor en que viene "
             "(.webm o .m4a), sin extraer.")
    return (f"Descarga lanzada: id {jid} en {lugar.nombre} ({detalle}).\n"
            f"Seguirla con run_esperar(id=\"{jid}\", donde=\"{lugar.nombre}\", "
            f"hasta_patron=\"^{MARCA} |ERROR\"): la línea '{MARCA} <ruta>' trae "
            f"el archivo final.\n"
            f"Destino: {destino}{aviso}")
