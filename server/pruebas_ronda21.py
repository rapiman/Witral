"""
Pruebas de la ronda 21.

  1. Tools en hilos: una llamada lenta no frena a una rápida; el esquema no cambia.
  2. buscar_contenido / buscar_nombre: 'excluir' por globs ('.*'), exclusiones
     por defecto (node_modules, *.min.js) y recorte de líneas largas.
  3. PowerShell sin barras de progreso por defecto (sin CLIXML en stderr).
  4. adb_shell: aviso cuando falla sin salida.
  5. adb_logcat: filtro con sintaxis de Android Studio.
  6. descompilar: validaciones y "no repetir".

Corre contra el lugar local real. Desde witral/server:
    .venv\\Scripts\\python pruebas_ronda21.py [--apk RUTA] [--serial SERIAL]

  --apk     además lanza una descompilación real (necesita jadx instalado).
  --serial  además prueba el filtro de logcat contra un dispositivo conectado.
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

import anyio

from witral import busqueda as B
from witral import config as C
from witral import descompilar as DC
from witral import movil as M
from witral import server as S
from witral import transporte as T
from witral.seguridad import RutaFueraDeRaiz

ap = argparse.ArgumentParser()
ap.add_argument("--apk", default="")
ap.add_argument("--serial", default="")
args = ap.parse_args()

cfg = C.cargar()
lg = cfg.resolver(C.LOCAL)
raiz = Path(lg.raiz)
fallos = 0


def ok(cond, nombre, detalle=""):
    global fallos
    print(("  OK   " if cond else "  FALLO") + " " + nombre
          + ("" if cond else f"  -> {str(detalle)[:300]}"))
    if not cond:
        fallos += 1


# --- 1. Paralelo ---------------------------------------------------------------
print("\n--- 1. tools en hilos ---")


async def paralelo():
    tools = await S.mcp.list_tools()
    nombres = {t.name for t in tools}
    ok("descompilar" in nombres, "descompilar registrada")
    leer = next(t for t in tools if t.name == "leer")
    ok(set(leer.inputSchema["properties"]) >= {"archivo", "desde", "hasta", "donde"},
       "el esquema de las tools no cambia con el envoltorio")
    bc = next(t for t in tools if t.name == "buscar_contenido")
    ok("excluir" in bc.inputSchema["properties"], "buscar_contenido expone 'excluir'")
    tiempos = {}

    async def lenta():
        t0 = time.monotonic()
        await S.mcp.call_tool("run", {"comando": "powershell -NoProfile -Command Start-Sleep 3",
                                      "confirmado": True, "shell": "cmd"})
        tiempos["lenta"] = time.monotonic() - t0

    async def rapida():
        await anyio.sleep(0.3)
        t0 = time.monotonic()
        await S.mcp.call_tool("lugares", {})
        tiempos["rapida"] = time.monotonic() - t0

    async with anyio.create_task_group() as tg:
        tg.start_soon(lenta)
        tg.start_soon(rapida)
    ok(tiempos["lenta"] >= 2.5, "la lenta tardó lo suyo", tiempos)
    ok(tiempos["rapida"] < 1.5, "la rápida no esperó a la lenta", tiempos)

anyio.run(paralelo)
ok(callable(S.leer) and not hasattr(S.leer, "__wrapped__"),
   "el nombre del módulo sigue siendo la función síncrona original")

# --- 2. Búsqueda ----------------------------------------------------------------
print("\n--- 2. buscar_contenido / buscar_nombre ---")
base = raiz / ".witral" / "tmp" / "busq21"
shutil.rmtree(base, ignore_errors=True)
for rel, texto in {
    "a.kt": "val x = AGUJA\n" + "val largo = \"" + "x" * 1000 + "AGUJA\"\n",
    ".oculta/b.kt": "AGUJA oculta\n",
    "node_modules/c.kt": "AGUJA en node_modules\n",
    "web/d.min.js": "var a='AGUJA';\n",
    "web/e.js": "// AGUJA visible\n",
    "_qa/f.kt": "AGUJA en _qa\n",
}.items():
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(texto, encoding="utf-8")
rel_base = ".witral/tmp/busq21"

r = B.buscar_contenido(lg, rel_base, "AGUJA", ["*.kt", "*.js"])
ok("a.kt:1:" in r, "encuentra lo normal", r)
ok(".oculta" in r, "sin excluir, las carpetas ocultas se recorren", r)
ok("node_modules" not in r, "node_modules excluido por defecto", r)
ok("d.min.js" not in r and "e.js" in r, "*.min.js excluido por defecto, .js normal no", r)
ok("…[+" in r, "las líneas largas se recortan con marca", r)
ok(max(len(l) for l in r.splitlines()) < 400, "ninguna línea pasa de ~400 chars", r)

r = B.buscar_contenido(lg, rel_base, "AGUJA", ["*.kt"], excluir=".* _qa")
ok(".oculta" not in r and "_qa" not in r and "a.kt" in r,
   "excluir='.* _qa' descarta ocultas y _qa", r)

r = B.buscar_nombre(lg, rel_base, r"\.kt$")
ok("b.kt" in r, "buscar_nombre ve ocultas sin excluir", r)
r = B.buscar_nombre(lg, rel_base, r"\.kt$", excluir=".*")
ok("b.kt" not in r and "a.kt" in r, "buscar_nombre con excluir='.*'", r)
shutil.rmtree(base, ignore_errors=True)

# --- 3. PowerShell sin progreso -------------------------------------------------
print("\n--- 3. PowerShell: progreso silenciado ---")
script = "Write-Progress -Activity prueba -Status paso -PercentComplete 50; 'hola'"
r1 = S.run(script, confirmado=True, shell="powershell")
ok("hola" in r1 and "CLIXML" not in r1, "por defecto: sin CLIXML de progreso", r1)
r2 = S.run(script, confirmado=True, shell="powershell", progreso=True)
ok("hola" in r2, "progreso=True: el comando corre igual", r2)
print(f"         (con progreso=True apareció CLIXML: {'CLIXML' in r2})")

# --- 4. adb_shell: fallo mudo ------------------------------------------------------
print("\n--- 4. adb_shell: aviso de fallo mudo ---")
mudo = T.Resultado(255, "", "")
a = M.aviso_shell_mudo("run-as com.x sh -c 'mkdir -p a && ls a'", mudo)
ok("AVISO" in a and "run-as" in a and "comillas" in a, "run-as + sh -c: ambas causas", a)
ok(M.aviso_shell_mudo("ls /nada", T.Resultado(1, "", "No such file")) == "",
   "con stderr no avisa (el error ya habla solo)")
ok(M.aviso_shell_mudo("ls", T.Resultado(0, "", "")) == "", "código 0 no avisa")

# --- 5. Filtro de logcat --------------------------------------------------------------
print("\n--- 5. adb_logcat: filtro estilo Android Studio ---")
volcado = "\n".join([
    "11-04 12:00:00.001  100  101 D Red     : conectando a host",
    "11-04 12:00:00.002  100  101 W Red     : reintento 2",
    "11-04 12:00:00.003  200  201 I chatty  : uid=1000 expire 3 lines",
    "11-04 12:00:00.004  200  202 E Venta   : venta rechazada 58",
    "    continuación de la venta rechazada",
    "11-04 12:00:00.005  300  301 V GC      : GC freed 120KB",
])
pids = {"com.ejemplo.pagos": {"200"}, "com.ejemplo.red": {"100"}}


def filtrar(q):
    conds, _, err = M._compilar_filtro(q)
    assert not err, err
    return M.filtrar_logcat(volcado, conds, pids)

ok(len(filtrar("tag:Red")) == 2, "tag: contiene")
ok(len(filtrar("tag:Red level:W")) == 1, "tag + level (Y)")
ok(len(filtrar("tag:Red tag:Venta")) == 4, "misma clave = O (y arrastra continuación)")
ok(filtrar("package:com.ejemplo.pagos -tag:chatty")[0].endswith("venta rechazada 58"),
   "package por PID, menos chatty")
ok(len(filtrar("package:com.ejemplo.pagos -tag:chatty")) == 2,
   "la línea de continuación sigue a su línea")
ok(len(filtrar("-message~:GC.freed")) == 5, "negación por regex")
ok(len(filtrar("rechazada")) == 2, "palabra suelta = message (con su continuación)")
ok(len(filtrar('message:"reintento 2"')) == 1, "comillas para espacios")
_, _, err = M._compilar_filtro("color:rojo")
ok(err.startswith("error"), "clave desconocida da error claro", err)
_, _, err = M._compilar_filtro("tag~:[")
ok("regex" in err, "regex inválida da error claro", err)
if args.serial:
    r = M.adb_logcat(lg, args.serial, filtro="level:W -tag:chatty", lineas=5)
    ok(r.ok and "[filtro:" in r.salida, "en vivo contra el dispositivo", r.salida[:200])

# --- 6. descompilar ---------------------------------------------------------------------
print("\n--- 6. descompilar ---")
ok(DC.ruta_jadx(lg) is not None, "jadx encontrado (si no, instalarlo: ver el error)")
ok(DC.descompilar(lg, "no/existe.apk").startswith("error: no existe"), "archivo inexistente")
ok("no soportada" in DC.descompilar(lg, "witral/README.md"), "extensión inválida")
try:
    DC.descompilar(lg, "../../fuera.apk")
    ok(False, "ruta fuera de raíz")
except RutaFueraDeRaiz:
    ok(True, "ruta fuera de raíz")
tmp = raiz / ".witral" / "tmp"
falso = tmp / "falso21.apk"
falso.write_bytes(b"PK")
hecho = tmp / "falso21-src" / "sources"
hecho.mkdir(parents=True, exist_ok=True)
(hecho / "A.java").write_text("class A {}", encoding="utf-8")
r = DC.descompilar(lg, ".witral/tmp/falso21.apk", destino=".witral/tmp/falso21-src")
ok(r.startswith("Ya descompilado"), "destino ya poblado: no repite", r)
shutil.rmtree(tmp / "falso21-src", ignore_errors=True)
falso.unlink(missing_ok=True)
if args.apk:
    r = DC.descompilar(lg, args.apk, destino="_qa_out/prueba_ronda21-src", rehacer=True)
    ok("id " in r, "lanzamiento real", r)
    print(r)

print(f"\n{fallos} fallo(s)")
sys.exit(1 if fallos else 0)
