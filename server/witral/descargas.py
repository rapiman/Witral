"""
Descargas: bajar el audio o el video de un enlace (rondas 23 y 24).

Witral no descarga nada por sí mismo: arma la línea de yt-dlp y la lanza como
TRABAJO (trabajos.lanzar), porque un video largo pasa de largo el tope de una
llamada MCP. Mismo molde que audio.transcribir.

- yt-dlp sale del extra `descargas` del pyproject y corre con el python del
  venv de Witral (`python -m yt_dlp`).
- ffmpeg es un programa aparte. Sin él solo funciona formato="original" de un
  video entero; mp3, wav, mp4 y los fragmentos lo necesitan.
- deno, si está, se le pasa a yt-dlp como runtime de JavaScript.
- Solo en lugares locales: la descarga sale de esta máquina.
"""

from __future__ import annotations

import importlib.util
import os
import re
import secrets
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from .config import Lugar
from .seguridad import normalizar
from . import trabajos as TR
from . import transporte as T

FORMATOS = ("original", "mp3", "wav", "mp4")

# Carpeta por defecto, relativa a la raíz del lugar.
CARPETA = "referencias"

# Sitios aceptados. yt-dlp conoce cientos; la lista es corta a propósito: son
# los que sirven para referencias de música y los que se pueden sostener.
SITIOS = {
    "YouTube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "Bandcamp": ("bandcamp.com",),
    "SoundCloud": ("soundcloud.com",),
    "Vimeo": ("vimeo.com",),
}

# Marca que deja el trabajo en out.log con la ruta final: es lo que se espera
# con run_esperar(hasta_patron=...).
MARCA = "LISTO"

# Índice de lo bajado, dentro de la carpeta de destino: una línea por archivo.
INDICE = "referencias.tsv"
_COLUMNAS = ("fecha", "titulo", "canal", "duracion", "fragmento", "enlace", "archivo")

# Tope de duración por defecto (minutos). Un video de horas en wav son GB.
MAX_MINUTOS = 30
MAX_VIDEOS = 25


def sitio_de(url: str) -> str:
    """Nombre del sitio aceptado al que pertenece la URL, o "" si a ninguno."""
    try:
        u = urlparse(url)
    except ValueError:
        return ""
    if u.scheme not in ("http", "https") or not u.hostname:
        return ""
    host = u.hostname.lower()
    for nombre, hosts in SITIOS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return nombre
    return ""


def segundos(texto: str) -> int | None:
    """'80', '1:20' o '1:02:03' -> segundos. "" -> None. Mal escrito -> ValueError."""
    # str(): un cliente puede mandar 80 como número aunque el parámetro sea texto.
    texto = "" if texto is None else str(texto).strip()
    if not texto:
        return None
    if not re.fullmatch(r"\d+(:[0-5]?\d){0,2}", texto):
        raise ValueError(texto)
    total = 0
    for parte in texto.split(":"):
        total = total * 60 + int(parte)
    return total


