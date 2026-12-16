"""
Pruebas de la ronda 23: `bajar_youtube`.

Lógica pura: qué URL se acepta, cómo se arman los argumentos de yt-dlp por
formato, cómo se escapa una línea que va a un .cmd, y las validaciones previas
a lanzar. NO descarga nada ni necesita red: ninguna prueba llega a lanzar el
trabajo.

Correr:  .venv\\Scripts\\python.exe pruebas_ronda23.py
"""

import sys
import tempfile

sys.path.insert(0, ".")

from witral import descargas as D        # noqa: E402
from witral.config import Lugar          # noqa: E402


fallos = []


def ok(cond, etiqueta):
    if cond:
        print(f"  OK   {etiqueta}")
    else:
        print(f"  FALL {etiqueta}")
        fallos.append(etiqueta)


def par(args, clave):
    """Valor que sigue a 'clave' en la lista de argumentos, o None."""
    return args[args.index(clave) + 1] if clave in args else None


URL = "https://www.youtube.com/watch?v=abc123XYZ_-"

print("\n--- qué URL es de YouTube ---")
for u in [
    URL,
    "https://youtu.be/abc123XYZ_-",
    "https://music.youtube.com/watch?v=abc&list=PLx",
    "http://m.youtube.com/watch?v=abc",
    "https://www.youtube-nocookie.com/embed/abc",
]:
    ok(D._es_youtube(u), f"sí: {u}")
for u in [
    "",
    "youtube.com/watch?v=abc",                 # sin esquema
    "ftp://youtube.com/watch?v=abc",
    "https://vimeo.com/123",
    "https://youtube.com.malo.net/watch?v=abc",  # youtube.com como subdominio ajeno
    "https://noyoutube.com/watch?v=abc",
    "file:///C:/Windows/win.ini",
]:
    ok(not D._es_youtube(u), f"no: {u!r}")

print("\n--- argumentos comunes ---")
a = D.argumentos(URL, "original", r"D:\ref", "")
ok("--no-playlist" in a, "una lista no se baja entera")
ok(a[-1] == URL, "la URL va al final")
ok(par(a, "-P") == r"D:\ref", "destino con -P")
ok(par(a, "--print") == "after_move:LISTO %(filepath)s", "marca LISTO con la ruta final")
ok("--ffmpeg-location" not in a, "sin ffmpeg no se pasa --ffmpeg-location")
ok(not any(x.startswith("temp:") for x in a), "sin 'temporal' no hay carpeta de intermedios")
a2 = D.argumentos(URL, "mp3", r"D:\ref", "ff", temporal=r"D:\t\bajar-1")
ok(r"temp:D:\t\bajar-1" in a2, "intermedios en carpeta propia del trabajo")
ok(par(a2, "-P") == r"D:\ref", "el destino final no cambia")
ok("--js-runtimes" not in a2, "sin deno no se pasa --js-runtimes")
a3 = D.argumentos(URL, "mp3", r"D:\ref", "ff", deno=r"C:\d\deno.exe")
ok(par(a3, "--js-runtimes") == r"deno:C:\d\deno.exe", "deno con su ruta")

print("\n--- cada trabajo recibe una carpeta de intermedios distinta ---")
_tmp_raiz = tempfile.mkdtemp(prefix="witral_r23_tmp_")
_lg = Lugar(nombre="prueba", es_local=True, raiz=_tmp_raiz, so="windows")
_c1, _c2 = D._carpeta_temporal(_lg), D._carpeta_temporal(_lg)
ok(_c1 != _c2, "dos llamadas, dos carpetas")
_c1.mkdir(parents=True)
(_c2).mkdir(parents=True)
(_c2 / "a.part").write_text("x")
D._carpeta_temporal(_lg)
ok(not _c1.exists(), "la carpeta vacía de un trabajo anterior se borra")
ok(_c2.exists(), "una carpeta con intermedios NO se borra")

