"""
Pruebas de la ronda 24.

1) `bajar_youtube` ampliada: otros sitios, fragmentos, tope de duración,
   listas, índice y metadatos.
2) Base de Witral: comillado para .cmd en un solo lugar, PATH al día,
   `witral.probar` y `limpiar_witral`.

Lógica pura y disco temporal. NO usa la red ni lanza trabajos.

Correr:  .venv\\Scripts\\python.exe pruebas_ronda24.py
"""

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, ".")

from witral import audio as AU           # noqa: E402
from witral import descargas as D        # noqa: E402
from witral import probar as P           # noqa: E402
from witral import sistema as SI         # noqa: E402
from witral import trabajos as TR        # noqa: E402
from witral import transporte as T       # noqa: E402
from witral.config import Lugar          # noqa: E402


fallos = []


def ok(cond, etiqueta):
    if cond:
        print(f"  OK   {etiqueta}")
    else:
        print(f"  FALL {etiqueta}")
        fallos.append(etiqueta)


def par(args, clave):
    return args[args.index(clave) + 1] if clave in args else None


URL = "https://www.youtube.com/watch?v=abc123XYZ_-"

print("\n--- otros sitios ---")
for u, sitio in [
    ("https://artista.bandcamp.com/track/un-tema", "Bandcamp"),
    ("https://soundcloud.com/artista/un-tema", "SoundCloud"),
    ("https://vimeo.com/123456", "Vimeo"),
    ("https://player.vimeo.com/video/123456", "Vimeo"),
    (URL, "YouTube"),
]:
    ok(D.sitio_de(u) == sitio, f"{sitio}: {u}")
ok(D.sitio_de("https://bandcamp.com.malo.net/x") == "", "bandcamp.com como subdominio ajeno: no")

print("\n--- tiempos ---")
ok(D.segundos("") is None, "vacío -> sin tiempo")
ok(D.segundos("80") == 80, "segundos")
ok(D.segundos("1:20") == 80, "m:ss")
ok(D.segundos("1:02:03") == 3723, "h:mm:ss")
for malo in ("1:60", "abc", "-5", "1:2:3:4", "1.5"):
    try:
        D.segundos(malo)
        ok(False, f"'{malo}' debería ser inválido")
    except ValueError:
        ok(True, f"'{malo}' es inválido")

print("\n--- fragmento ---")
a = D.argumentos(URL, "mp3", "d", ffmpeg="ff", desde=80, hasta=125)
ok(par(a, "--postprocessor-args") == "ExtractAudio:-ss 80 -to 125",
   "audio: el corte va en la conversión, en segundos")
ok("--download-sections" not in a and "--force-keyframes-at-cuts" not in a,
   "audio: se baja entero (cortar en la descarga recomprime o corta mal)")
ok(par(a, "-o") == "%(title)s [%(id)s] (1m20s-2m05s).%(ext)s", "el nombre lleva el tramo")
a = D.argumentos(URL, "mp4", "d", ffmpeg="ff", desde=80, hasta=125)
ok(par(a, "--download-sections") == "*80-125", "mp4: se baja solo el tramo")
ok("--force-keyframes-at-cuts" in a, "mp4: corte exacto")
ok("--postprocessor-args" not in a, "mp4: sin corte en la conversión")
a = D.argumentos(URL, "mp3", "d", ffmpeg="ff", desde=3723)
ok(par(a, "--postprocessor-args") == "ExtractAudio:-ss 3723", "solo 'desde': hasta el final")
ok("(1h02m03s-fin)" in par(a, "-o"), "nombre con horas y 'fin'")
a = D.argumentos(URL, "wav", "d", ffmpeg="ff", hasta=30)
ok(par(a, "--postprocessor-args") == "ExtractAudio:-ss 0 -to 30", "solo 'hasta': desde el inicio")
a = D.argumentos(URL, "original", "d", ffmpeg="ff", desde=5, hasta=10)
ok(par(a, "--audio-format") == "opus" and par(a, "--audio-quality") == "0",
   "original + tramo: sale en opus (así el corte se aplica siempre)")
