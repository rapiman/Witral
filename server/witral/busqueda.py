"""
Búsqueda en un proyecto: por nombre de archivo y por contenido (grep regex).
Soporta `donde`. Excluye build/.gradle/.git/entornos por defecto.

En local se recorre el árbol con Python. En remoto se delega en grep/find del
sistema vía SSH.
"""

from __future__ import annotations

import os
import re
from fnmatch import fnmatch

from .config import Lugar
from .seguridad import normalizar
from . import transporte as T


_EXCLUIR = {
    "build", ".gradle", ".git", ".witral", "node_modules",
    # Entornos/artefactos de Python y editores: recorrerlos hacía que
    # buscar_nombre/buscar_contenido se fueran a decenas de miles de líneas
    # (p. ej. .venv con miles de .pyc). Se podan como .git.
    ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", "dist", ".idea", ".vscode",
    # Ronda 21: salida generada de frameworks web. Un buscar_contenido sobre
    # una app Next.js entró en .next y devolvió 1,9 MB de JS minificado.
    ".next", ".nuxt", ".turbo", ".angular", "coverage",
}
# Archivos que nunca aportan a una búsqueda de texto (una sola línea de cientos
# de KB). Se descartan aunque un 'incluir' amplio los alcance.
_EXCLUIR_ARCHIVOS = {"*.min.js", "*.min.css", "*.map", "*.lock"}
_INCLUIR_DEFAULT = ["*.kt", "*.java", "*.xml", "*.kts", "*.gradle"]

# Una línea encontrada se muestra hasta este largo: más allá es casi siempre
# código minificado o datos, y una sola línea así llenaba la respuesta.
_MAX_LARGO_LINEA = 300

# Tope de tiempo de un recorrido local. Con las tools en hilos la búsqueda ya no
# congela al servidor, pero el cliente MCP igual corta la llamada a los ~60 s:
# mejor devolver lo encontrado hasta ahí y decir que se cortó.
_TOPE_SEGUNDOS = 40


def _patrones(excluir: str | list[str] | None) -> list[str]:
    """Globs extra a excluir, separados por espacio (o ya en lista)."""
    if not excluir:
        return []
    if isinstance(excluir, str):
        return excluir.split()
    return list(excluir)


def _excluido(nombre: str, patrones) -> bool:
    """True si 'nombre' calza con algún glob. '.*' descarta todo lo oculto."""
    return any(fnmatch(nombre, p) for p in patrones)


def _recortar(linea: str) -> str:
    if len(linea) <= _MAX_LARGO_LINEA:
        return linea
    return linea[:_MAX_LARGO_LINEA] + f" …[+{len(linea) - _MAX_LARGO_LINEA} chars]"

# Tope por defecto de coincidencias para buscar_contenido: una búsqueda amplia
# (ej. un identificador común) devolvía un muro. Se puede subir/bajar por llamada.
_MAX_RESULTADOS_DEFAULT = 200


def _regex_o_glob(patron: str):
    """
    Intenta compilar 'patron' como REGEX. Si no compila pero parece un glob
    (tiene `*`, `?` o `[...]`), lo interpreta como glob (fnmatch) — así
    `*.apk`, que como regex da "nothing to repeat", igual funciona. Devuelve
    (es_glob, rx_o_None, nota). Si es regex inválida y NO parece glob, devuelve
    (False, None, mensaje_de_error) para que el llamador lo muestre tal cual.
    """
    try:
        return False, re.compile(patron), ""
    except re.error as e:
        if any(c in patron for c in "*?["):
            return True, None, (
                f"[patrón interpretado como glob (no compilaba como regex: {e}); "
                f"para regex usar, p. ej., '\\.apk$' en vez de '*.apk'.]\n")
        return False, None, (
            f"error: '{patron}' no es una regex válida ({e}). buscar_nombre usa "
            f"REGEX: para la extensión .apk usar '\\.apk$' (o 'apk$'); un glob "
            f"tipo '*.apk' también se acepta y se interpreta como glob.")