print("\n--- original: no recomprime ---")
ok("-x" not in a, "sin ffmpeg: no se extrae (queda el contenedor)")
ok("--audio-format" not in a, "sin ffmpeg: sin conversión")
a = D.argumentos(URL, "original", r"D:\ref", r"C:\ff\ffmpeg.exe")
ok("-x" in a and "--audio-format" not in a, "con ffmpeg: -x sin formato (copia el códec)")
ok(par(a, "--ffmpeg-location") == r"C:\ff\ffmpeg.exe", "se pasa la ruta de ffmpeg")
ok(par(a, "-f") == "bestaudio/best", "mejor audio")

print("\n--- mp3 y wav ---")
a = D.argumentos(URL, "mp3", "d", "ff")
ok(par(a, "--audio-format") == "mp3", "mp3: formato")
ok(par(a, "--audio-quality") == "320K", "mp3: 320 kbps por defecto")
a = D.argumentos(URL, "mp3", "d", "ff", calidad=192)
ok(par(a, "--audio-quality") == "192K", "mp3: calidad pedida")
a = D.argumentos(URL, "wav", "d", "ff")
ok(par(a, "--audio-format") == "wav", "wav: formato")
ok("--audio-quality" not in a, "wav: sin bitrate")

print("\n--- mp4 ---")
a = D.argumentos(URL, "mp4", "d", "ff")
ok(par(a, "-f") == "bv*+ba/b", "mp4 sin tope: mejor resolución")
ok(par(a, "--merge-output-format") == "mp4", "mp4: contenedor")
ok(par(a, "-S").startswith("res,"), "mp4: la resolución manda sobre el códec")
ok("-x" not in a, "mp4: no extrae audio")
a = D.argumentos(URL, "mp4", "d", "ff", resolucion=720)
ok(par(a, "-f") == "bv*[height<=720]+ba/b[height<=720]", "mp4 con tope de alto")

print("\n--- línea para un .cmd ---")
ok(D._arg_cmd("a&b") == '"a&b"', "& queda entre comillas (no corta la línea)")
ok(D._arg_cmd("%(title)s") == '"%%(title)s"', "% duplicado (un .cmd lo expande)")
ok(D._arg_cmd("sin espacios") == '"sin espacios"', "siempre entre comillas")

print("\n--- validaciones antes de lanzar (no lanzan nada) ---")
tmp = tempfile.mkdtemp(prefix="witral_r23_")
local = Lugar(nombre="prueba", es_local=True, raiz=tmp, so="windows")
remoto = Lugar(nombre="lejos", es_local=False, raiz="/srv", so="unix")


def err(lugar, *args, **kw):
    return D.bajar_youtube(lugar, *args, **kw)


ok(err(local, URL, "flac").startswith("error: formato"), "formato desconocido")
ok("solo en lugares locales" in err(remoto, URL), "lugar remoto")
ok("no es de YouTube" in err(local, "https://vimeo.com/1"), "URL ajena")
ok("comillas" in err(local, URL + '"x'), "URL con comillas dobles")
ok("solo a formato=\"mp3\"" in err(local, URL, "wav", calidad=192), "calidad fuera de mp3")
ok("solo a formato=\"mp4\"" in err(local, URL, "mp3", resolucion=720), "resolución fuera de mp4")
ok("entre 32 y 320" in err(local, URL, "mp3", calidad=999), "calidad fuera de rango")
ok("entre 144 y 4320" in err(local, URL, "mp4", resolucion=10), "resolución fuera de rango")

# Sin ffmpeg, los formatos que convierten se niegan antes de lanzar.
real = D.buscar_ffmpeg
D.buscar_ffmpeg = lambda: ""
try:
    for f in ("mp3", "wav", "mp4"):
        ok("necesita ffmpeg" in err(local, URL, f), f"{f} sin ffmpeg")
finally:
    D.buscar_ffmpeg = real

print()
if fallos:
    print(f"FALLARON {len(fallos)}:")
    for f in fallos:
        print("  -", f)
    sys.exit(1)
print("TODO OK")