a = D.argumentos(URL, "mp4", "d", ffmpeg="ff", desde=10)
ok(par(a, "--download-sections") == "*10-inf", "mp4 solo 'desde'")
a = D.argumentos(URL, "mp3", "d", ffmpeg="ff")
ok("--download-sections" not in a and "--postprocessor-args" not in a,
   "sin tiempos: video entero")

print("\n--- tope de duración ---")
a = D.argumentos(URL, "mp3", "d", ffmpeg="ff", max_minutos=30)
ok(par(a, "--match-filters") == "duration<=?1800", "tope en segundos, deja pasar duración desconocida")
ok("--match-filters" not in D.argumentos(URL, "mp3", "d", ffmpeg="ff"), "0 = sin tope")

print("\n--- lista ---")
a = D.argumentos(URL, "mp3", "d", ffmpeg="ff", lista=True, max_videos=7)
ok("--yes-playlist" in a and "--no-playlist" not in a, "lista entera")
ok(par(a, "--playlist-end") == "7", "tope de videos")
ok(par(a, "-o").startswith("%(playlist_title,playlist_id|lista)s/"), "subcarpeta con el nombre de la lista")

print("\n--- índice y metadatos ---")
a = D.argumentos(URL, "mp3", "d", ffmpeg="ff", indice=r"D:\ref\referencias.tsv", desde=10, hasta=20)
i = a.index("--print-to-file")
ok(a[i + 1].startswith("after_move:"), "la línea se escribe con el archivo ya en su lugar")
ok(a[i + 2] == r"D:\ref\referencias.tsv", "ruta del índice")
ok(len(a[i + 1].split("\t")) == len(D._COLUMNAS), "una columna por campo del encabezado")
ok("0m10s-0m20s" in a[i + 1], "el tramo queda en el índice")
ok("--print-to-file" not in D.argumentos(URL, "mp3", "d", ffmpeg="ff"), "sin 'indice' no se escribe")
ok("--embed-metadata" in D.argumentos(URL, "mp3", "d", ffmpeg="ff"), "mp3: metadatos adentro")
ok("--embed-metadata" in D.argumentos(URL, "mp4", "d", ffmpeg="ff"), "mp4: metadatos adentro")
ok("--embed-metadata" not in D.argumentos(URL, "wav", "d", ffmpeg="ff"), "wav: sin metadatos")
ok("--embed-metadata" not in D.argumentos(URL, "original", "d"), "sin ffmpeg: sin metadatos")
tmp = Path(tempfile.mkdtemp(prefix="witral_r24_"))
ruta = D._preparar_indice(tmp)
ok(ruta.read_text(encoding="utf-8") == "\t".join(D._COLUMNAS) + "\n", "índice nuevo: solo el encabezado")
ruta.write_text("otra cosa\n", encoding="utf-8")
D._preparar_indice(tmp)
ok(ruta.read_text(encoding="utf-8") == "otra cosa\n", "un índice que ya existe no se pisa")

print("\n--- validaciones nuevas (no lanzan nada) ---")
local = Lugar(nombre="prueba", es_local=True, raiz=str(tmp), so="windows")


def err(*args, **kw):
    return D.bajar_youtube(local, *args, **kw)


ok("mal escrito" in err(URL, desde="1:99"), "tiempo inválido")
ok("mayor que 'desde'" in err(URL, desde="2:00", hasta="1:00"), "hasta <= desde")
ok("no se combinan" in err(URL, desde="10", lista=True), "fragmento + lista")
ok("entre 1 y 200" in err(URL, lista=True, max_videos=0), "max_videos fuera de rango")
ok("negativo" in err(URL, max_minutos=-1), "max_minutos negativo")
ok("dura más que max_minutos" in err(URL, desde="0", hasta="50:00", max_minutos=30),
   "un fragmento más largo que el tope")
real = D.buscar_ffmpeg
D.buscar_ffmpeg = lambda: ""
try:
    ok("un fragmento necesita ffmpeg" in err(URL, desde="10", hasta="20"),
       "fragmento en 'original' sin ffmpeg")
finally:
    D.buscar_ffmpeg = real