def buscar_nombre(lugar: Lugar, proyecto: str, patron: str,
                  excluir: str | list[str] | None = None) -> str:
    """
    Busca por NOMBRE de archivo. Acepta REGEX; si el patrón no compila como
    regex pero parece un glob (ej. '*.apk'), se interpreta como glob.
    'excluir': globs extra (carpetas o archivos) que no se recorren, además de
    los de siempre. '.*' descarta todo lo oculto.
    """
    es_glob, rx, nota = _regex_o_glob(patron)
    if rx is None and not es_glob:
        return nota  # regex inválida y no es glob: mensaje de error
    extra = _patrones(excluir)
    dirs_fuera = list(_EXCLUIR) + extra
    if lugar.es_local:
        import time
        base = normalizar(lugar.raiz, proyecto)
        out = []
        limite = time.monotonic() + _TOPE_SEGUNDOS
        cortado = False
        # os.walk con poda IN-PLACE de dirs excluidos: no se DESCIENDE en
        # build/.gradle/.git/entornos (antes rglob recorría todo y filtraba
        # después -> se colgaba en proyectos Android).
        for raiz, dirs, archivos in os.walk(base):
            if time.monotonic() > limite:
                cortado = True
                break
            dirs[:] = [d for d in dirs if not _excluido(d, dirs_fuera)]
            for nombre in archivos:
                if extra and _excluido(nombre, extra):
                    continue
                hit = fnmatch(nombre, patron) if es_glob else rx.search(nombre)
                if hit:
                    out.append(os.path.relpath(os.path.join(raiz, nombre), base))
        cuerpo = "\n".join(sorted(out)) if out else "(sin coincidencias)"
        if cortado:
            cuerpo += (f"\n... [búsqueda cortada a los {_TOPE_SEGUNDOS} s: el árbol es "
                       f"muy grande. Acotar 'objetivo' o descartar carpetas con "
                       f"'excluir'.]")
        return nota + cuerpo
    # remoto: glob -> find -name; regex -> find | grep -E.
    excl = " ".join(f"-not -path {T.comillas('*/' + e + '/*')}" for e in dirs_fuera)
    excl += "".join(f" -not -name {T.comillas(e)}" for e in extra)
    if es_glob:
        cmd = (f"cd {T.comillas(proyecto)} && "
               f"find . -type f {excl} -name {T.comillas(patron)}")
    else:
        cmd = (f"cd {T.comillas(proyecto)} && "
               f"find . -type f {excl} | grep -E {T.comillas(patron)}")
    r = T.ejecutar(lugar, cmd)
    return nota + (r.salida or "(sin coincidencias)")


