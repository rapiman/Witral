"""
Probar una tool sin reiniciar el servidor (ronda 24).

El servidor MCP que está corriendo tiene cargado el código con que arrancó: un
cambio en una tool no se ve hasta reiniciarlo, y una tool NUEVA ni siquiera
existe para el cliente. Esto llama a la función de la tool en un proceso
aparte, con el código que hay en disco:

    .venv\\Scripts\\python.exe -m witral.probar <tool> [clave=valor ...]

    python -m witral.probar lugares
    python -m witral.probar listar ruta=witral donde=local
    python -m witral.probar bajar_youtube url=https://youtu.be/XXXX formato=mp3
    python -m witral.probar limpiar_witral dias=60

Sin argumentos lista las tools. Cada valor se convierte al tipo que la tool
declara para ese parámetro (texto, entero, decimal, true/false).

OJO: corre la tool DE VERDAD, con los mismos efectos que desde el cliente
(escribe, borra, lanza trabajos). No pasa por las confirmaciones del cliente:
lo que pida confirmado=True hay que pasárselo a mano.
"""

from __future__ import annotations

import inspect
import sys


def convertir(texto: str):
    """'true' -> True, '12' -> 12, '0.5' -> 0.5, "'12'" -> '12', resto -> texto."""
    if len(texto) >= 2 and texto[0] == texto[-1] == "'":
        return texto[1:-1]
    bajo = texto.lower()
    if bajo in ("true", "false"):
        return bajo == "true"
    for tipo in (int, float):
        try:
            return tipo(texto)
        except ValueError:
            pass
    return texto


_TIPOS = {"int": int, "float": float, "str": str}


def segun_tipo(texto: str, tipo: str):
    """Convierte según el tipo que DECLARA la tool para ese parámetro. Sin
    esto, desde=5 llegaba como número a un parámetro de texto. Si el tipo no
    es uno simple, se adivina con convertir()."""
    if tipo == "bool":
        if texto.lower() not in ("true", "false"):
            raise ValueError(f"se esperaba true o false y llegó: {texto!r}")
        return texto.lower() == "true"
    if tipo in _TIPOS:
        return _TIPOS[tipo](texto)
    return convertir(texto)


def separar(args: list[str], tipos: dict | None = None) -> dict:
    """['a=1', 'b=x=y'] -> {'a': 1, 'b': 'x=y'}. Sin '=' es un error.
    'tipos': nombre de parámetro -> nombre de su tipo ('str', 'int'...)."""
    tipos = tipos or {}
    out = {}
    for a in args:
        clave, sep, valor = a.partition("=")
        if not sep or not clave:
            raise ValueError(f"se esperaba clave=valor y llegó: {a!r}")
        out[clave] = (segun_tipo(valor, tipos[clave]) if clave in tipos
                      else convertir(valor))
    return out


def tipos_de(fn) -> dict:
    """Parámetro -> nombre del tipo declarado ('str', 'int', 'bool', 'float')."""
    out = {}
    for nombre, p in inspect.signature(fn).parameters.items():
        t = p.annotation
        out[nombre] = t if isinstance(t, str) else getattr(t, "__name__", "")
    return out


def tools(modulo) -> dict:
    """Las tools registradas: nombre -> función síncrona del módulo."""
    nombres = [t.name for t in modulo.mcp._tool_manager.list_tools()]
    return {n: getattr(modulo, n) for n in nombres if hasattr(modulo, n)}


def main(argv: list[str]) -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    from . import server as S
    disponibles = tools(S)
    if not argv:
        print("Uso: python -m witral.probar <tool> [clave=valor ...]\n")
        for n in sorted(disponibles):
            print(f"  {n}{inspect.signature(disponibles[n])}")
        return 0
    nombre, resto = argv[0], argv[1:]
    if nombre not in disponibles:
        parecidas = [n for n in sorted(disponibles) if nombre.lower() in n.lower()]
        print(f"No existe la tool '{nombre}'."
              + (f" Parecidas: {', '.join(parecidas)}" if parecidas else ""))
        return 2
    fn = disponibles[nombre]
    try:
        kwargs = separar(resto, tipos_de(fn))
        inspect.signature(fn).bind(**kwargs)
    except (ValueError, TypeError) as e:
        print(f"error en los argumentos: {e}\nFirma: {nombre}{inspect.signature(fn)}")
        return 2
    resultado = fn(**kwargs)
    print(resultado if isinstance(resultado, str) else repr(resultado))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