# Con 'hasta', el tope de duración no viaja a yt-dlp: se le aplicó al tramo.
capturado = {}
real_lanzar = TR.lanzar
TR.lanzar = lambda lugar, cmd, al_terminar="": capturado.setdefault("cmd", cmd) and "id-prueba"
try:
    r = err(URL, "mp3", desde="1:00:00", hasta="1:00:30")
    ok("Descarga lanzada" in r, "30 s de un video largo se aceptan")
    ok("--match-filters" not in capturado["cmd"], "sin filtro de duración sobre el video entero")
    ok('"--postprocessor-args" "ExtractAudio:-ss 3600 -to 3630"' in capturado["cmd"],
       "tramo en la línea del trabajo")
    ok("%%(title)s" in capturado["cmd"], "los % de la plantilla van duplicados en el .cmd")
    capturado.clear()
    r = err(URL + "&list=PLx", "original")
    ok('watch?v=abc123XYZ_-&list=PLx"' in capturado["cmd"], "la URL con & viaja entre comillas")
    ok("duration<=?1800" in capturado["cmd"], "tope por defecto: 30 minutos")
finally:
    TR.lanzar = real_lanzar

print("\n--- comillado para .cmd, en un solo lugar ---")
ok(T.comillas_cmd("a&b") == '"a&b"', "& entre comillas (no corta la línea)")
ok(T.comillas_cmd("%(title)s") == '"%%(title)s"', "% duplicado")
ok(T.comillas_cmd("C:\\carpeta\\") == '"C:\\carpeta\\\\"', "barra final duplicada (no escapa la comilla)")
ok(T.comillas_cmd("C:\\a\\b.txt") == '"C:\\a\\b.txt"', "barras del medio intactas")
try:
    T.comillas_cmd('a"b')
    ok(False, "una comilla doble debería rechazarse")
except T.TransporteError:
    ok(True, "una comilla doble se rechaza")
ok(T.linea_de_comando(["a b", "c"], windows=True) == '"a b" "c"', "línea para cmd")
ok(T.linea_de_comando(["a b", "it's"], windows=False) == "'a b' 'it'\\''s'", "línea para sh")

# transcribir usa el mismo comillado: un % en el prompt ya no se rechaza.
audio = tmp / "a.wav"
audio.write_bytes(b"x")
capturado.clear()
TR.lanzar = lambda lugar, cmd, al_terminar="": capturado.setdefault("cmd", cmd) and "id-prueba"
try:
    r = AU.transcribir(local, "a.wav", prompt="sube 50% el bombo")
    ok("Transcripción lanzada" in r, "transcribir: prompt con % aceptado")
    ok('"sube 50%% el bombo"' in capturado.get("cmd", ""), "transcribir: % duplicado en el .cmd")
    ok("comillas dobles" in AU.transcribir(local, "a.wav", prompt='di "hola"'),
       "transcribir: comillas dobles siguen rechazadas")
finally:
    TR.lanzar = real_lanzar

print("\n--- PATH al día ---")
p = T.path_al_dia()
actual = [c for c in os.environ.get("PATH", "").split(os.pathsep) if c]
ok(p.split(os.pathsep)[:len(actual)] == actual, "lo que ya estaba conserva su orden y va primero")
llaves = [os.path.normcase(c.rstrip("\\/")) for c in p.split(os.pathsep)]
ok(len(llaves) == len(set(llaves)) or len(actual) != len(set(
    os.path.normcase(c.rstrip("\\/")) for c in actual)), "lo agregado no repite carpetas")
if os.name == "nt":
    viejo = os.environ["PATH"]
    os.environ["PATH"] = r"C:\Windows\System32"
    try:
        ok(len(T.path_al_dia().split(os.pathsep)) > 1,
           "con un PATH recortado, el registro repone las carpetas que faltan")
    finally:
        os.environ["PATH"] = viejo

print("\n--- witral.probar ---")
ok(P.convertir("true") is True and P.convertir("False") is False, "booleanos")
ok(P.convertir("12") == 12 and P.convertir("0.5") == 0.5, "números")
ok(P.convertir("'12'") == "12", "texto forzado con comillas simples")
ok(P.convertir("hola") == "hola", "texto")
ok(P.separar(["a=1", "url=https://x/y?a=b"]) == {"a": 1, "url": "https://x/y?a=b"},
   "clave=valor, con = adentro del valor")