def _marca_tiempo(seg: int) -> str:
    """Segundos -> '1m20s' / '1h02m03s', para el nombre del archivo."""
    h, resto = divmod(seg, 3600)
    m, s = divmod(resto, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


def _buscar_programa(nombre: str, patron_winget: str) -> str:
    """Ruta de un programa, o "" si no está. Mira el PATH al día (lo instalado
    después de arrancar el servidor también cuenta) y, por si el instalador no
    tocó el PATH, las carpetas donde winget deja los programas."""
    ruta = shutil.which(nombre, path=T.path_al_dia())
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


def _linea_indice(fragmento: str) -> str:
    """Plantilla de yt-dlp para UNA línea del índice (campos separados por tab)."""
    # La fecha la pone Witral al lanzar, en hora local: la de yt-dlp
    # (%(epoch)s) sale en UTC. Va sin % para no chocar con la plantilla.
    campos = [time.strftime("%Y-%m-%d %H:%M"), "%(title)s", "%(channel,uploader|)s",
              "%(duration_string|)s", fragmento, "%(webpage_url)s", "%(filepath)s"]
    return "\t".join(campos)


def argumentos(url: str, formato: str, destino: str, *, ffmpeg: str = "",
               deno: str = "", temporal: str = "", calidad: int = 0,
               resolucion: int = 0, desde: int | None = None,
               hasta: int | None = None, max_minutos: int = 0,
               lista: bool = False, max_videos: int = MAX_VIDEOS,
               indice: str = "") -> list[str]:
    """Argumentos de yt-dlp. Lógica pura (la cubren las pruebas)."""
    fragmento = ""
    if desde is not None or hasta is not None:
        fragmento = (f"{_marca_tiempo(desde or 0)}-"
                     f"{_marca_tiempo(hasta) if hasta is not None else 'fin'}")
    # Nombre: título + id (el id evita que dos videos con el mismo título se
    # pisen); un fragmento lleva su tramo, para no pisar al video entero.
    nombre = "%(title)s [%(id)s]" + (f" ({fragmento})" if fragmento else "") + ".%(ext)s"
    if lista:
        nombre = "%(playlist_title,playlist_id|lista)s/" + nombre

    args = ["--yes-playlist", "--playlist-end", str(max_videos)] if lista else ["--no-playlist"]
    args += ["--windows-filenames", "--newline", "--progress-delta", "5",
             "--no-quiet", "--print", f"after_move:{MARCA} %(filepath)s",
             "-P", destino, "-o", nombre]
    if temporal:
        # Los archivos intermedios van a una carpeta PROPIA de este trabajo.
        # Sin esto, dos descargas simultáneas del mismo video (una en mp3 y
        # otra en wav) escriben el mismo intermedio y se lo corrompen entre sí.
        args += ["-P", f"temp:{temporal}"]
    if ffmpeg:
        args += ["--ffmpeg-location", ffmpeg]
    if deno:
        args += ["--js-runtimes", f"deno:{deno}"]
    if max_minutos:
        # El ? deja pasar los videos cuya duración no se conoce de antemano.
        args += ["--match-filters", f"duration<=?{max_minutos * 60}"]
    if fragmento and formato == "mp4":
        # Video: se baja solo el tramo. --force-keyframes-at-cuts recodifica
        # para que el corte caiga donde se pidió y no en el cuadro clave más
        # cercano.
        args += ["--download-sections",
                 f"*{desde or 0}-{hasta if hasta is not None else 'inf'}",
                 "--force-keyframes-at-cuts"]
    elif fragmento:
        # Audio: se baja ENTERO y se corta al convertir. Cortar en la descarga
        # (--download-sections) salió mal en las dos formas probadas: sin
        # forzar, un tramo de 5 s salió de 10 s; forzando, yt-dlp recomprime el
        # tramo a ~80 kbps ANTES de convertirlo. Así hay un solo paso, exacto.
        corte = ["-ss", str(desde or 0)]
        if hasta is not None:
            corte += ["-to", str(hasta)]
        args += ["--postprocessor-args", "ExtractAudio:" + " ".join(corte)]
    if indice:
        args += ["--print-to-file", f"after_move:{_linea_indice(fragmento)}", indice]
    if ffmpeg and formato != "wav":
        # Título, autor, fecha y enlace dentro del propio archivo. El wav no
        # tiene dónde guardarlos de forma que los programas los lean.
        args += ["--embed-metadata"]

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
        elif fragmento:
            # original + tramo: sale en opus. Si el sitio entrega opus (YouTube)
            # es una copia exacta del tramo; si entrega otra cosa, se convierte
            # una vez, a la mejor calidad. Sin pedir un formato, yt-dlp se
            # saltaría la conversión cuando no hace falta, y con ella el corte.
            args += ["-x", "--audio-format", "opus", "--audio-quality", "0"]
        elif ffmpeg:
            # original: -x sin formato NO recomprime; solo saca el audio de su
            # contenedor (webm -> .opus; el m4a queda m4a).
            args += ["-x"]
    return args + [url]


def _preparar_indice(destino: Path) -> Path:
    """Crea el índice con su encabezado si no existe. Las líneas las agrega
    yt-dlp al terminar cada archivo."""
    ruta = destino / INDICE
    if not ruta.exists():
        ruta.write_text("\t".join(_COLUMNAS) + "\n", encoding="utf-8")
    return ruta


def bajar_youtube(lugar: Lugar, url: str, formato: str = "original",
                  salida: str = "", calidad: int = 0, resolucion: int = 0,
                  desde: str = "", hasta: str = "",
                  max_minutos: int = MAX_MINUTOS, lista: bool = False,
                  max_videos: int = MAX_VIDEOS, indice: bool = True) -> str:
    url = (url or "").strip()
    formato = (formato or "original").strip().lower()
    if formato not in FORMATOS:
        return f"error: formato '{formato}' no existe. Opciones: {', '.join(FORMATOS)}."
    if not lugar.es_local:
        return (f"error: bajar_youtube corre solo en lugares locales; "
                f"'{lugar.nombre}' es remoto.")
    sitio = sitio_de(url)
    if not sitio:
        return (f"error: la URL no es de un sitio aceptado "
                f"({', '.join(SITIOS)}), o le falta http/https.")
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
    if max_minutos < 0:
        return "error: 'max_minutos' no puede ser negativo (0 = sin tope)."
    try:
        t_desde, t_hasta = segundos(desde), segundos(hasta)
    except ValueError as e:
        return (f"error: tiempo mal escrito: '{e}'. Se escribe en segundos (80) "
                f"o como 1:20 / 1:02:03.")
    hay_fragmento = t_desde is not None or t_hasta is not None
    if t_hasta is not None and t_hasta <= (t_desde or 0):
        return "error: 'hasta' tiene que ser mayor que 'desde'."
    if hay_fragmento and lista:
        return "error: 'desde'/'hasta' no se combinan con lista=True."
    if lista and not 1 <= max_videos <= 200:
        return "error: 'max_videos' va entre 1 y 200."
    tope = max_minutos
    if t_hasta is not None:
        # Con 'hasta' el tramo ya está acotado: el tope se le aplica al tramo y
        # no al video entero (sacar 30 s de un concierto de 2 horas es válido).
        if max_minutos and t_hasta - (t_desde or 0) > max_minutos * 60:
            return (f"error: el fragmento dura más que max_minutos={max_minutos}. "
                    f"Subir max_minutos (0 = sin tope) o acortar el tramo.")
        tope = 0
    if importlib.util.find_spec("yt_dlp") is None:
        return ("error: falta yt-dlp en el venv de Witral. Instalarlo desde "
                "server/ con: uv sync --extra descargas --inexact")
    ffmpeg = buscar_ffmpeg()
    if not ffmpeg and (formato != "original" or hay_fragmento):
        que = "un fragmento" if formato == "original" else f"formato=\"{formato}\""
        return (f"error: {que} necesita ffmpeg y no está en esta máquina (en "
                f"Windows: winget install Gyan.FFmpeg). Sin ffmpeg solo funciona "
                f"formato=\"original\" de un video entero.")

    destino = normalizar(lugar.raiz, salida or CARPETA)
    destino.mkdir(parents=True, exist_ok=True)
    args = argumentos(
        url, formato, str(destino), ffmpeg=ffmpeg, deno=buscar_deno(),
        temporal=str(_carpeta_temporal(lugar)), calidad=calidad,
        resolucion=resolucion, desde=t_desde, hasta=t_hasta, max_minutos=tope,
        lista=lista, max_videos=max_videos,
        indice=str(_preparar_indice(destino)) if indice else "")
    partes = [sys.executable, "-X", "utf8", "-m", "yt_dlp"] + args
    jid = TR.lanzar(lugar, T.linea_de_comando(partes, lugar.es_windows))

    detalle = [sitio, formato]
    if formato == "mp3":
        detalle.append(f"{calidad or 320} kbps")
    elif formato == "mp4":
        detalle.append(f"hasta {resolucion}p" if resolucion else "mejor resolución")
    if hay_fragmento:
        detalle.append(f"tramo {_marca_tiempo(t_desde or 0)}-"
                       f"{_marca_tiempo(t_hasta) if t_hasta is not None else 'fin'}")
    if lista:
        detalle.append(f"lista, hasta {max_videos} videos")
    if tope:
        detalle.append(f"tope {tope} min por video")

    if lista:
        seguir = (f"Seguirla con run_esperar(id=\"{jid}\", donde=\"{lugar.nombre}\") "
                  f"hasta que termine: sale una línea '{MARCA} <ruta>' por video.")
    else:
        seguir = (f"Seguirla con run_esperar(id=\"{jid}\", donde=\"{lugar.nombre}\", "
                  f"hasta_patron=\"^{MARCA} |ERROR|does not pass filter\"): la "
                  f"línea '{MARCA} <ruta>' trae el archivo final; 'does not pass "
                  f"filter' significa que el video supera el tope de duración.")
    extras = ""
    if indice:
        extras += f"\nÍndice: {destino / INDICE}"
    if not ffmpeg:
        extras += ("\nSin ffmpeg: el audio queda en el contenedor en que viene "
                   "(.webm o .m4a), sin extraer y sin metadatos.")
    return (f"Descarga lanzada: id {jid} en {lugar.nombre} ({', '.join(detalle)}).\n"
            f"{seguir}\nDestino: {destino}{extras}")
