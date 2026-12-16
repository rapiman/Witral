"""
Prueba CON RED de `bajar_youtube` (ronda 24). Opcional.

Las pruebas sin red comprueban qué argumentos arma Witral, no que yt-dlp los
siga aceptando ni que el sitio siga entregando: una actualización de yt-dlp o
un cambio de YouTube rompen la tool sin que esas pruebas lo noten. Esta baja de
verdad un video público de 19 segundos y mira el resultado.

Cubre: formato original, un fragmento en mp3, el índice y el tope de duración.
Tarda cerca de un minuto. Deja todo en una carpeta temporal y la borra.

Correr:  .venv\\Scripts\\python.exe pruebas_ronda24_red.py
"""

import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, ".")

from witral import descargas as D        # noqa: E402
from witral import trabajos as TR        # noqa: E402
from witral.config import Lugar          # noqa: E402

URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"   # 19 s, el primer video del sitio

fallos = []


def ok(cond, etiqueta):
    if cond:
        print(f"  OK   {etiqueta}")
    else:
        print(f"  FALL {etiqueta}")
        fallos.append(etiqueta)


def correr(lugar, **kw):
    """Lanza la descarga y espera a que el trabajo termine. Devuelve
    (código, out.log, err.log)."""
    r = D.bajar_youtube(lugar, URL, **kw)
    m = re.search(r"id (\S+) en", r)
    if not m:
        print("   ", r)
        return None, "", ""
    base = Path(lugar.raiz) / ".witral" / "jobs" / m.group(1)
    limite = time.time() + 180
    while time.time() < limite and not (base / "codigo").exists():
        time.sleep(1)

    def leer(nombre):
        f = base / nombre
        return f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""

    return leer("codigo").strip(), leer("out.log"), leer("err.log")


raiz = Path(tempfile.mkdtemp(prefix="witral_r24_red_"))
lugar = Lugar(nombre="prueba", es_local=True, raiz=str(raiz),
              so="windows" if sys.platform == "win32" else "unix")
ref = raiz / "referencias"

try:
    if not D.buscar_ffmpeg():
        print("Sin ffmpeg en esta máquina: esta prueba lo necesita. Se omite.")
        sys.exit(0)

    print("\n--- original, video entero ---")
    cod, out, err = correr(lugar)
    ok(cod == "0", f"termina con código 0 (dio {cod})")
    listo = re.search(r"^LISTO (.+)$", out, re.M)
    ok(bool(listo), "deja la línea LISTO con la ruta")
    if listo:
        archivo = Path(listo.group(1).strip())
        ok(archivo.is_file() and archivo.stat().st_size > 50_000, "el archivo existe y pesa")
        ok(archivo.suffix in (".opus", ".m4a"), f"audio sin recomprimir ({archivo.suffix})")
    ok("WARNING" not in err, "sin avisos de yt-dlp"
       + ("" if "WARNING" not in err else f": {err.strip()[:200]}"))

    print("\n--- fragmento en mp3 ---")
    cod, out, err = correr(lugar, formato="mp3", desde="5", hasta="10")
    ok(cod == "0", f"termina con código 0 (dio {cod})")
    listo = re.search(r"^LISTO (.+)$", out, re.M)
    ok(bool(listo) and "(0m05s-0m10s)" in listo.group(1), "el nombre lleva el tramo")
    if listo:
        # 5 s a 320 kbps son ~200 KB. Con el corte mal hecho salían 10 s (~400 KB).
        peso = Path(listo.group(1).strip()).stat().st_size
        ok(150_000 < peso < 300_000, f"pesa como 5 segundos, ni más ni menos ({peso} bytes)")

    print("\n--- índice ---")
    indice = ref / D.INDICE
    lineas = indice.read_text(encoding="utf-8").splitlines() if indice.exists() else []
    ok(len(lineas) == 3, f"encabezado + una línea por descarga (hay {len(lineas)})")
    if len(lineas) == 3:
        campos = lineas[2].split("\t")
        ok(len(campos) == len(D._COLUMNAS), "una columna por campo")
        ok(campos[4] == "0m05s-0m10s", "el tramo quedó anotado")
        ok("jNQXAC9IVRw" in campos[5], "el enlace quedó anotado")

    print("\n--- tope de duración ---")
    # Tope de 0 no es tope; para probar el filtro sin un video largo, se arma
    # la línea a mano con un tope de 10 segundos sobre el mismo video.
    args = D.argumentos(URL, "original", str(ref), ffmpeg=D.buscar_ffmpeg(),
                        deno=D.buscar_deno(), temporal=str(D._carpeta_temporal(lugar)))
    i = len(args) - 1
    args[i:i] = ["--match-filters", "duration<=?10"]
    from witral import transporte as T   # noqa: E402
    jid = TR.lanzar(lugar, T.linea_de_comando(
        [sys.executable, "-X", "utf8", "-m", "yt_dlp"] + args, lugar.es_windows))
    base = raiz / ".witral" / "jobs" / jid
    limite = time.time() + 120
    while time.time() < limite and not (base / "codigo").exists():
        time.sleep(1)
    out = (base / "out.log").read_text(encoding="utf-8", errors="replace")
    ok("does not pass filter" in out, "un video sobre el tope no pasa el filtro")
    ok("LISTO" not in out, "y no se baja")
finally:
    shutil.rmtree(raiz, ignore_errors=True)

print()
if fallos:
    print(f"FALLARON {len(fallos)}:")
    for f in fallos:
        print("  -", f)
    sys.exit(1)
print("TODO OK")