ok(P.separar(["desde=5", "max_minutos=5", "lista=true"],
             {"desde": "str", "max_minutos": "int", "lista": "bool"})
   == {"desde": "5", "max_minutos": 5, "lista": True},
   "cada valor al tipo que declara la tool (desde=5 queda como texto)")
ok(D.segundos(80) == 80, "segundos() acepta un número además de texto")
try:
    P.separar(["suelto"])
    ok(False, "un argumento sin = debería fallar")
except ValueError:
    ok(True, "un argumento sin = falla")
from witral import server as S           # noqa: E402
disponibles = P.tools(S)
ok("bajar_youtube" in disponibles and "limpiar_witral" in disponibles, "ve las tools registradas")
_tipos = P.tipos_de(S.bajar_youtube)
ok(_tipos["desde"] == "str" and _tipos["lista"] == "bool" and _tipos["max_minutos"] == "int",
   "lee los tipos de la firma de la tool")
ok(P.main(["no_existe"]) == 2, "tool inexistente: código 2")
ok(P.main(["listar", "sobra"]) == 2, "argumento mal formado: código 2")

print("\n--- limpiar_witral ---")
raiz = Path(tempfile.mkdtemp(prefix="witral_r24_limp_"))
w = raiz / ".witral"
viejo_t = time.time() - 90 * 86400


def crear(rel, viejo, contenido="x" * 100):
    f = w / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(contenido)
    if viejo:
        os.utime(f, (viejo_t, viejo_t))
    return f


crear("bak/repo/a.py.1.bak", True)
crear("bak/repo/a.py.2.bak", False)
crear("jobs/j-viejo/out.log", True)
crear("jobs/j-viejo/codigo", True)
crear("jobs/j-corriendo/out.log", True)          # sin 'codigo': puede seguir vivo
crear("jobs/j-nuevo/codigo", False)
crear("tmp/viejo.zip", True)
crear("tmp/nuevo.txt", False)
crear("tmp/carpeta/adentro.txt", True)
os.utime(w / "tmp" / "carpeta", (viejo_t, viejo_t))
crear("papelera/algo.txt", True)
crear("tmpjava/x", True)
for d in ("jobs/j-viejo", "jobs/j-corriendo"):
    os.utime(w / d, (viejo_t, viejo_t))

lg = Lugar(nombre="prueba", es_local=True, raiz=str(raiz), so="windows")
ensayo = SI.limpiar_witral(lg, 30, False)
ok("ENSAYO" in ensayo and "Total: 3 elemento(s)" in ensayo, "ensayo: cuenta lo viejo")
ok((w / "tmp" / "viejo.zip").exists(), "el ensayo no borra nada")
ok("error" in SI.limpiar_witral(Lugar(nombre="lejos", es_local=False, raiz="/srv"), 30, True),
   "lugar remoto: se niega")
hecho = SI.limpiar_witral(lg, 30, True)
ok("BORRADO" in hecho, "con confirmado borra")
ok((w / "bak/repo/a.py.1.bak").exists() and (w / "bak/repo/a.py.2.bak").exists(),
   "bak no se toca (ya tiene su propia rotación)")
ok(not (w / "jobs/j-viejo").exists(), "jobs: trabajo viejo terminado borrado")
ok((w / "jobs/j-corriendo").exists(), "jobs: trabajo sin código NO se borra")
ok((w / "jobs/j-nuevo").exists(), "jobs: trabajo reciente intacto")
ok(not (w / "tmp/viejo.zip").exists() and not (w / "tmp/carpeta").exists(), "tmp: lo viejo borrado")
ok((w / "tmp/nuevo.txt").exists(), "tmp: lo reciente intacto")
ok((w / "papelera/algo.txt").exists() and (w / "tmpjava/x").exists(),
   "papelera y tmpjava no se tocan")

print()
if fallos:
    print(f"FALLARON {len(fallos)}:")
    for f in fallos:
        print("  -", f)
    sys.exit(1)
print("TODO OK")
