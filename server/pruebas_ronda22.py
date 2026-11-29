"""
Pruebas de la ronda 22.

1) Qué cuenta como comando de SOLO LECTURA para `run` (el que corre sin
   confirmación en un lugar no sensible): tuberías permitidas cuando todos los
   tramos son de lectura, `git branch` solo en sus formas que listan, y los
   huecos cerrados (`env cmd`, `--output=` de git, escapes que mueven las
   comillas). Lógica pura.
2) `git_commit` / `git_publicar` exigen identidad LOCAL en el repo. Esta parte
   crea un repo git de verdad en una carpeta temporal (no toca ningún otro).

Correr:  .venv\\Scripts\\python.exe pruebas_ronda22.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, ".")

from witral import server as S          # noqa: E402
from witral import gitops as G          # noqa: E402


fallos = []


def ok(cond, etiqueta):
    if cond:
        print(f"  OK   {etiqueta}")
    else:
        print(f"  FALL {etiqueta}")
        fallos.append(etiqueta)


def lee(c, windows=False):
    return S._es_solo_lectura(c, windows=windows)


print("\n--- lo que ya era lectura lo sigue siendo (unix y windows) ---")
for c in [
    "git status",
    "git status --porcelain && git log --oneline -3",
    "cd repo && git diff --stat",
    "ls -la; pwd",
    "findstr error a.log",
    "cat a.txt",
]:
    ok(lee(c), f"unix: {c}")
    ok(lee(c, windows=True), f"win:  {c}")

print("\n--- sumas a la lista ---")
for c in ["md5sum a.js b.js", "sha256sum a.js", "sha1sum a.js"]:
    ok(lee(c), c)

print("\n--- tuberías: pasan si TODOS los tramos son de lectura ---")
for c in [
    "grep error a.log | head",
    "ls | wc -l",
    "cat a.log | grep -i error | tail -20",
    "git log --oneline | head -5 && git status",
    "git status || ls",
]:
    ok(lee(c), f"unix: {c}")
    ok(lee(c, windows=True), f"win:  {c}")

for c in [
    "cat a.txt | tee b.txt",
    "grep -l x * | xargs rm",
    "ls | sh",
    "cat a.sql | psql base",
    "echo hola | python",
]:
    ok(not lee(c), f"NO: {c}")
    ok(not lee(c, windows=True), f"NO (win): {c}")

print("\n--- barra o mayor DENTRO de comillas no es tubería ni redirección ---")
ok(lee(r"grep 'a\|b' a.log"), "unix: comillas simples con \\|")
ok(lee(r'grep "a\|b" a.log'), "unix: comillas dobles con \\|")
ok(lee('grep "a > b" a.log'), "unix: > entre comillas dobles")
ok(lee('findstr "a|b" a.log', windows=True), "win: | entre comillas dobles")
ok(lee(r'type "C:\carpeta con espacios\a.txt"', windows=True),
   "win: ruta con barras invertidas")

print("\n--- las comillas se leen como las lee el shell del lugar ---")
# En cmd la comilla simple NO agrupa: lo de adentro está a la intemperie.
ok(not lee("echo 'a > b.txt'", windows=True), "win: > entre simples SÍ redirige")
ok(not lee("echo 'a | del b.txt'", windows=True),
   "win: | entre simples SÍ es tubería (y del no es lectura)")
# Escapes que mueven dónde abre/cierra la comilla.
ok(not lee(r'echo \" > b.txt \"'), "unix: \\\" fuera de comillas")
ok(not lee('echo ^" > b.txt ^"', windows=True), "win: ^ de cmd")
ok(not lee(r'echo "a\" > b.txt', windows=True),
   "win: \\\" no escapa, la comilla cierra")
ok(lee(r'echo "a\" > b.txt"'), "unix: \\\" escapa, el > queda entre comillas")
ok(not lee('echo "sin cerrar'), "comilla sin cerrar")

print("\n--- redirección, sustitución y fondo siguen descalificando ---")
for c in [
    "ls > a.txt",
    "cat < a.txt",
    "echo $(rm a.txt)",
    'echo "$(rm a.txt)"',
    "echo `rm a.txt`",
    "echo ${IFS}",
    "ls & rm a.txt",
    "ls &",
    "ls\nrm a.txt",
    "",
]:
    ok(not lee(c), f"NO: {c!r}")
ok(not lee("echo (del a.txt)", windows=True), "win: ( suelto (PowerShell)")

print("\n--- git branch: solo las formas que listan ---")
for c in [
    "git branch",
    "git branch -a",
    "git branch -r",
    "git branch -vv",
    "git branch --show-current",
    "git branch --list",
    "git branch -a -v",
]:
    ok(lee(c), c)
for c in [
    "git branch -D vieja",
    "git branch -d vieja",
    "git branch -m a b",
    "git branch -M main",
    "git branch nueva",
    "git branch -f main HEAD~3",
    "git branch --delete vieja",
    "git branch -c a b",
    "git branch --set-upstream-to=origin/main",
    "git branch --list 'feat*'",          # conservador: con patrón, confirma
]:
    ok(not lee(c), f"NO: {c}")

print("\n--- git que escribe por --output ---")
for c in [
    "git diff --output=p.patch",
    "git log --output=l.txt -3",
    "git show --output x.txt HEAD",
    'git diff "--output=p.patch"',
    "git diff --outp=p.patch",            # abreviatura que git acepta
]:
    ok(not lee(c), f"NO: {c}")
ok(lee("git log --oneline -3"), "git log --oneline (no confundir con --ou)")
ok(lee("git diff --stat HEAD~1"), "git diff --stat")

print("\n--- env: solo pelado ---")
ok(lee("env"), "env")
ok(lee("env | grep PATH"), "env | grep PATH")
ok(not lee("env rm a.txt"), "NO: env rm a.txt")
ok(not lee("env X=1 sh -c ls"), "NO: env X=1 sh -c ls")
ok(lee("printenv PATH"), "printenv PATH")

print("\n--- lo que no está en la lista sigue pidiendo confirmación ---")
for c in ["rm a.txt", "del a.log", "git push", "git commit -m x",
          "sed -i s/a/b/ a.txt", "git apply p.patch", "cp a b"]:
    ok(not lee(c), f"NO: {c}")


print("\n--- identidad local obligatoria para commitear ---")


class LugarFalso:
    def __init__(self, raiz):
        self.raiz = str(raiz)
        self.nombre = "falso"
        self.es_local = True
        self.es_windows = os.name == "nt"
        self.sensible = False


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True)


tmp = Path(tempfile.mkdtemp(prefix="witral_r22_"))
try:
    lg = LugarFalso(tmp)
    repo = tmp / "repo"
    repo.mkdir()
    git(repo, "init", "--quiet")
    (repo / "a.txt").write_text("uno\n", encoding="utf-8")
    git(repo, "add", "a.txt")

    firma, falta = G.exigir_identidad(lg, "repo")
    ok(firma == "" and "user.name" in falta and "user.email" in falta,
       "repo recién creado: sin identidad local, nombra lo que falta")
    ok("git_identidad" in falta, "el error dice cómo fijarla")

    r = G.commit(lg, "repo", "primer commit")
    ok(not r.ok and "identidad LOCAL" in (r.error or ""),
       "commit se niega sin identidad local (aunque exista una global)")
    ok(git(repo, "rev-parse", "HEAD").returncode != 0,
       "y no quedó ningún commit hecho")

    salida = G.publicar(lg, "repo", "primer commit", empujar=False)
    ok("[identidad] error" in salida and "[2/5 add]" not in salida,
       "publicar corta ANTES del add")

    git(repo, "config", "user.email", "prueba@ejemplo.com")
    firma, falta = G.exigir_identidad(lg, "repo")
    ok(firma == "" and "user.name" in falta and "user.email" not in falta,
       "solo email: falta user.name")

    git(repo, "config", "user.name", "Prueba")
    firma, falta = G.exigir_identidad(lg, "repo")
    ok(firma == "Prueba <prueba@ejemplo.com>" and falta == "",
       "identidad completa => firma")

    r = G.commit(lg, "repo", "primer commit")
    ok(r.ok and "Firma: Prueba <prueba@ejemplo.com>" in r.salida,
       "commit pasa y muestra la firma")
    autor = git(repo, "log", "-1", "--format=%an <%ae>").stdout.strip()
    ok(autor == "Prueba <prueba@ejemplo.com>", "el commit quedó con esa firma")

    (repo / "a.txt").write_text("dos\n", encoding="utf-8")
    salida = G.publicar(lg, "repo", "segundo\n\nCo-Authored-By: Claude <noreply@anthropic.com>",
                        empujar=False)
    ok("Firma: Prueba <prueba@ejemplo.com>" in salida and "[4/5 commit]" in salida,
       "publicar muestra la firma en el paso de commit")
    cuerpo = git(repo, "log", "-1", "--format=%B").stdout
    ok("Co-Authored-By" not in cuerpo, "y la atribución sigue saliendo del mensaje")
finally:
    shutil.rmtree(tmp, ignore_errors=True)


print()
if fallos:
    print(f"FALLARON {len(fallos)}:")
    for f in fallos:
        print(f"  - {f}")
    sys.exit(1)
print("TODAS LAS PRUEBAS OK")
