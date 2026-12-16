"""
Acciones de archivo, con el eje `donde`.

En local se opera directo sobre disco (acotado a la raíz del lugar). En remoto
se opera vía SFTP. La edición ofrece dos modos —literal y por línea— con
validación en dos fases, backup automático y preservación del fin de línea
(CRLF/LF), heredando el comportamiento del puente PowerShell anterior pero
ahora en Python.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .config import Lugar
from .seguridad import normalizar
from . import transporte as T


# --- Helpers de lectura/escritura cruda (local o remoto) -------------------

def _leer_bytes(lugar: Lugar, ruta: str) -> bytes:
    if lugar.es_local:
        p = normalizar(lugar.raiz, ruta)
        return p.read_bytes()
    return T.leer_remoto(lugar, ruta)


def _escribir_bytes(lugar: Lugar, ruta: str, data: bytes) -> None:
    if lugar.es_local:
        p = normalizar(lugar.raiz, ruta)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    else:
        # En REMOTO la carpeta también se crea sola. sftp.open falla con
        # "[Errno 2] No such file" si el directorio no existe, y el mensaje no
        # dice que el problema es la carpeta y no el archivo: obligaba a salir a
        # hacer `mkdir -p` con run. En local esto ya pasaba; la asimetría entre
        # los dos lados era el bug.
        _asegurar_dir_remoto(lugar, ruta)
        T.escribir_remoto(lugar, ruta, data)


def _asegurar_dir_remoto(lugar: Lugar, ruta: str) -> None:
    """mkdir -p del directorio padre de 'ruta' en un lugar remoto."""
    padre = ruta.replace("\\", "/").rsplit("/", 1)[0] if "/" in ruta else ""
    if not padre or padre == ruta:
        return
    T.ejecutar(lugar, ["mkdir", "-p", padre], timeout=30)


def _detectar_eol(texto: str) -> str:
    """Devuelve el fin de línea predominante: '\\r\\n' o '\\n'."""
    crlf = texto.count("\r\n")
    lf = texto.count("\n") - crlf
    return "\r\n" if crlf >= lf and crlf > 0 else "\n"


def _decodificar(data: bytes) -> str:
    return data.decode("utf-8", "replace")


# --- Lectura ----------------------------------------------------------------

def leer(lugar: Lugar, ruta: str) -> str:
    """Archivo completo como texto. Para archivos chicos."""
    return _decodificar(_leer_bytes(lugar, ruta))


def leer_rango(lugar: Lugar, ruta: str, desde: int, hasta: int) -> str:
    """
    Líneas [desde, hasta] (1-indexado, inclusive), numeradas. Es la forma
    correcta de mirar archivos grandes: pedir un tramo, no el archivo entero.
    """
    if desde < 1 or hasta < desde:
        raise ValueError("Rango inválido: desde>=1 y hasta>=desde.")
    texto = _decodificar(_leer_bytes(lugar, ruta))
    lineas = texto.splitlines()
    seleccion = lineas[desde - 1: hasta]
    ancho = len(str(desde + len(seleccion) - 1))
    return "\n".join(
        f"{str(desde + i).rjust(ancho)}\t{linea}"
        for i, linea in enumerate(seleccion)
    )


def leer_cola(lugar: Lugar, ruta: str, n: int) -> str:
    """
    Últimas n líneas del archivo, numeradas con su número real. Es la forma
    correcta de mirar el final de logs y resultados grandes. En remoto usa
    tail (no baja el archivo entero).
    """
    if n < 1:
        raise ValueError("cola debe ser >= 1")
    if not lugar.es_local:
        from .seguridad import RutaFueraDeRaiz  # noqa: F401 (consistencia de errores)
        r = T.ejecutar(lugar, ["tail", "-n", str(n), ruta], timeout=30)
        if not r.ok:
            raise FileNotFoundError(r.error.strip() or f"tail falló sobre {ruta}")
        return r.salida.rstrip("\n")
    texto = _decodificar(_leer_bytes(lugar, ruta))
    lineas = texto.splitlines()
    total = len(lineas)
    seleccion = lineas[max(0, total - n):]
    desde = total - len(seleccion) + 1
    ancho = len(str(total))
    return "\n".join(f"{str(desde + i).rjust(ancho)}\t{l}"
                     for i, l in enumerate(seleccion))


def subir_b64(lugar: Lugar, ruta: str, contenido_b64: str,
              anexar_trozo: bool = False) -> str:
    """
    Escribe BYTES decodificados de base64 en el lugar. Es el puente para traer
    contenido binario o grande desde afuera (p. ej. el sandbox de Claude) sin
    pelear con el escapado de texto. Con anexar_trozo=True agrega al final:
    permite subir archivos grandes por trozos en varias llamadas.

    ALCANCE REAL: sirve hasta el orden de cientos de KB. Un archivo de varios MB
    son decenas de llamadas y no es el camino — para eso está la receta del
    recetario (references/guia/recetario.md): bajarlo del sandbox a la máquina del
    usuario por el puente de dispositivos, y de ahí al lugar remoto con `copiar`
    (SFTP), que no tiene ese tope.
    """
    import base64
    import re as _re
    limpio = _re.sub(r"\s+", "", contenido_b64 or "")
    try:
        data = base64.b64decode(limpio, validate=True)
    except Exception as e:
        raise EdicionError(f"base64 inválido: {e}")
    if anexar_trozo:
        try:
            data = _leer_bytes(lugar, ruta) + data
        except FileNotFoundError:
            pass
    _escribir_bytes(lugar, ruta, data)
    modo = "anexado (trozo)" if anexar_trozo else "escrito"
    return f"{ruta}: {modo} en {lugar.nombre}, ahora {len(data)} bytes."


# --- Esquema: el índice del archivo antes de leerlo -------------------------

# Qué cuenta como "encabezado" según la extensión. Lo primero que se hace frente
# a un archivo de miles de líneas no es leer un rango: es mirar el índice.
_ESQUEMA = {
    ".md":   r"^\s{0,3}#{1,6}\s+\S",
    ".markdown": r"^\s{0,3}#{1,6}\s+\S",
    ".py":   r"^\s*(?:async\s+)?(?:def|class)\s+\w+",
    ".js":   r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?"
             r"(?:function\s+\w+|class\s+\w+|const\s+\w+\s*=\s*(?:async\s*)?\()",
    ".jsx":  r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?"
             r"(?:function\s+\w+|class\s+\w+|const\s+\w+\s*=\s*(?:async\s*)?\()",
    ".ts":   r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?"
             r"(?:function\s+\w+|class\s+\w+|interface\s+\w+|type\s+\w+\s*=|"
             r"const\s+\w+\s*=\s*(?:async\s*)?\()",
    ".tsx":  r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?"
             r"(?:function\s+\w+|class\s+\w+|interface\s+\w+|type\s+\w+\s*=|"
             r"const\s+\w+\s*=\s*(?:async\s*)?\()",
    ".php":  r"^\s*(?:abstract\s+|final\s+)?(?:public\s+|private\s+|protected\s+)?"
             r"(?:static\s+)?(?:function|class|interface|trait)\s+\w+",
    ".kt":   r"^\s*(?:@\w+\s+)*(?:public\s+|private\s+|internal\s+|open\s+|"
             r"abstract\s+|override\s+|suspend\s+|data\s+)*"
             r"(?:fun|class|object|interface)\s+\w+",
    ".java": r"^\s*(?:@\w+\s+)*(?:public\s+|private\s+|protected\s+|static\s+|"
             r"final\s+|abstract\s+)*(?:class|interface|enum|record|void|\w+)\s+"
             r"\w+\s*\(",
    ".sql":  r"^\s*(?:CREATE|ALTER|DROP)\s+(?:OR\s+REPLACE\s+)?"
             r"(?:TABLE|VIEW|FUNCTION|PROCEDURE|INDEX|TRIGGER)",
    ".sh":   r"^\s*(?:function\s+)?\w+\s*\(\s*\)\s*\{",
    ".rb":   r"^\s*(?:def|class|module)\s+\w+",
}


def esquema(lugar: Lugar, ruta: str, maximo: int = 300) -> str:
    """
    ÍNDICE del archivo: encabezados de un .md, o firmas (def/class/function/fun)
    de un archivo de código, con su número de línea.

    Es el primer paso natural frente a un archivo largo —antes se resolvía con
    un `grep -n '^#'` por `run`— y lo que dice dónde pedir después el rango.
    """
    import os as _os
    import re as _re
    ext = _os.path.splitext(ruta)[1].lower()
    patron = _ESQUEMA.get(ext)
    texto = _decodificar(_leer_bytes(lugar, ruta))
    lineas = texto.splitlines()
    total = len(lineas)
    if not patron:
        # Sin perfil: los encabezados estilo markdown son la convención más
        # común en texto plano; si no hay ninguno, se dice con todas las letras.
        patron = r"^\s{0,3}#{1,6}\s+\S"
    rx = _re.compile(patron, _re.IGNORECASE if ext == ".sql" else 0)
    encontrados = [(i + 1, l.rstrip())
                   for i, l in enumerate(lineas) if rx.match(l)]
    if not encontrados:
        return (f"{ruta}: {total} líneas, sin encabezados reconocibles para "
                f"'{ext or 'sin extensión'}'. Mirar con leer(desde, hasta), "
                f"cola=N, o buscar_contenido.")
    ancho = len(str(total))
    filas = [f"{str(n).rjust(ancho)}: {t[:140]}" for n, t in encontrados[:maximo]]
    cola = (f"\n... y {len(encontrados) - maximo} entradas más"
            if len(encontrados) > maximo else "")
    return (f"{ruta}: {total} líneas, {len(encontrados)} entradas de esquema.\n"
            + "\n".join(filas) + cola +
            "\n(Para el contenido: leer con desde/hasta sobre el rango que "
            "interese.)")


# --- Lectura de VARIOS archivos en una sola ida y vuelta ---------------------

def _partir_rutas(rutas: str) -> list[str]:
    """Acepta las rutas separadas por saltos de línea, comas o espacios."""
    import re as _re
    crudo = (rutas or "").replace(",", " ").replace("\n", " ")
    # Una ruta CON espacios se pasa entre comillas dobles; el resto se parte por
    # espacios. Así "C:\Mis Documentos\a.txt" sobrevive y `a.py b.py` funciona.
    return [q or s for q, s in _re.findall(r'"([^"]+)"|(\S+)', crudo)]


def leer_varios(lugar: Lugar, rutas: str, max_chars: int = 20000) -> str:
    """
    Devuelve el contenido de VARIOS archivos en UNA sola llamada.

    Razón de ser: con archivos remotos cada ida y vuelta cuesta, y una tool que
    hace exactamente una cosa por llamada empuja a encadenar seis comandos con
    `&&` por `run` —la escotilla sin tipar y con confirmación— solo para ahorrar
    viajes. El incentivo quedaba al revés: lo barato era lo inseguro. En remoto
    esto se resuelve con UN comando que concatena todo con delimitadores.
    """
    archivos = _partir_rutas(rutas)
    if not archivos:
        return "error: no se indicó ninguna ruta."
    if lugar.es_local:
        bloques = []
        for ruta in archivos:
            try:
                texto = _decodificar(_leer_bytes(lugar, ruta))
            except FileNotFoundError:
                bloques.append(f"===== {ruta} =====\n(no existe)")
                continue
            except OSError as e:
                bloques.append(f"===== {ruta} =====\n(error: {e})")
                continue
            bloques.append(f"===== {ruta} =====\n" + _acotar(texto, max_chars))
        return "\n\n".join(bloques)
    # Remoto: un solo comando para todos los archivos.
    lista = " ".join(T.comillas(a) for a in archivos)
    linea = (f"for f in {lista}; do echo \"===== $f =====\"; "
             f"if [ -f \"$f\" ]; then cat \"$f\"; else echo '(no existe)'; fi; "
             f"echo; done")
    r = T.ejecutar(lugar, linea, timeout=60)
    if r.codigo != 0 and not r.salida:
        return f"error: {r.error.strip()}"
    return _acotar(r.salida, max_chars * max(1, len(archivos)))


def _acotar(texto: str, limite: int) -> str:
    if limite <= 0 or len(texto) <= limite:
        return texto
    return (texto[:limite] +
            f"\n...[truncado: {limite} de {len(texto)} chars; "
            f"para el resto, leer ese archivo con desde/hasta o cola]")


def listar_varios(lugar: Lugar, rutas: str) -> str:
    """Contenido de VARIOS directorios en una sola ida y vuelta."""
    dirs = _partir_rutas(rutas)
    if not dirs:
        return "error: no se indicó ninguna ruta."
    if lugar.es_local:
        return "\n\n".join(f"===== {d} =====\n{listar(lugar, d)}" for d in dirs)
    lista = " ".join(T.comillas(d) for d in dirs)
    linea = (f"for d in {lista}; do echo \"===== $d =====\"; "
             f"ls -la \"$d\" 2>&1 | tail -n +2; echo; done")
    r = T.ejecutar(lugar, linea, timeout=60)
    return r.salida if (r.salida or r.codigo == 0) else f"error: {r.error.strip()}"


# --- Escritura simple -------------------------------------------------------

def escribir(lugar: Lugar, ruta: str, contenido: str, eol: str = "auto") -> str:
    """
    Crea o sobrescribe el archivo entero, CONSERVANDO el fin de línea del
    archivo que sobrescribe.

    Un repo con archivos mezclados (uno CRLF, otro LF) obligaba a detectar y
    restaurar el EOL a mano en cada parche, o el archivo cambiaba entero en el
    diff. Ahora `escribir` hace lo mismo que las tools de edición: si el archivo
    existe, el contenido nuevo se normaliza al EOL que ya tenía. Un archivo
    NUEVO se escribe tal como llega. `eol="lf"`/`"crlf"` fuerza uno; `"tal_cual"`
    desactiva la normalización.

    La carpeta destino se crea sola si no existe (local y remoto).
    """
    nota = ""
    eol = (eol or "auto").lower()
    if eol in ("lf", "crlf"):
        destino_eol = "\n" if eol == "lf" else "\r\n"
        nota = f" EOL forzado: {eol.upper()}."
    elif eol == "tal_cual":
        destino_eol = ""
    else:
        destino_eol = ""
        try:
            previo = _decodificar(_leer_bytes(lugar, ruta))
        except (FileNotFoundError, OSError):
            previo = None
        if previo is not None and "\n" in previo:
            destino_eol = _detectar_eol(previo)
            nota = (f" EOL conservado del archivo previo: "
                    f"{'CRLF' if destino_eol == chr(13) + chr(10) else 'LF'}.")
    if destino_eol:
        # Normalizar a LF primero para no duplicar los \r de un contenido mixto.
        contenido = contenido.replace("\r\n", "\n")
        if destino_eol == "\r\n":
            contenido = contenido.replace("\n", "\r\n")
    _escribir_bytes(lugar, ruta, contenido.encode("utf-8"))
    return (f"Escrito: {ruta} ({len(contenido)} chars) en {lugar.nombre}."
            f"{nota}")


def anexar(lugar: Lugar, ruta: str, contenido: str) -> str:
    """Agrega al final sin reescribir todo (lee+concatena+escribe)."""
    try:
        actual = _leer_bytes(lugar, ruta)
    except FileNotFoundError:
        actual = b""
    _escribir_bytes(lugar, ruta, actual + contenido.encode("utf-8"))
    return f"Anexado a {ruta} en {lugar.nombre}"


# --- Backup -----------------------------------------------------------------

# Rotación de backups: sin esto .witral/bak crece sin límite (la fricción del
# uso intensivo). Se conservan los _MAX_BAK_POR_ARCHIVO backups más nuevos de
# CADA archivo, y se podan los de más de _DIAS_BAK días (cota global sobre todo
# el árbol de backups, para archivos que ya no se tocan).
_MAX_BAK_POR_ARCHIVO = 12
_DIAS_BAK = 30


def _glob_seguro(nombre: str) -> str:
    """Escapa los metacaracteres de glob de un nombre de archivo literal."""
    import glob as _glob
    return _glob.escape(nombre)


def _rotar_backups_local(bakdir: Path, sub_dir: Path, nombre_base: str) -> None:
    """Poda backups viejos: por antigüedad (recursivo, todo el árbol de bak) y
    por cantidad (por archivo, en su subcarpeta espejada). Best-effort: cualquier
    error al podar se ignora, nunca frena una edición."""
    try:
        limite = time.time() - _DIAS_BAK * 86400
        for f in bakdir.rglob("*.bak"):
            try:
                if f.stat().st_mtime < limite:
                    f.unlink()
            except Exception:
                pass
        # El ts del nombre es %Y%m%d-%H%M%S => orden lexicográfico = cronológico.
        propios = sorted(sub_dir.glob(_glob_seguro(nombre_base) + ".*.bak"))
        for f in (propios[:-_MAX_BAK_POR_ARCHIVO]
                  if len(propios) > _MAX_BAK_POR_ARCHIVO else []):
            try:
                f.unlink()
            except Exception:
                pass
    except Exception:
        pass


def _rotar_backups_remoto(lugar: Lugar, sub_dir: str, nombre_base: str) -> None:
    """Poda remota best-effort: deja los N backups más nuevos de este archivo en
    su subcarpeta espejada."""
    try:
        patron = f"{sub_dir}/{nombre_base}.*.bak"
        # ls -1t = más nuevo primero; del (_MAX+1)-ésimo en adelante se borran.
        cmd = (f"ls -1t {patron} 2>/dev/null | tail -n +{_MAX_BAK_POR_ARCHIVO + 1} "
               f"| tr '\\n' '\\0' | xargs -0 -r rm -f")
        T.ejecutar(lugar, cmd, timeout=15)
    except Exception:
        pass


def _ruta_espejo_remota(ruta: str) -> str:
    """Ruta relativa saneada (sin leading '/', sin '..') para espejar en bak."""
    partes = [seg for seg in ruta.replace("\\", "/").split("/")
              if seg not in ("", ".", "..")]
    return "/".join(partes) if partes else "archivo"


def _backup(lugar: Lugar, ruta: str, data: bytes) -> str:
    ts = time.strftime("%Y%m%d-%H%M%S")
    if lugar.es_local:
        p = normalizar(lugar.raiz, ruta)
        bakdir = Path(lugar.raiz) / ".witral" / "bak"
        # ESPEJAR la ruta relativa dentro de bak: dos archivos con el mismo
        # nombre en módulos distintos (p. ej. dos SerialMessageParser.kt) ya no
        # comparten namespace de backup; restaurar el correcto es directo.
        try:
            rel = p.resolve().relative_to(Path(lugar.raiz).resolve())
        except Exception:
            rel = Path(p.name)
        sub_dir = bakdir / rel.parent
        sub_dir.mkdir(parents=True, exist_ok=True)
        destino = sub_dir / f"{p.name}.{ts}.bak"
        destino.write_bytes(data)
        _rotar_backups_local(bakdir, sub_dir, p.name)
        return str(destino)
    else:
        # A ~/.witral/bak del lugar (relativo al home remoto, igual que la
        # papelera): NUNCA al lado del archivo, para no ensuciar árboles git.
        # Espejar la ruta relativa, igual que en local.
        bakdir = ".witral/bak"
        rel = _ruta_espejo_remota(ruta)
        destino = f"{bakdir}/{rel}.{ts}.bak"
        sub_dir = destino.rsplit("/", 1)[0]
        nombre = ruta.rstrip("/").split("/")[-1]
        T.ejecutar(lugar, ["mkdir", "-p", sub_dir])
        T.escribir_remoto(lugar, destino, data)
        _rotar_backups_remoto(lugar, sub_dir, nombre)
        return destino


# --- Edición: tipos de operación -------------------------------------------

@dataclass
class EdicionLiteral:
    viejo: str
    nuevo: str


@dataclass
class EdicionLinea:
    desde: int
    hasta: int
    nuevo: str


@dataclass
class EdicionAnclada:
    """
    Edición por rango CON verificación de ancla: antes de reemplazar el rango
    [desde, hasta], comprueba que su contenido actual coincide con 'ancla'
    (ignorando espacios al borde y diferencias de CRLF). Si no coincide, aborta
    sin tocar el archivo. Une la inmunidad a CRLF de la edición por línea con una
    red de seguridad contra perder la cuenta de líneas.
    """
    desde: int
    hasta: int
    ancla: str
    nuevo: str


class EdicionError(Exception):
    pass


def _norm_ancla(s: str) -> list[str]:
    """Normaliza para comparar ancla: por línea, sin espacios al borde, sin vacías al final."""
    lineas = [ln.strip() for ln in s.replace("\r\n", "\n").split("\n")]
    while lineas and lineas[-1] == "":
        lineas.pop()
    return lineas


def _aplicar_ancladas(texto: str, ediciones: list[EdicionAnclada], eol: str) -> str:
    lineas = texto.split(eol)
    total = len(lineas)
    for ed in ediciones:
        if ed.desde < 1 or ed.hasta < ed.desde or ed.hasta > total:
            raise EdicionError(
                f"Rango inválido {ed.desde}-{ed.hasta} (archivo tiene {total} líneas)."
            )
        esperado = _norm_ancla(ed.ancla)
        actual_full = _norm_ancla(eol.join(lineas[ed.desde - 1: ed.hasta]))
        # Ancla PARCIAL, dos formas:
        # (a) con menos líneas que el rango: valida el COMIENZO (las primeras N);
        # (b) con una línea "..." en el medio: valida COMIENZO y FINAL del
        #     rango — para bloques largos (borrar 178 líneas de un conflicto)
        #     sin copiar todo: ancla="<<<<<<< HEAD\n...\n=======".
        if "..." in esperado:
            k = esperado.index("...")
            cabeza, cola = esperado[:k], esperado[k + 1:]
            if "..." in cola:
                raise EdicionError(
                    "El ancla admite UNA sola línea '...' (comienzo ... final).")
            ok = (len(cabeza) + len(cola) <= len(actual_full)
                  and actual_full[:len(cabeza)] == cabeza
                  and (not cola or actual_full[-len(cola):] == cola))
            if not ok:
                vista_esp = cabeza + ["..."] + cola
                vista_act = (actual_full[:max(1, len(cabeza))] + ["..."]
                             + (actual_full[-len(cola):] if cola else []))
                raise EdicionError(
                    f"El ancla (comienzo ... final) no coincide con los bordes "
                    f"del rango {ed.desde}-{ed.hasta} (no se editó nada).\n"
                    f"--- esperado (ancla) ---\n" + "\n".join(vista_esp) +
                    f"\n--- actual (bordes del rango) ---\n" + "\n".join(vista_act)
                    + _pista_escape_unicode(ed.ancla, texto)
                )
        else:
            if 0 < len(esperado) < len(actual_full):
                actual = actual_full[:len(esperado)]
            else:
                actual = actual_full
            if actual != esperado:
                raise EdicionError(
                    f"El ancla no coincide con el inicio del rango {ed.desde}-{ed.hasta} "
                    f"(no se editó nada). El ancla puede ser solo las primeras líneas "
                    f"del rango, pero deben coincidir EN ORDEN desde la línea {ed.desde}.\n"
                    f"--- esperado (ancla) ---\n" + "\n".join(esperado) +
                    f"\n--- actual (inicio del rango) ---\n" + "\n".join(actual)
                    + _pista_escape_unicode(ed.ancla, texto)
                )
    # Reusar la mecánica de líneas: convertir a EdicionLinea ya validadas.
    return _aplicar_lineas(
        texto, [EdicionLinea(e.desde, e.hasta, e.nuevo) for e in ediciones], eol
    )


def _pista_escape_unicode(buscado: str, texto: str) -> str:
    """
    Si 'buscado' tiene un carácter no-ASCII cuya secuencia \\uXXXX literal SÍ
    está en 'texto', devuelve una pista. Caso típico: el archivo (Kotlin/Java/
    JSON) tiene el escape literal `\\u00B7` y el ancla llegó con el carácter `·`
    porque la capa JSON/MCP desescapa los \\uXXXX del input (Witral NO desescapa
    nada). Si no aplica, cadena vacía.
    """
    texto_low = texto.lower()
    for ch in buscado:
        if ord(ch) > 0x7F:
            esc = f"\\u{ord(ch):04x}"
            if esc in texto_low:
                return (
                    f"\n[pista: '{ch}' (U+{ord(ch):04X}) figura en el archivo como "
                    f"el escape literal '{esc}'. La capa JSON/MCP desescapa los "
                    f"\\uXXXX del input, así que tu texto llega con el carácter y no "
                    f"matchea el escape del archivo. Anclar en texto ASCII adyacente, "
                    f"o editar por número de línea sin incluir el escape.]"
                )
    return ""


def _ubicaciones(texto: str, buscado: str, maximo: int = 10) -> str:
    """Líneas donde empieza cada aparición de 'buscado', con la línea entera."""
    lineas = texto.split("\n")
    primera = buscado.split("\n")[0]
    encontradas = []
    pos = texto.find(buscado)
    while pos != -1 and len(encontradas) < maximo:
        nro = texto.count("\n", 0, pos) + 1
        contenido = lineas[nro - 1].strip() if nro - 1 < len(lineas) else primera
        encontradas.append(f"  linea {nro}: {contenido[:100]}")
        pos = texto.find(buscado, pos + 1)
    if pos != -1:
        encontradas.append("  ... (hay más)")
    return "Aparece en:\n" + "\n".join(encontradas)


def _aplicar_literal(texto: str, ed: EdicionLiteral) -> str:
    # Normalizar saltos en ambos lados a LF: el 'texto' ya viene en LF desde
    # editar(), pero el 'viejo'/'nuevo' que llegan podrían traer CRLF. Así la
    # comparación es inmune al tipo de salto de línea.
    viejo = ed.viejo.replace("\r\n", "\n")
    nuevo = ed.nuevo.replace("\r\n", "\n")
    ed = EdicionLiteral(viejo, nuevo)
    n = texto.count(ed.viejo)
    if n == 0:
        # Si 'nuevo' ya está presente, lo más probable es que la edición ya se
        # haya aplicado antes: avisarlo en vez de un seco "no aparece".
        if ed.nuevo and ed.nuevo in texto:
            raise EdicionError(
                "El bloque 'viejo' no aparece, PERO el contenido 'nuevo' ya está "
                "presente en el archivo: probablemente esta edición ya se aplicó. "
                "Verificar con leer_rango antes de reintentar."
            )
        raise EdicionError("El bloque 'viejo' no aparece en el archivo."
                           + _pista_escape_unicode(ed.viejo, texto))
    if n > 1:
        # Decir DÓNDE está cada aparición, no solo cuántas hay: con las líneas a
        # la vista se amplía el contexto (o se elige editar_linea) en un intento
        # y no en tres a ciegas.
        raise EdicionError(
            f"El bloque 'viejo' aparece {n} veces (ambiguo).\n"
            + _ubicaciones(texto, ed.viejo)
            + "\nOpciones: ampliar 'viejo' con una línea de contexto que sea "
              "única, o editar por número de línea con editar_linea(+ancla)."
        )
    return texto.replace(ed.viejo, ed.nuevo, 1)


def _aplicar_lineas(texto: str, ediciones: list[EdicionLinea], eol: str) -> str:
    lineas = texto.split(eol)
    total = len(lineas)
    # Validar rangos.
    for ed in ediciones:
        if ed.desde < 1 or ed.hasta < ed.desde or ed.hasta > total:
            raise EdicionError(
                f"Rango inválido {ed.desde}-{ed.hasta} (archivo tiene {total} líneas)."
            )
    # Aplicar de mayor a menor para no correr índices.
    for ed in sorted(ediciones, key=lambda e: e.desde, reverse=True):
        nuevas = ed.nuevo.split("\n")  # el 'nuevo' viene con \n lógicos
        lineas[ed.desde - 1: ed.hasta] = nuevas
    return eol.join(lineas)


def editar(lugar: Lugar, ruta: str,
           literales: list[EdicionLiteral] | None = None,
           lineas: list[EdicionLinea] | None = None,
           ancladas: list[EdicionAnclada] | None = None) -> str:
    """
    Aplica ediciones a un archivo con validación en dos fases:
      1) Lee, detecta EOL, y valida TODAS las ediciones en memoria. Si algo
         falla, no escribe nada.
      2) Hace backup y escribe el resultado.
    Se pueden combinar literales, por-línea y ancladas en la misma llamada.
    Devuelve un resumen + el fragmento resultante alrededor de la edición.
    """
    literales = literales or []
    lineas = lineas or []
    ancladas = ancladas or []
    if not literales and not lineas and not ancladas:
        raise EdicionError("No se especificó ninguna edición.")

    data = _leer_bytes(lugar, ruta)
    texto = _decodificar(data)
    eol = _detectar_eol(texto)

    # Normalizar a LF SOLO si el archivo usa CRLF: así editar_literal compara
    # contra texto en LF y no falla cuando el archivo tiene CRLF pero el 'viejo'
    # viene en LF (la fricción nº1). Si el archivo ya está en LF (Linux y muchos
    # de Windows) no se toca: cero trabajo extra. La Fase 2 re-aplica el EOL
    # original al escribir, así que los CRLF del archivo se preservan igual.
    if eol == "\r\n":
        texto = texto.replace("\r\n", "\n")

    # Fase 1: validar y construir el resultado en memoria.
    resultado = texto
    for ed in literales:
        resultado = _aplicar_literal(resultado, ed)
    if ancladas:
        # Trabajamos en LF: las funciones internas splitean por "\n", no por el
        # EOL original (que solo se re-aplica al escribir, en la Fase 2).
        resultado = _aplicar_ancladas(resultado, ancladas, "\n")
    if lineas:
        resultado = _aplicar_lineas(resultado, lineas, "\n")

    # Fase 2: backup + escritura, preservando el EOL original.
    bak = _backup(lugar, ruta, data)
    resultado_norm = resultado.replace("\r\n", "\n").replace("\n", eol)
    _escribir_bytes(lugar, ruta, resultado_norm.encode("utf-8"))

    # Contexto post-edición: si hubo edición por rango, mostrar ese tramo
    # (± 2 líneas) ya editado, para verificar en el acto sin un leer_rango aparte.
    extracto = ""
    rangos = [(e.desde, e.hasta) for e in lineas] + \
             [(e.desde, e.hasta) for e in ancladas]
    if rangos:
        nuevas_lineas = resultado_norm.split(eol)
        ini = max(1, min(d for d, _ in rangos) - 2)
        fin = min(len(nuevas_lineas), max(h for _, h in rangos) + 2)
        cuerpo = "\n".join(
            f"{n}\t{nuevas_lineas[n - 1]}" for n in range(ini, fin + 1)
        )
        extracto = f"\n--- resultado ({ini}-{fin}) ---\n{cuerpo}"

    return (
        f"Editado {ruta} en {lugar.nombre} "
        f"({len(literales)} literal(es), {len(lineas)} por-línea, "
        f"{len(ancladas)} anclada(s)). "
        f"EOL preservado: {'CRLF' if eol == chr(13)+chr(10) else 'LF'}. "
        f"Backup: {bak}{extracto}"
    )


def convertir_eol(lugar: Lugar, ruta: str, a: str) -> str:
    """
    Convierte el fin de línea de un archivo entero a LF o CRLF.
    'a' debe ser "lf" o "crlf". Hace backup antes. Reescribe todo el archivo,
    así que en git aparecerá como muchas líneas cambiadas (es lo esperado al
    convertir). Para ediciones normales NO se usa esto: las tools de edición
    preservan el EOL existente.
    """
    objetivo = a.strip().lower()
    if objetivo not in ("lf", "crlf"):
        raise EdicionError("El parámetro 'a' debe ser 'lf' o 'crlf'.")
    nuevo_eol = "\n" if objetivo == "lf" else "\r\n"

    data = _leer_bytes(lugar, ruta)
    texto = _decodificar(data)
    eol_actual = _detectar_eol(texto)

    # Normalizar a LF y luego aplicar el objetivo (maneja archivos mezclados).
    lf = texto.replace("\r\n", "\n")
    resultado = lf.replace("\n", nuevo_eol) if objetivo == "crlf" else lf

    if resultado.encode("utf-8") == data:
        return (f"{ruta} ya estaba en {objetivo.upper()}; no se cambió nada.")

    bak = _backup(lugar, ruta, data)
    _escribir_bytes(lugar, ruta, resultado.encode("utf-8"))
    antes = "CRLF" if eol_actual == "\r\n" else "LF"
    return (f"Convertido {ruta} en {lugar.nombre}: {antes} -> {objetivo.upper()}. "
            f"Backup: {bak}")


# --- Listado / info / carpetas ---------------------------------------------

def listar(lugar: Lugar, ruta: str) -> str:
    if lugar.es_local:
        p = normalizar(lugar.raiz, ruta)
        items = []
        for hijo in sorted(p.iterdir()):
            tipo = "DIR " if hijo.is_dir() else "FILE"
            items.append(f"[{tipo}] {hijo.name}")
        return "\n".join(items) if items else "(vacío)"
    r = T.ejecutar(lugar, ["ls", "-la", ruta])
    return r.salida if r.ok else f"error: {r.error}"


def crear_carpeta(lugar: Lugar, ruta: str) -> str:
    if lugar.es_local:
        p = normalizar(lugar.raiz, ruta)
        p.mkdir(parents=True, exist_ok=True)
        return f"Carpeta creada: {p}"
    r = T.ejecutar(lugar, ["mkdir", "-p", ruta])
    return "ok" if r.ok else f"error: {r.error}"


def mover(lugar: Lugar, origen: str, destino: str) -> str:
    """Mover/renombrar DENTRO de un mismo lugar."""
    if lugar.es_local:
        po = normalizar(lugar.raiz, origen)
        pd = normalizar(lugar.raiz, destino)
        pd.parent.mkdir(parents=True, exist_ok=True)
        po.rename(pd)
        return f"Movido {po} -> {pd}"
    r = T.ejecutar(lugar, ["mv", origen, destino])
    return "ok" if r.ok else f"error: {r.error}"


def borrar(lugar: Lugar, ruta: str) -> str:
    """
    Borra un archivo o carpeta moviéndolo a una papelera dentro de .witral,
    con timestamp (recuperable). No hace borrado definitivo. La carpeta se mueve
    con todo su contenido. Acotado a la raíz del lugar.
    """
    ts = time.strftime("%Y%m%d-%H%M%S")
    if lugar.es_local:
        import shutil
        p = normalizar(lugar.raiz, ruta)
        if not p.exists():
            raise FileNotFoundError(f"No existe: {ruta}")
        papelera = Path(lugar.raiz) / ".witral" / "papelera"
        papelera.mkdir(parents=True, exist_ok=True)
        destino = papelera / f"{p.name}.{ts}"
        shutil.move(str(p), str(destino))
        tipo = "carpeta" if destino.is_dir() else "archivo"
        return f"Borrado ({tipo}) {ruta} -> papelera: {destino}"
    # remoto: mover a ~/.witral/papelera del lugar (relativo al home remoto)
    papelera = ".witral/papelera"
    nombre = ruta.rstrip("/").split("/")[-1]
    destino = f"{papelera}/{nombre}.{ts}"
    cmd = f"mkdir -p {papelera} && mv {_q(ruta)} {_q(destino)}"
    r = T.ejecutar(lugar, cmd)
    return f"Borrado {ruta} -> papelera: {destino}" if r.ok else f"error: {r.error}"


_q = T.comillas  # comilla POSIX: origen único en transporte.comillas


def vaciar_papelera(lugar: Lugar) -> str:
    """Borra DEFINITIVAMENTE el contenido de la papelera del lugar."""
    if lugar.es_local:
        import shutil
        papelera = Path(lugar.raiz) / ".witral" / "papelera"
        if not papelera.exists():
            return "La papelera ya está vacía."
        n = sum(1 for _ in papelera.iterdir())
        shutil.rmtree(papelera)
        papelera.mkdir(parents=True, exist_ok=True)
        return f"Papelera vaciada definitivamente ({n} elemento(s))."
    r = T.ejecutar(lugar, "rm -rf .witral/papelera/* 2>/dev/null; echo ok")
    return "Papelera vaciada." if r.ok else f"error: {r.error}"