def buscar_contenido(lugar: Lugar, objetivo: str, patron: str,
                     incluir: list[str] | None = None,
                     antes: int = 0, despues: int = 0,
                     max_resultados: int = _MAX_RESULTADOS_DEFAULT,
                     excluir: str | list[str] | None = None) -> str:
    """
    grep de contenido (regex) en un ARCHIVO o una CARPETA/proyecto.
    Si 'objetivo' es un archivo, busca solo ahí. Si es carpeta, recorre recursivo
    aplicando los globs 'incluir'.

    'antes'/'despues': líneas de CONTEXTO antes/después de cada match (como -B/-A
    de grep). Con 0 (por defecto) sale una línea por match: `ruta:linea: texto`.
    Con contexto, las líneas de contexto salen con '-' en vez de ':'
    (`ruta-linea- texto`) y los grupos se separan con '--'.

    'max_resultados': tope de coincidencias (por defecto 200); al alcanzarlo corta
    y avisa, para que una búsqueda amplia no devuelva un muro. 0 = sin tope.

    'excluir': globs extra (carpetas o archivos) que no se recorren, además de
    los de siempre (build, .git, node_modules, .next, *.min.js…). '.*' descarta
    todo lo oculto. Cada línea encontrada se recorta a _MAX_LARGO_LINEA chars, y
    en local el recorrido se corta a los _TOPE_SEGUNDOS con lo hallado.
    """
    import time
    incluir = incluir or _INCLUIR_DEFAULT
    antes = max(0, antes)
    despues = max(0, despues)
    tope = max_resultados if max_resultados and max_resultados > 0 else 0
    extra = _patrones(excluir)
    dirs_fuera = list(_EXCLUIR) + extra
    archivos_fuera = list(_EXCLUIR_ARCHIVOS) + extra
    if lugar.es_local:
        base = normalizar(lugar.raiz, objetivo)
        try:
            rx = re.compile(patron)
        except re.error as e:
            return f"error: '{patron}' no es una regex válida ({e})."
        out: list[str] = []
        estado = {"n": 0, "trunc": False, "tiempo": False}
        limite = time.monotonic() + _TOPE_SEGUNDOS

        def buscar_en(p, etiqueta):
            if estado["trunc"]:
                return
            try:
                texto = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                return
            lineas = texto.splitlines()
            matches = [i for i, l in enumerate(lineas) if rx.search(l)]
            if not matches:
                return
            if antes == 0 and despues == 0:
                for i in matches:
                    if tope and estado["n"] >= tope:
                        estado["trunc"] = True
                        return
                    out.append(f"{etiqueta}:{i + 1}: {_recortar(lineas[i].strip())}")
                    estado["n"] += 1
                return
            # Con contexto: unir en rangos contiguos (fusiona solapes) y emitir
            # cada grupo separado por '--', al estilo grep -A/-B.
            n = len(lineas)
            rangos: list[list[int]] = []
            for i in matches:
                a = max(0, i - antes)
                b = min(n - 1, i + despues)
                if rangos and a <= rangos[-1][1] + 1:
                    rangos[-1][1] = max(rangos[-1][1], b)
                else:
                    rangos.append([a, b])
            mset = set(matches)
            for k, (a, b) in enumerate(rangos):
                if tope and estado["n"] >= tope:
                    estado["trunc"] = True
                    return
                if out and k > 0:
                    out.append("--")
                elif out and k == 0:
                    out.append("--")
                for j in range(a, b + 1):
                    sep = ":" if j in mset else "-"
                    out.append(f"{etiqueta}{sep}{j + 1}{sep} {_recortar(lineas[j].rstrip())}")
                estado["n"] += sum(1 for j in range(a, b + 1) if j in mset)

        if base.is_file():
            # Objetivo es un archivo único: ignorar los globs 'incluir'.
            buscar_en(base, base.name)
        else:
            # os.walk con poda IN-PLACE de dirs excluidos, filtrando por 'incluir'.
            from pathlib import Path
            for raiz, dirs, archivos in os.walk(base):
                if time.monotonic() > limite:
                    estado["tiempo"] = True
                    break
                dirs[:] = [d for d in dirs if not _excluido(d, dirs_fuera)]
                for nombre in archivos:
                    if not any(fnmatch(nombre, g) for g in incluir):
                        continue
                    if _excluido(nombre, archivos_fuera):
                        continue
                    p = Path(raiz) / nombre
                    buscar_en(p, p.relative_to(base))
                    if estado["trunc"]:
                        break
                if estado["trunc"]:
                    break
        aviso_tiempo = (f"\n... [búsqueda cortada a los {_TOPE_SEGUNDOS} s: el árbol "
                        f"es muy grande. Acotar 'objetivo' o descartar carpetas con "
                        f"'excluir' (p. ej. '.*').]") if estado["tiempo"] else ""
        if not out:
            return "(sin coincidencias)" + aviso_tiempo
        cuerpo = "\n".join(out)
        if estado["trunc"]:
            cuerpo += (f"\n... [tope de {tope} coincidencias alcanzado; hay más. "
                       f"Afinar el patrón (p. ej. límites de palabra \\b) o subir "
                       f"max_resultados.]")
        return cuerpo + aviso_tiempo
    # remoto: si es archivo, grep directo; si es carpeta, grep -rn con --include.
    ctx = ""
    if antes:
        ctx += f" -B {antes}"
    if despues:
        ctx += f" -A {despues}"
    chk = T.ejecutar(lugar, f"test -f {T.comillas(objetivo)} && echo F || echo D")
    es_archivo = (chk.salida or "").strip() == "F"
    if es_archivo:
        cmd = f"grep -nE{ctx} {T.comillas(patron)} {T.comillas(objetivo)}"
    else:
        incl = " ".join(f"--include={T.comillas(g)}" for g in incluir)
        excl = " ".join(f"--exclude-dir={T.comillas(e)}" for e in dirs_fuera)
        excl += "".join(f" --exclude={T.comillas(e)}" for e in archivos_fuera)
        cmd = (f"cd {T.comillas(objetivo)} && "
               f"grep -rnE{ctx} {incl} {excl} {T.comillas(patron)} . "
               f"| cut -c1-{_MAX_LARGO_LINEA + 200}")
    # Cap de salida: presupuesto de líneas según el contexto pedido.
    presupuesto = tope * (2 + antes + despues) if tope else 0
    if presupuesto:
        cmd = f"{cmd} | head -n {presupuesto}"
    r = T.ejecutar(lugar, cmd)
    salida = r.salida or "(sin coincidencias)"
    if presupuesto and r.salida and (r.salida.count("\n") + 1) >= presupuesto:
        salida += (f"\n... [salida acotada a ~{tope} coincidencias; afinar el "
                   f"patrón o subir max_resultados.]")
    return salida
