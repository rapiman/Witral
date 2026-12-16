"""
Witral — servidor MCP. Modelo "lugares × acciones".

Punto de entrada con FastMCP (transporte stdio, para Claude Desktop). Cada tool
es una acción que acepta `donde` (lugar). La política de seguridad vive aquí:

- Destino desconocido (no está en config) => no se conecta; se devuelve un
  aviso para que el usuario confirme/agregue el lugar. Nunca conexión a ciegas.
- Operaciones destructivas (SQL que modifica, push, etc.) => requieren el flag
  `confirmado=True`, que el modelo solo debe pasar tras confirmar con el usuario.
- Lugares sensibles (prod) => confirmación reforzada para psql y copiar-hacia.

Cubre el flujo de migraciones (archivos, ssh, copiar, psql) más git, red, adb,
gradle y búsqueda. (El número de tools cambia; verlo con tool_search, no aquí.)
"""

from __future__ import annotations

import re as _re_mod
import time as _time

from mcp.server.fastmcp import FastMCP, Image

from . import config as C
from . import archivos as A
from . import basedatos as DB
from . import copiar as CP
from . import transporte as T
from . import gitops as G
from . import red as R
from . import movil as M
from . import guion as GU
from . import sistema as S
from . import busqueda as B
from . import sintaxis as SX
from . import puerto_serial as PS
from . import trabajos as TR
from . import bitacora as BIT
from . import audio as AU
from . import descompilar as DC
from . import descargas as DE
from .config import DestinoDesconocido
from .seguridad import RutaFueraDeRaiz

mcp = FastMCP("witral")

# --- Llamadas en paralelo (ronda 21) -----------------------------------------
# FastMCP llama a las tools SÍNCRONAS directo dentro del bucle de eventos: una
# tool lenta (un buscar_contenido sobre un árbol enorme, un build síncrono en
# remoto) congelaba al servidor entero y las demás llamadas vencían a los 60 s
# del cliente aunque fueran triviales (se vio con adb_devices). El servidor ya
# recibe los pedidos en paralelo; lo que faltaba era no bloquear el bucle.
#
# Este reemplazo de mcp.tool registra cada tool síncrona envuelta en una
# corrutina que la ejecuta en un hilo. functools.wraps conserva nombre,
# docstring y firma (inspect.signature sigue __wrapped__), así que el esquema
# que ve el cliente no cambia. El nombre del módulo sigue apuntando a la
# función original, síncrona: las pruebas y las llamadas internas no cambian.
# El estado compartido (cache SSH, bitácora) tiene su propio candado.
import functools as _functools
import inspect as _inspect

import anyio as _anyio

_HILOS = _anyio.CapacityLimiter(8)
_tool_fastmcp = mcp.tool


def _tool_en_hilo(*args, **kwargs):
    registrar = _tool_fastmcp(*args, **kwargs)

    def decorar(fn):
        if _inspect.iscoroutinefunction(fn):
            return registrar(fn)

        @_functools.wraps(fn)
        async def en_hilo(*a, **k):
            return await _anyio.to_thread.run_sync(
                _functools.partial(fn, *a, **k), limiter=_HILOS)

        registrar(en_hilo)
        return fn

    return decorar


mcp.tool = _tool_en_hilo

_cfg = C.cargar()


def _aviso_config() -> str:
    """Banner de config rota, o cadena vacía si todo bien."""
    if _cfg.error_config:
        return (
            "⚠️  CONFIG CON ERRORES — Witral arrancó solo con el lugar 'local'.\n"
            f"{_cfg.error_config}\n"
            "Corregir el archivo y reiniciar para recuperar los demás lugares "
            "e identidades.\n\n"
        )
    return ""


def _resolver(donde: str | None):
    """Resuelve un lugar o devuelve (None, aviso) si es destino desconocido."""
    try:
        return _cfg.resolver(donde), None
    except DestinoDesconocido as e:
        # Si la config está rota, ese es el motivo real de que falte el lugar.
        if _cfg.error_config and donde not in (None, C.LOCAL):
            return None, (
                _aviso_config() +
                f"Por eso el lugar '{donde}' no está disponible."
            )
        return None, (
            f"DESTINO DESCONOCIDO: '{donde}'. {e}\n"
            f"No se conectó. Confirmar con el usuario y agregar el lugar a la "
            f"config antes de reintentar."
        )


def _raiz_local() -> str | None:
    """Raíz del lugar local: donde vive la bitácora, sea cual sea el destino."""
    try:
        return _cfg.resolver(C.LOCAL).raiz
    except Exception:
        return None


_MAX_SALIDA = 40000  # tope global de chars por bloque de salida


def _truncar(texto: str, limite: int = _MAX_SALIDA) -> str:
    """Trunca con aviso explícito (salidas gigantes atascan el transporte MCP)."""
    if limite <= 0 or len(texto) <= limite:
        return texto
    return (texto[:limite] +
            f"\n...[truncado: mostrando {limite} de {len(texto)} chars; "
            f"acotar la salida del comando, o volcarla a un archivo y "
            f"leerla por rangos]")


def _fmt(r: T.Resultado, max_salida: int = _MAX_SALIDA) -> str:
    """Formatea un Resultado de comando para devolver al modelo."""
    out = f"[código {r.codigo}]\n{_truncar(r.salida, max_salida)}"
    if r.error:
        out += "\n--- stderr ---\n" + _truncar(r.error, max_salida)
    return out


# --- Lugares ----------------------------------------------------------------

@mcp.tool()
def lugares() -> str:
    """Lista los lugares definidos (local + remotos). No expone secretos."""
    out = []
    for nombre in _cfg.nombres:
        lg = _cfg.resolver(nombre)
        tipo = "local" if lg.es_local else "remoto"
        sens = " [sensible]" if lg.sensible else ""
        out.append(f"- {nombre} ({tipo}){sens}")
    return _aviso_config() + "\n".join(out)


# --- Archivos ---------------------------------------------------------------

@mcp.tool()
def leer(archivo: str, desde: int = 0, hasta: int = 0, donde: str = "local",
         cola: int = 0, esquema: bool = False) -> str:
    """
    Lee un archivo. Sin desde/hasta: archivo completo (chicos). Con desde/hasta:
    solo ese rango de líneas, numeradas (forma correcta de mirar archivos
    grandes). Con cola=N: las últimas N líneas (logs, resultados). Autodefensa:
    un archivo grande leído sin rango no se vuelca entero — se devuelve el
    comienzo + totales + cómo seguir (rango, cola o buscar_contenido).

    **esquema=True: el ÍNDICE del archivo, no su contenido.** Encabezados de un
    .md, o firmas (def/class/function/fun/interface) de un archivo de código,
    con su número de línea. Frente a un archivo de miles de líneas, lo primero
    que se quiere no es un rango sino el índice — y es el índice el que dice qué
    rango pedir después. Reemplaza el `grep -n '^#'` por run.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        if esquema:
            return A.esquema(lg, archivo)
        if cola:
            return A.leer_cola(lg, archivo, cola)
        if desde or hasta:
            return A.leer_rango(lg, archivo, desde, hasta)
        texto = A.leer(lg, archivo)
        if len(texto) > _MAX_SALIDA:
            lineas = texto.count("\n") + 1
            corte = texto[:_MAX_SALIDA]
            hasta_linea = corte.count("\n") + 1
            return (corte +
                    f"\n...[autodefensa: el archivo tiene {lineas} líneas / "
                    f"{len(texto)} chars; se muestran ~{hasta_linea} líneas. "
                    f"Seguir con desde/hasta (rango), cola=N (final) o "
                    f"buscar_contenido (grep)]")
        return texto
    except (RutaFueraDeRaiz, FileNotFoundError, ValueError) as e:
        return f"error: {e}"


@mcp.tool()
def verificar_sintaxis(archivo: str, donde: str = "local") -> str:
    """
    Verifica la sintaxis de un archivo en dos capas:
    1) UNIVERSAL (siempre, todos los lenguajes): balance de ()[]{}, comillas y
       comentarios sin cerrar, ignorando strings y comentarios. Atrapa el error
       de edición más común. Funciona en local y remoto.
    2) NATIVA: chequeo real con el verificador del lenguaje (node --check,
       py_compile, php -l, gcc -fsyntax-only, perl -c, ruby -c). Corre tanto en
       local como EN EL LUGAR REMOTO por SSH (ronda 17): los binarios suelen
       estar instalados en el servidor, así que ahí también se usa el chequeo
       bueno y no solo el balance de delimitadores.
       Para TIPOS de TypeScript, ver verificar_tipos (un .ts suelto no alcanza).
    Reconoce: kt, kts, java, c, h, cpp, js, jsx, ts, php, py, sql, html, xml,
    css, sh, rb, pl. No reemplaza al compilador: es una red rápida antes de
    mover o compilar.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _verificar_sintaxis_texto(lg, archivo)


@mcp.tool()
def leer_varios(archivos: str, donde: str = "local",
                max_chars: int = 20000) -> str:
    """
    Lee VARIOS archivos en UNA sola llamada. 'archivos': rutas separadas por
    espacios, comas o saltos de línea (una ruta con espacios va entre comillas
    dobles).

    Por qué existe: con archivos remotos cada ida y vuelta cuesta, y una tool
    que hace exactamente una cosa por llamada empuja a encadenar seis comandos
    con && por `run` —la escotilla sin tipar, la que pide confirmación— solo
    para ahorrar viajes. El incentivo quedaba al revés: lo barato terminaba
    siendo lo inseguro. En remoto esto resuelve todo con UN comando.
    Cada archivo llega precedido de `===== ruta =====`. Solo lectura.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return _truncar(A.leer_varios(lg, archivos, max_chars))
    except (RutaFueraDeRaiz, FileNotFoundError, ValueError) as e:
        return f"error: {e}"


@mcp.tool()
def verificar_tipos(proyecto: str, donde: str = "local") -> str:
    """
    Chequeo de TIPOS de un proyecto TypeScript: `tsc --noEmit` sobre la carpeta
    que tiene el tsconfig.json, en el lugar indicado.

    Existe por un agujero concreto: un `npm run build` puede devolver 0 con
    errores de TypeScript adentro (según el bundler, los tipos ni se miran), así
    que "el build pasó" no significa "compila". `tsc --noEmit` sí falla, y como
    corre con el tsconfig del proyecto no tiene los falsos positivos de
    verificar un .ts suelto (donde cada import propio sale como módulo no
    encontrado). Solo lectura, no escribe nada. Puede tardar: se corre con tope
    amplio, y si el proyecto es grande conviene lanzarlo con run_async.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        r = SX.tsc_proyecto(lg, proyecto)
    except T.TransporteError as e:
        return f"error: {e}"
    if r is None:
        return (f"No hay `tsc` disponible en {donde} (ni global ni en "
                f"node_modules del proyecto). Instalarlo ahí, o correr "
                f"`npx tsc --noEmit -p {proyecto}` por run.")
    ok, salida = r
    if ok:
        return f"tsc --noEmit sobre {proyecto} en {donde}: SIN errores de tipos."
    return (f"tsc --noEmit sobre {proyecto} en {donde}: ERRORES de tipos.\n"
            + _truncar(salida, 20000))


def _verificar_sintaxis_texto(lg, archivo: str) -> str:
    """Cuerpo de verificar_sintaxis con el lugar ya resuelto (reusable)."""
    import os
    ext = os.path.splitext(archivo)[1].lower()
    lang = SX.EXTENSIONES.get(ext)
    if not lang:
        return (f"No tengo perfil de sintaxis para '{ext}'. "
                f"Extensiones soportadas: {', '.join(sorted(SX.EXTENSIONES))}.")
    # Leer el texto (local o remoto).
    try:
        texto = A.leer(lg, archivo)
    except (RutaFueraDeRaiz, FileNotFoundError) as e:
        return f"error: {e}"

    # Capa 1: universal.
    hallazgos = SX.revisar_balance(texto, lang)
    partes = [f"Lenguaje: {lang.nombre}"]
    if hallazgos:
        partes.append("CAPA UNIVERSAL — problemas de balance:")
        for h in hallazgos[:20]:
            partes.append(f"  línea {h.linea}, col {h.columna}: {h.mensaje}")
    else:
        partes.append("CAPA UNIVERSAL — balance OK.")

    # Capa 2a: validación por librería Python (JSON/YAML/TOML). Opera sobre el
    # texto, así que funciona local Y remoto.
    lib = SX.validar_por_libreria(ext, texto)
    if lib is not None:
        ok, detalle = lib
        if ok:
            partes.append(f"CAPA NATIVA — {detalle}")
        else:
            partes.append("CAPA NATIVA — errores:")
            partes.append(detalle)
        return "\n".join(partes)
    if ext in SX.LIBRERIA:
        # Es un formato de datos pero la librería no está (yaml/toml).
        partes.append(
            f"CAPA NATIVA — librería para {ext} no disponible (solo capa universal).")
        return "\n".join(partes)

    # Capa 2b: nativa por binario (solo local, si está instalado).
    if lg.es_local:
        from .seguridad import normalizar
        ruta_abs = str(normalizar(lg.raiz, archivo))
        nat = SX.correr_nativo(ext, ruta_abs)
        if nat is None:
            bin_falta = SX.NATIVOS.get(ext)
            # Honestidad ante todo: un "balance OK" solo se lee tranquilizador
            # si no se aclara qué NO cubre. Los errores reales de una sesión de
            # Kotlin (referencias sin resolver, campos borrados, falta de
            # suspend) son invisibles para el balance de delimitadores.
            que_no_ve = (
                "ATENCION: el 'balance OK' de arriba SOLO cubre delimitadores — NO "
                "detecta referencias sin resolver, imports faltantes, tipos, "
                "campos borrados ni suspend/when; eso solo lo ve el compilador. "
                "Mitigación: buscar_contenido del símbolo tocado para enumerar "
                "todos sus usos.")
            if bin_falta:
                partes.append(
                    f"CAPA NATIVA — '{bin_falta.binario}' no está instalado; "
                    f"sin verificación nativa para {ext}. {que_no_ve}")
            else:
                partes.append(
                    f"CAPA NATIVA — no hay verificador nativo para {ext}. "
                    f"{que_no_ve}")
        else:
            ok, salida = nat
            if ok:
                partes.append("CAPA NATIVA — sintaxis OK.")
            else:
                partes.append("CAPA NATIVA — errores:")
                partes.append(salida or "(sin detalle)")
    else:
        # REMOTO: la capa nativa corre EN EL LUGAR (ronda 17). php, node y tsc
        # suelen estar instalados justo ahí, así que degradar a la capa
        # universal era quedarse con la menos útil de las dos donde había con
        # qué hacer la buena.
        nat = SX.correr_nativo_remoto(lg, ext, archivo)
        if nat is None:
            v = SX.NATIVOS.get(ext)
            falta = (f"'{v.binario}' no está instalado en {lg.nombre}"
                     if v else f"no hay verificador nativo para {ext}")
            partes.append(
                f"CAPA NATIVA — {falta}; solo capa universal. ATENCION: el "
                f"'balance OK' cubre SOLO delimitadores — no ve referencias sin "
                f"resolver, imports faltantes ni tipos.")
        else:
            ok, salida = nat
            partes.append("CAPA NATIVA — sintaxis OK." if ok
                          else "CAPA NATIVA — errores:")
            if not ok:
                partes.append(salida or "(sin detalle)")

    return "\n".join(partes)


@mcp.tool()
def escribir(archivo: str, contenido: str, donde: str = "local",
             eol: str = "auto") -> str:
    """
    Crea o sobrescribe un archivo entero (chicos o nuevos).

    La CARPETA DESTINO se crea sola si no existe, en local y en remoto (antes
    solo en local: en remoto fallaba con "[Errno 2] No such file", un mensaje
    que ni siquiera decía que el problema era la carpeta).

    El FIN DE LÍNEA del archivo que se sobrescribe se CONSERVA: en un repo con
    archivos mezclados (uno CRLF, otro LF) ya no hay que detectarlo y
    restaurarlo a mano en cada parche. Un archivo nuevo se escribe tal como
    llega. 'eol' fuerza "lf" o "crlf"; "tal_cual" desactiva la normalización.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return A.escribir(lg, archivo, contenido, eol)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


@mcp.tool()
def subir_b64(archivo: str, contenido_b64: str, donde: str = "local",
              anexar_trozo: bool = False) -> str:
    """
    Escribe BYTES (decodificados de base64) en un archivo del lugar. Es el
    puente para traer contenido binario o grande desde afuera (p. ej. desde el
    sandbox de análisis de Claude) sin pelear con el escapado de texto JSON.
    Con anexar_trozo=True agrega al final del archivo: subir archivos grandes
    en trozos de ~100-200 KB de base64 por llamada. Acepta base64 con o sin
    saltos de línea.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return A.subir_b64(lg, archivo, contenido_b64, anexar_trozo)
    except (RutaFueraDeRaiz, A.EdicionError) as e:
        return f"error: {e}"


@mcp.tool()
def anexar(archivo: str, contenido: str, donde: str = "local") -> str:
    """Agrega contenido al final de un archivo sin reescribirlo entero."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return A.anexar(lg, archivo, contenido)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


@mcp.tool()
def convertir_eol(archivo: str, a: str, donde: str = "local") -> str:
    """
    Convierte el fin de línea de un archivo entero a LF o CRLF ('a'="lf"|"crlf").
    Útil para pasar archivos clonados en Windows (CRLF) a LF para proyectos
    Linux, o limpiar saltos mezclados. Hace backup. ATENCION: reescribe todo el
    archivo, así que en git aparece como muchas líneas cambiadas (es esperado).
    Para editar contenido NO se usa esto; las tools de edición preservan el EOL.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return A.convertir_eol(lg, archivo, a)
    except (RutaFueraDeRaiz, FileNotFoundError, A.EdicionError) as e:
        return f"error: {e}"


@mcp.tool()
def editar_literal(archivo: str, viejo: str = "", nuevo: str = "",
                   verificar: bool = False, donde: str = "local",
                   buscar: str = "", reemplazar: str = "") -> str:
    """
    Reemplaza una ocurrencia EXACTA y única de 'viejo' por 'nuevo'. Falla si no
    aparece o aparece más de una vez (y ahí dice EN QUÉ LÍNEAS está cada una).
    Backup automático, EOL del archivo preservado.

    ALIAS: 'buscar'/'reemplazar' se aceptan como sinónimos de 'viejo'/'nuevo'.
    Son los nombres que uno prueba primero, y antes devolvían un volcado crudo
    de validación en vez de una edición — una llamada perdida por adivinar mal
    un nombre. Mismo criterio que `buscar_nombre`, que acepta `proyecto` por
    `objetivo`.

    Con 'verificar'=True corre verificar_sintaxis tras editar y agrega el
    resultado en la misma respuesta (al editar código, ahorra una llamada).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    viejo = viejo or buscar
    nuevo = nuevo if nuevo != "" else reemplazar
    if not viejo:
        return ("Falta el texto a reemplazar: 'viejo' (o su alias 'buscar'). "
                "Los parámetros son editar_literal(archivo, viejo, nuevo); "
                "'buscar'/'reemplazar' funcionan igual.")
    try:
        res = A.editar(lg, archivo, literales=[A.EdicionLiteral(viejo, nuevo)])
    except (RutaFueraDeRaiz, FileNotFoundError, A.EdicionError) as e:
        return f"error: {e}"
    if verificar:
        res += "\n\n=== verificar_sintaxis ===\n" + _verificar_sintaxis_texto(lg, archivo)
    return res


@mcp.tool()
def editar_linea(archivo: str, desde: int = 0, hasta: int = 0, nuevo: str = "",
                 ancla: str = "", verificar: bool = False, linea: int = 0,
                 donde: str = "local") -> str:
    """
    Reemplaza el rango de líneas [desde, hasta] por 'nuevo'. Inmune a CRLF/
    whitespace. Backup automático y devuelve el fragmento resultante para
    verificar en el acto.

    UNA SOLA LÍNEA: pasar 'linea=N' (alias cómodo de desde=hasta=N), o bien 'desde'
    y omitir 'hasta' (toma el valor de 'desde'). Para vaciar/borrar una línea, dejar
    'nuevo'="" (o pasar varias líneas en 'nuevo' con \\n para expandir el rango).

    PARÁMETRO 'ancla' (muy recomendado): si se pasa con el contenido que
    ESPERÁS que tengan esas líneas, la edición se aplica SOLO si coincide
    (comparación inmune a CRLF/espacios); si no coincide, aborta sin tocar el
    archivo y muestra esperado vs encontrado. Es la red de seguridad contra
    perder la cuenta de líneas. Sin 'ancla', edita el rango directo confiando
    en los números. Usar leer con rango antes para ubicar las líneas.
    El ancla puede ser PARCIAL: con menos líneas que el rango valida solo el
    COMIENZO; y con una línea "..." en el medio (ej. "primera\\n...\\núltima")
    valida COMIENZO y FINAL — ideal para borrar bloques largos (nuevo="") sin
    copiar las N líneas del rango: cubre el riesgo de desfase con dos líneas.

    PARÁMETRO 'verificar': si True, tras editar corre verificar_sintaxis sobre
    el archivo y agrega el resultado (ahorra una llamada aparte al editar código).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    # 'linea' es el alias cómodo para una sola línea (desde=hasta=linea): evita
    # el error de schema al llamar con linea=N esperando editar esa línea.
    if linea > 0:
        desde = hasta = linea
    if desde <= 0:
        return ("Indicar 'linea' (una sola línea) o 'desde'/'hasta' (rango). "
                "Ej.: linea=33, nuevo=\"...\".")
    if hasta <= 0:
        hasta = desde  # una sola línea: hasta = desde
    try:
        if ancla:
            res = A.editar(lg, archivo,
                           ancladas=[A.EdicionAnclada(desde, hasta, ancla, nuevo)])
        else:
            res = A.editar(lg, archivo, lineas=[A.EdicionLinea(desde, hasta, nuevo)])
    except (RutaFueraDeRaiz, FileNotFoundError, A.EdicionError) as e:
        return f"error: {e}"
    if verificar:
        res += "\n\n=== verificar_sintaxis ===\n" + _verificar_sintaxis_texto(lg, archivo)
    return res


@mcp.tool()
def listar(ruta: str = ".", donde: str = "local") -> str:  # noqa: D401
    """
    Lista el contenido de un directorio. Acepta VARIAS rutas separadas por
    espacios o comas: en remoto se resuelven con UNA sola ida y vuelta, en vez
    de una llamada por carpeta (que es lo que empujaba a encadenar `ls` por
    `run`). Una ruta con espacios va entre comillas dobles.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        # VARIAS rutas en una llamada (separadas por espacios o comas): en
        # remoto se resuelven con un solo comando, en vez de una ida y vuelta
        # por carpeta.
        if len(A._partir_rutas(ruta)) > 1:
            return _truncar(A.listar_varios(lg, ruta))
        return A.listar(lg, ruta)
    except (RutaFueraDeRaiz, FileNotFoundError) as e:
        return f"error: {e}"


@mcp.tool()
def crear_carpeta(ruta: str, donde: str = "local") -> str:
    """Crea una carpeta (y sus padres)."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return A.crear_carpeta(lg, ruta)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


@mcp.tool()
def mover(origen: str, destino: str, donde: str = "local") -> str:
    """Mueve o renombra DENTRO de un mismo lugar (para cruzar lugares: copiar)."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return A.mover(lg, origen, destino)
    except (RutaFueraDeRaiz, FileNotFoundError) as e:
        return f"error: {e}"


@mcp.tool()
def borrar(ruta: str, donde: str = "local", confirmado: bool = False) -> str:
    """
    Borra un archivo o carpeta moviéndolo a la papelera (.witral/papelera) con
    timestamp; es recuperable, no definitivo. DESTRUCTIVO => requiere
    confirmado=True. La carpeta se borra con todo su contenido.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not confirmado:
        return (
            f"CONFIRMACIÓN REQUERIDA: se va a borrar '{ruta}' en '{donde}'.\n"
            f"Va a la papelera (recuperable), pero confirmar con el usuario y "
            f"reintentar con confirmado=True."
        )
    try:
        return A.borrar(lg, ruta)
    except (RutaFueraDeRaiz, FileNotFoundError) as e:
        return f"error: {e}"


@mcp.tool()
def vaciar_papelera(donde: str = "local", confirmado: bool = False) -> str:
    """
    Vacía DEFINITIVAMENTE la papelera de un lugar (esto sí es irreversible).
    Requiere confirmado=True.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not confirmado:
        return (
            f"CONFIRMACIÓN REQUERIDA: vaciar la papelera de '{donde}' es "
            f"DEFINITIVO e irreversible. Confirmar con el usuario y reintentar "
            f"con confirmado=True."
        )
    try:
        return A.vaciar_papelera(lg)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


# --- Mover entre lugares ----------------------------------------------------

@mcp.tool()
def copiar(origen: str = "", destino: str = "", origen_ruta: str = "",
           destino_lugar: str = "", destino_ruta: str = "",
           origen_lugar: str = "local", confirmado: bool = False) -> str:
    """
    Copia un archivo entre dos lugares (SFTP). Dos formas de indicar los extremos:

    - COMPACTA (recomendada): origen="local:miapp/web/app.py",
      destino="wedwed:/srv/app/app.py". El prefijo antes del ':' es el lugar
      (debe ser un lugar conocido; si no hay prefijo de lugar válido —p. ej.
      'C:\\...' o '/srv/...'— se asume el lugar 'local' y todo es la ruta).
    - EXPLÍCITA (compatibilidad): origen_ruta + origen_lugar +
      destino_lugar + destino_ruta.

    Copiar HACIA un lugar sensible (prod) requiere confirmado=True tras
    confirmar con el usuario.
    """
    # Forma compacta: si se dan, sobreescriben a los parámetros explícitos.
    if origen:
        origen_lugar, origen_ruta = CP.partir_lugar_ruta(origen, _cfg.nombres)
    if destino:
        destino_lugar, destino_ruta = CP.partir_lugar_ruta(destino, _cfg.nombres)
    if not origen_ruta or not destino_lugar or not destino_ruta:
        return ("Faltan datos de la copia. Usar la forma compacta "
                "(origen=\"lugar:ruta\", destino=\"lugar:ruta\") o la explícita "
                "(origen_ruta, destino_lugar, destino_ruta).")
    d, aviso = _resolver(destino_lugar)
    if aviso:
        return aviso
    o, aviso = _resolver(origen_lugar)
    if aviso:
        return aviso
    if d.sensible and not confirmado:
        return (
            f"CONFIRMACIÓN REQUERIDA: se va a copiar hacia '{destino_lugar}' "
            f"(sensible). Mostrar al usuario qué archivo ({origen_ruta}) y a qué "
            f"ruta ({destino_ruta}), y reintentar con confirmado=True."
        )
    try:
        return CP.copiar(_cfg, origen_lugar, origen_ruta, destino_lugar, destino_ruta)
    except (RutaFueraDeRaiz, FileNotFoundError, T.TransporteError) as e:
        return f"error: {e}"


@mcp.tool()
def sincronizar(origen: str, destino: str, excluir: str = "",
                borrar: bool = True, seco: bool = False,
                confirmado: bool = False) -> str:
    """
    Sincroniza un ÁRBOL entre dos rutas del MISMO lugar unix (rsync -a): el
    patrón real de un despliegue web, repo -> webroot con varios excludes.
    `desplegar` cubre UN archivo; esto cubre el árbol.

    origen/destino en forma compacta `lugar:ruta` (o rutas del mismo lugar).
    Al origen se le fuerza la barra final, así que siempre se sincroniza el
    CONTENIDO del directorio — la variante sin barra, que mete el directorio
    adentro del destino, casi nunca es la buscada y el error se descubre tarde.
    'excluir': patrones separados por espacios (ej. ".git node_modules
    images/uploads").

    EL BORRADO NO CORRE A CIEGAS. Con borrar=True (por defecto, el --delete) y
    sin confirmado=True, se hace un ENSAYO y se devuelve la lista EXACTA de lo
    que se borraría en el destino: la decisión se toma mirando los archivos, no
    releyendo el comando. Recién con confirmado=True se ejecuta. seco=True
    fuerza el ensayo aunque haya confirmación; borrar=False sincroniza sin
    borrar nada.
    """
    if _cfg.error_config:
        return _aviso_config()
    patrones = [p for p in (excluir or "").split() if p]
    try:
        return CP.sincronizar(_cfg, origen, destino, patrones, borrar, seco,
                              confirmado)
    except DestinoDesconocido as e:
        return f"DESTINO DESCONOCIDO: {e}"
    except (RutaFueraDeRaiz, T.TransporteError) as e:
        return f"error: {e}"


@mcp.tool()
def desplegar(origen: str, destino: str, servicio: str = "",
              prueba_url: str = "", espera: float = 3.0,
              confirmado: bool = False) -> str:
    """
    Despliegue en UNA pasada: copia un archivo al server, reinicia un servicio y
    hace una prueba de humo HTTP. Combina el patrón más repetido
    (copiar -> restart -> esperar -> curl) en una sola llamada.

    origen/destino: forma compacta 'lugar:ruta' (como copiar). Ej.:
      origen="local:miapp/web/app.py", destino="dev:/srv/app/app.py".
      El servicio y la prueba de humo corren en el lugar de DESTINO.
    servicio: servicio a reiniciar en el destino (vacío = no reinicia).
    prueba_url: si se da, tras 'espera' segundos hace GET y reporta el status
      (curl DESDE el lugar de destino: sirve para endpoints en localhost del
      server). espera: segundos entre restart y prueba de humo (tope 30).

    Escribe en un server y reinicia un servicio => requiere confirmado=True;
    reforzado si el destino es sensible. Si un paso falla, corta y lo reporta.
    """
    import time as _time
    origen_lugar, origen_ruta = CP.partir_lugar_ruta(origen, _cfg.nombres)
    destino_lugar, destino_ruta = CP.partir_lugar_ruta(destino, _cfg.nombres)
    if not origen_ruta or not destino_lugar or not destino_ruta:
        return ("Faltan datos. Usar origen=\"lugar:ruta\" y destino=\"lugar:ruta\" "
                "(ej. destino=\"dev:/srv/app/app.py\").")
    d, aviso = _resolver(destino_lugar)
    if aviso:
        return aviso
    o, aviso = _resolver(origen_lugar)
    if aviso:
        return aviso
    if not confirmado:
        extra = " (LUGAR SENSIBLE)" if d.sensible else ""
        pasos = [f"1) copiar {origen_lugar}:{origen_ruta} -> "
                 f"{destino_lugar}:{destino_ruta}"]
        if servicio:
            pasos.append(f"2) reiniciar servicio '{servicio}' en {destino_lugar}")
        if prueba_url:
            pasos.append(f"3) esperar {espera}s y probar {prueba_url}")
        return (f"CONFIRMACIÓN REQUERIDA: desplegar en '{destino_lugar}'{extra}.\n"
                + "\n".join(pasos) +
                "\nConfirmar con el usuario y reintentar con confirmado=True.")
    partes = []
    # 1) copiar (si falla, se aborta: no tiene sentido reiniciar con lo viejo).
    try:
        r_copia = CP.copiar(_cfg, origen_lugar, origen_ruta,
                            destino_lugar, destino_ruta)
        partes.append("COPIA: " + r_copia)
    except (RutaFueraDeRaiz, FileNotFoundError, T.TransporteError) as e:
        return f"DESPLIEGUE ABORTADO en la copia: {e}"
    # 2) restart.
    if servicio:
        rs = S.servicio(d, "restart", servicio)
        partes.append(f"RESTART ({servicio}):\n{_fmt(rs)}")
        if not rs.ok:
            partes.append("⚠️  el restart devolvió error: revisar antes de "
                          "confiar en la prueba de humo.")
    # 3) prueba de humo.
    if prueba_url:
        espera_cap = max(0.0, min(float(espera), 30.0))
        if espera_cap:
            _time.sleep(espera_cap)
        prueba = R.http_request(prueba_url, "GET", None, None, lugar=d,
                                max_salida=2000)
        partes.append(f"PRUEBA DE HUMO {prueba_url}:\n{prueba}")
    return "\n\n".join(partes)


# --- Ejecución de comandos (run) --------------------------------------------

# Prefijos de comando claramente de SOLO LECTURA. Si TODO el comando se compone
# de estos (encadenados con &&, || o ;, o en tubería con |, sin redirecciones/
# sustitución/background), `run` NO pide confirmación: ahorra una vuelta en
# vistazos como `git status --porcelain && git log --oneline -3` o
# `grep error a.log | head`.
# `git branch` y `env` NO van acá: se aceptan solo en sus formas que listan
# (ver _segmento_lectura), porque `git branch -D x` borra y `env X=1 cmd` ejecuta.
_RUN_LECTURA = (
    "git status", "git log", "git diff", "git show",
    "git remote -v", "git remote show", "git rev-parse", "git describe",
    "git config --get", "git config --list",
    "ls", "dir", "cat", "type", "findstr", "grep", "rg", "head", "tail",
    "wc", "echo", "pwd", "cd", "whoami", "hostname", "date", "where", "which",
    "tree", "stat", "du", "df", "printenv",
    "md5sum", "sha1sum", "sha256sum",
)

# Únicas opciones con las que `git branch` solo LISTA. Cualquier otra forma
# (-d/-D/-m/-c/-f, un nombre de rama, etc.) pide confirmación.
_GIT_BRANCH_LISTA = frozenset((
    "-a", "--all", "-r", "--remotes", "-v", "-vv", "--verbose",
    "--show-current", "--list", "-l",
))


def _partir_lectura(c: str, windows: bool) -> list[str] | None:
    """
    Parte 'c' en segmentos por &&, ||, ; y | respetando comillas. Devuelve None
    si aparece algo que impide garantizar solo lectura: redirección (`>`/`<`),
    sustitución (`` ` ``/`$(`/`${`), `&` de fondo, comilla sin cerrar, o un
    escape que cambie dónde empiezan/terminan las comillas.

    Las comillas se leen como las lee el shell del lugar, y ante la duda se
    asume lo MENOS protegido: en Windows (cmd) solo las dobles agrupan y no hay
    escape con `\\`; el `^` (escape de cmd) y el `(` suelto (subexpresión de
    PowerShell) descalifican. En unix agrupan simples y dobles, `\\` escapa
    dentro de dobles, y un `\\` FUERA de comillas descalifica.
    """
    if windows and "^" in c:
        return None
    segs: list[str] = []
    act: list[str] = []
    q = ""
    i, n = 0, len(c)
    while i < n:
        ch = c[i]
        par = c[i:i + 2]
        # Sustitución de comandos: se expande también dentro de comillas dobles.
        if ch == "`" or par in ("$(", "${"):
            return None
        if q:
            if ch == "\\" and q == '"' and not windows and i + 1 < n:
                act.append(par)
                i += 2
                continue
            if ch == q:
                q = ""
            act.append(ch)
            i += 1
            continue
        if ch == '"' or (ch == "'" and not windows):
            q = ch
            act.append(ch)
            i += 1
            continue
        if ch in "><":
            return None
        if ch == "\\" and not windows:
            return None
        if ch == "(" and windows:
            return None
        if ch == "&" and par != "&&":
            return None
        if ch in "&|;":
            segs.append("".join(act))
            act = []
            i += 2 if par in ("&&", "||") else 1
            continue
        act.append(ch)
        i += 1
    if q:
        return None
    segs.append("".join(act))
    return [s.strip() for s in segs if s.strip()]


def _segmento_lectura(seg: str) -> bool:
    """True si UN segmento (sin separadores) es claramente de solo lectura."""
    low = seg.lower()
    tokens = [t.strip("'\"") for t in low.split()]
    if tokens == ["env"]:
        return True
    if tokens[:2] == ["git", "branch"]:
        return all(t in _GIT_BRANCH_LISTA for t in tokens[2:])
    if tokens[:1] == ["git"] and any(t.startswith("--ou") for t in tokens):
        return False  # --output=archivo (o su abreviatura) ESCRIBE un archivo
    return any(low == p or low.startswith(p + " ") for p in _RUN_LECTURA)


def _es_solo_lectura(comando: str, windows: bool = False) -> bool:
    """
    True si 'comando' es claramente de solo lectura y seguro de correr sin
    confirmación: cada segmento (separado por &&, ||, ; o tubería |) es de
    lectura según _segmento_lectura, y no hay redirecciones (`>`/`<`),
    sustitución de comandos (`` ` ``/`$(`) ni background (`&` suelto) fuera de
    comillas. 'windows' indica cómo lee las comillas el shell del lugar.
    Conservador a propósito: lo que no se puede garantizar pide confirmación.
    """
    c = comando.strip()
    if not c or "\n" in c:
        return False
    segmentos = _partir_lectura(c, windows)
    if not segmentos:
        return False
    return all(_segmento_lectura(s) for s in segmentos)


def _a_powershell(comando: str, progreso: bool = False) -> str:
    """Envuelve el comando para PowerShell vía -EncodedCommand (base64 de
    UTF-16LE): se escribe en sintaxis PowerShell normal y viaja intacto, sin
    peleas de escapado con cmd.

    Sin 'progreso' (por defecto) se antepone $ProgressPreference =
    'SilentlyContinue'. Con la salida redirigida, PowerShell serializa cada
    barra de progreso (Expand-Archive, Invoke-WebRequest, Copy-Item) como un
    registro CLIXML en stderr: un Expand-Archive dejó 4 MB de eso en err.log y
    run_esperar los devolvió enteros (ronda 21). Además, sin barra de progreso
    Invoke-WebRequest baja varias veces más rápido."""
    import base64 as _b64
    if not progreso:
        comando = "$ProgressPreference = 'SilentlyContinue'\n" + comando
    cod = _b64.b64encode(comando.encode("utf-16-le")).decode("ascii")
    return f"powershell -NoProfile -NonInteractive -EncodedCommand {cod}"


# Construcciones con las que cmd.exe pelea y PowerShell no. Lista CORTA y de
# alta señal a propósito: shell="auto" solo desvía a PowerShell cuando la pelea
# es segura, no ante cualquier caracter raro.
_CMD_PELEA = (
    ("\\|", "alternación escapada (\\|): findstr no la soporta en cmd"),
    ("%%", "%% de los for de cmd"),
    ('\\"', "comillas dobles escapadas"),
    ('""', "comillas dobles anidadas"),
)

# Fallos típicos de cmd que en PowerShell no ocurren (español e inglés). Se usan
# para el reintento automático: cubren lo que la detección previa no anticipó.
_CMD_FALLO = (
    "was unexpected at this time",
    "the syntax of the command is incorrect",
    "is not recognized as an internal or external command",
    "no se esperaba en este momento",
    "sintaxis del comando no es correcta",
    "no se reconoce como un comando interno o externo",
)


def _motivo_powershell(comando: str) -> str:
    """
    Motivo por el que cmd va a pelear con 'comando', o "" si no hay ninguno.
    Conservador: si el comando encadena con && o ||, NO se propone PowerShell
    (Windows PowerShell 5.1 no soporta esos operadores y romperlo sería peor
    que la pelea de comillas). %VAR% tampoco cuenta: ahí cmd es lo que se
    quiso, y en PowerShell no expandiría.
    """
    if "&&" in comando or "||" in comando:
        return ""
    for marca, motivo in _CMD_PELEA:
        if marca in comando:
            return motivo
    import re as _re
    if _re.search(r"'[^']* [^']*'", comando):
        return "comillas simples como agrupador (cmd las pasa literales)"
    return ""


def _huele_a_fallo_de_cmd(r: T.Resultado) -> bool:
    """¿El fallo delata a cmd (sintaxis/comando no reconocido) y no al comando?"""
    if r.codigo == 0 or r.salida.strip():
        return False
    err = r.error.lower()
    return any(s in err for s in _CMD_FALLO)


def _envolver_shell(lg, comando: str, shell: str,
                    progreso: bool = False) -> tuple[str, str]:
    """
    Devuelve (comando_a_ejecutar, nota). 'shell':
      - "auto" (por defecto): en lugares Windows, PowerShell SOLO si se detecta
        una construcción con la que cmd pelea; si no, cmd tal cual.
      - "powershell"/"ps"/"pwsh": fuerza PowerShell (solo Windows).
      - "cmd" o "": fuerza cmd, sin desvío automático.
    """
    if shell in ("cmd", ""):
        return comando, ""
    es_win = bool(getattr(lg, "es_windows", False))
    if shell == "auto":
        if not es_win:
            return comando, ""
        motivo = _motivo_powershell(comando)
        if not motivo:
            return comando, ""
        return (_a_powershell(comando, progreso),
                f"[shell=auto: PowerShell por {motivo}]")
    if shell not in ("powershell", "ps", "pwsh"):
        raise ValueError(
            f"shell '{shell}' no soportado (usar \"auto\", \"powershell\" o \"cmd\").")
    if not es_win:
        raise ValueError("shell=\"powershell\" es solo para lugares Windows.")
    return _a_powershell(comando, progreso), ""


_RUN_TOPE = 45  # s: tope propio, por debajo del corte del cliente MCP (~60s)

# Cliente de base de datos invocado por la escotilla con el SQL en la línea.
# Es el camino donde el SQL pelea con las comillas de cmd/PowerShell y donde no
# hay topes ni veredicto; las tools tipadas lo mandan por stdin.
_CLIENTE_SQL = _re_mod.compile(
    r"(?i)(?:^|[\s\\/&|;(\"'])(psql|sqlcmd|sqlite3|mysql|mariadb)(?:\.exe)?(?=[\s\"']|$)")
_SENTENCIA_SQL = _re_mod.compile(
    r"(?i)\b(select|insert|update|delete|create|alter|drop|truncate|merge|"
    r"grant|revoke)\b")
_TOOL_SQL = {
    "psql": "sql(donde, comando) — o psql_aplicar(donde, ruta_sql) para un .sql",
    "sqlcmd": "sql(donde, comando) — o psql_aplicar(donde, ruta_sql) para un .sql",
    "sqlite3": "sqlite(archivo, comando)",
}


def _sql_inline(comando: str) -> str:
    """Nombre del cliente si 'comando' invoca un cliente de base con SQL en la
    misma línea (no con -f/-i de un archivo); "" si no."""
    m = _CLIENTE_SQL.search(comando)
    if not m:
        return ""
    if not _SENTENCIA_SQL.search(comando[m.end():]):
        return ""
    return m.group(1).lower()


def _aviso_sql_inline(cliente: str, comando: str) -> str:
    tool = _TOOL_SQL.get(cliente)
    camino = (f"Usar {tool}: el SQL viaja por stdin (sin pelear con las comillas "
              f"del shell), con tope propio y un veredicto sobre si la sentencia "
              f"quedó aplicada, deshecha o indeterminada."
              if tool else
              f"No hay tool tipada para {cliente}: si no hay alternativa, "
              f"reintentar con sql_inline=True.")
    return (
        f"SQL INLINE por run: el comando invoca {cliente} con SQL en la línea.\n"
        f"Comando: {comando}\n"
        f"{camino}\n"
        f"Si es un fixture de prueba, envolverlo en BEGIN ... ROLLBACK (BEGIN "
        f"TRANSACTION en sqlserver) en UNA "
        f"sola llamada a sql: se deshace pase lo que pase, sin depender de que "
        f"un segundo comando de restauración llegue a correr.\n"
        f"Para ejecutarlo igual por run: sql_inline=True (además de confirmado=True)."
    )


@mcp.tool()
def run(comando: str, donde: str = "local", confirmado: bool = False,
        max_salida: int = 40000, shell: str = "auto",
        segundos: int = _RUN_TOPE, sql_inline: bool = False,
        progreso: bool = False) -> str:
    """
    Ejecuta un comando arbitrario en un lugar (local o remoto) y devuelve la
    salida. Es una escotilla de propósito general: pide confirmado=True SALVO
    que el comando sea claramente de SOLO LECTURA en un lugar no sensible —
    ahí corre sin confirmación, así que NO hace falta pasar confirmado=True
    de entrada. Cuenta como lectura: git status/log/diff/show, git branch en
    sus formas que listan, ls, dir, cat, type, grep, findstr, rg, head, tail,
    wc, stat, du, df, md5sum/sha256sum, etc., encadenados con && o ; o en
    tubería con | (todos los tramos de lectura), sin redirecciones (> <),
    sin $( ) ni `, sin & de fondo. Todo lo demás pide confirmación.
    Para operaciones comunes (archivos, git, procesos, servicios)
    preferir las tools tipadas con eje 'donde', que son más seguras y claras.
    El directorio de trabajo es la RAÍZ del lugar (en local, Proyectos\\), así
    que las rutas relativas se resuelven contra ella. 'max_salida' acota los
    chars devueltos (trunca con aviso; salidas gigantes atascan el MCP).

    'segundos' (por defecto 45, tope 45): Witral corta ANTES que el cliente
    MCP (~60s) y devuelve código 124 con el aviso de pasar a run_async. Así un
    comando que se pasó de largo se ve como un timeout limpio y accionable, no
    como una llamada muerta.

    NO ABRIR PROGRAMAS CON VENTANA CON `start` (ni lanzar algo que quede
    corriendo): el proceso hereda la salida de cmd y `run` espera hasta el tope.
    Para abrir una app sin esperar: shell="powershell" con
    Start-Process -FilePath "<ruta\\app.exe>" (no hereda la salida y vuelve al
    instante). Para trabajos largos, run_async.

    EN LUGARES WINDOWS EL SHELL ES cmd, NO bash: no hay heredocs (`<<EOF`
    muere con "no se esperaba << en este momento"), ni `$(...)`, ni comillas
    simples como agrupador. Para un bloque de texto multilínea, la alternativa
    es shell="powershell" con here-string (@' ... '@), o escribir el contenido
    con `escribir` y ejecutar el archivo. En lugares unix sí es shell POSIX.

    'shell': "auto" (por defecto) usa cmd salvo que detecte una construcción
    con la que cmd pelea (alternación \\| de findstr, %% de los for, comillas
    anidadas o escapadas, comillas simples como agrupador) — ahí envuelve en
    PowerShell vía -EncodedCommand y lo dice en la salida. Si cmd igual falla
    por sintaxis o por comando no reconocido y el comando es de solo lectura,
    reintenta solo en PowerShell. "powershell" fuerza PowerShell; "cmd" fuerza
    cmd sin desvío. Con && o || nunca desvía (PowerShell 5.1 no los soporta).

    SQL: si el comando invoca psql/sqlcmd/sqlite3/mysql con SQL EN LA LÍNEA,
    run se niega ANTES de ejecutar —aunque venga confirmado=True— y nombra la
    tool tipada: sql(donde, comando) manda el SQL por stdin (sin escapado),
    psql_aplicar un .sql, sqlite un .db. Para pasar igual: sql_inline=True.
    Un fixture de prueba va envuelto en BEGIN ... ROLLBACK en UNA llamada a sql.

    'progreso' (por defecto False): cuando el comando corre en PowerShell, las
    barras de progreso van SILENCIADAS ($ProgressPreference). Redirigidas, se
    vuelven registros CLIXML en stderr (megas con Expand-Archive). True las deja.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    # SQL inline: va ANTES de la confirmación porque el que llama suele pasar
    # confirmado=True de entrada, y un aviso que confirmado saltea no se ve.
    cliente = "" if sql_inline else _sql_inline(comando)
    if cliente:
        return _aviso_sql_inline(cliente, comando)
    # Comando de SOLO LECTURA en un lugar no sensible: no se pide confirmación
    # (allowlist en _es_solo_lectura). Todo lo demás sigue pidiéndola.
    solo_lectura = _es_solo_lectura(
        comando, windows=bool(getattr(lg, "es_windows", False)))
    if not confirmado and not (solo_lectura and not lg.sensible):
        extra = " (LUGAR SENSIBLE)" if lg.sensible else ""
        return (
            f"CONFIRMACIÓN REQUERIDA para ejecutar un comando en '{donde}'{extra}.\n"
            f"Comando: {comando}\n"
            f"Si existe una tool tipada para esto (borrar, editar, git_*, "
            f"matar_proceso, servicio, etc.) usala mejor. "
            f"Para continuar igual, reintentar con confirmado=True."
        )
    try:
        cmd, nota = _envolver_shell(lg, comando, shell, progreso)
    except ValueError as e:
        return f"error: {e}"
    tope = max(5, min(int(segundos or _RUN_TOPE), _RUN_TOPE))
    _t0 = _time.monotonic()
    try:
        # cwd = raíz del lugar (si está definida): rutas relativas predecibles.
        r = T.ejecutar(lg, cmd, cwd=lg.raiz or None, timeout=tope)
        # Red de atrás: cmd falló por SU sintaxis (no por el comando) y el
        # comando es de solo lectura => repetirlo en PowerShell es seguro.
        if (shell == "auto" and not nota and getattr(lg, "es_windows", False)
                and _huele_a_fallo_de_cmd(r) and solo_lectura):
            r = T.ejecutar(lg, _a_powershell(comando, progreso),
                           cwd=lg.raiz or None, timeout=tope)
            nota = ("[shell=auto: cmd falló por sintaxis/comando no reconocido; "
                    "reintentado en PowerShell]")
        BIT.anotar(_raiz_local(), donde, "run", comando, confirmado,
                   r.codigo, int((_time.monotonic() - _t0) * 1000))
        salida = _fmt(r, max_salida=max_salida)
        if r.codigo == 124:
            salida += (
                f"\nEse tope de {tope}s es de Witral, puesto por debajo del "
                f"corte del cliente MCP (~60s) para que un comando largo se vea "
                f"como timeout limpio y no como una llamada muerta. Para algo "
                f"más largo: run_async(comando, confirmado=True) y después "
                f"run_status(id) / run_esperar(id).")
        return f"{nota}\n{salida}" if nota else salida
    except T.TransporteError as e:
        BIT.anotar(_raiz_local(), donde, "run", comando, confirmado,
                   "transporte", int((_time.monotonic() - _t0) * 1000))
        return f"error: {e}"


@mcp.tool()
def run_async(comando: str, donde: str = "local", confirmado: bool = False,
              shell: str = "auto", al_terminar: str = "",
              progreso: bool = False) -> str:
    """
    Lanza un comando LARGO en segundo plano (detached) y devuelve un id al
    instante. Es la forma correcta de correr trabajos de minutos: el cliente
    MCP corta las llamadas largas (~60s), así que `run` no sirve para eso.
    Ciclo: run_async -> polling con run_status(id) -> (si hace falta)
    run_matar(id). La salida queda en .witral/jobs/<id>/ del lugar (out.log,
    err.log, codigo) y sobrevive a reinicios. cwd = raíz del lugar.
    Como `run`, SIEMPRE requiere confirmado=True.

    El id NO hay que acarrearlo de memoria: run_status/run_esperar aceptan
    id="ultimo" (el trabajo más reciente del lugar).

    'al_terminar': comando que la MÁQUINA DEL TRABAJO corre al cerrarlo
    (escribir un centinela, pegarle a un webhook, mandar un mensaje). Es el
    único aviso de fin que existe: Witral no puede empujar nada al cliente MCP.
    Corre después de registrar el código, también si el trabajo falló o lo mató
    run_matar; recibe WITRAL_JOB y WITRAL_CODIGO (número o 'matado') en el
    entorno (%WITRAL_CODIGO% en cmd, $WITRAL_CODIGO en sh); su salida va a
    al_terminar.log, NO cambia el código del trabajo y tiene tope de 60s.

    'shell' y 'progreso' como en `run`: en PowerShell las barras de progreso
    van silenciadas salvo progreso=True (si no, llenan err.log de CLIXML).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not confirmado:
        extra = " (LUGAR SENSIBLE)" if lg.sensible else ""
        hook = f"\n  al_terminar: {al_terminar}" if al_terminar else ""
        return (
            f"CONFIRMACIÓN REQUERIDA{extra}: run_async ejecutará en segundo plano "
            f"en '{donde}':\n  {comando}{hook}\n"
            f"Mostrar el comando al usuario y reintentar con confirmado=True."
        )
    # Se anota el comando ORIGINAL, antes de envolverlo en el shell: es lo que
    # se pidió, y es lo que sirve para leer la bitácora después.
    BIT.anotar(_raiz_local(), donde, "run_async",
               comando + (f"  [al_terminar: {al_terminar}]" if al_terminar else ""),
               confirmado, "lanzado", "")
    try:
        comando, nota = _envolver_shell(lg, comando, shell, progreso)
        if al_terminar:
            al_terminar, nota_hook = _envolver_shell(lg, al_terminar, shell, progreso)
            if nota_hook:
                nota = (nota + "\n" if nota else "") + "al_terminar: " + nota_hook
    except ValueError as e:
        return f"error: {e}"
    try:
        jid = TR.lanzar(lg, comando, al_terminar)
        return ((nota + "\n" if nota else "") +
                f"Trabajo lanzado: id {jid} en {donde}.\n"
                f"Consultar con run_status(id=\"{jid}\", donde=\"{donde}\") "
                f"(o id=\"ultimo\"); matar con run_matar si hace falta.")
    except T.TransporteError as e:
        return f"error: {e}"


@mcp.tool()
def run_status(id: str = "", pid: str = "", donde: str = "local",
               lineas: int = 40, desde_out: int = 0, desde_err: int = 0) -> str:
    """
    Estado de un trabajo lanzado con run_async: corriendo/terminado, código de
    salida y las últimas 'lineas' de out.log y err.log. Sin id, lista los
    últimos trabajos del lugar. id="ultimo": el trabajo más reciente del lugar
    (run_async o gradle_build), sin tener que acarrear el id. Un id inexistente
    responde con la lista de trabajos en la misma respuesta.
    'desde_out'/'desde_err': solo las líneas NUEVAS después de esa línea de
    cada log; el pie [delta] de cada respuesta trae los valores para la
    próxima llamada. Con 'pid' (en vez de id), dice si ese proceso sigue vivo
    — para procesos huérfanos cuyo registro de trabajo se perdió.
    Lectura libre (no pide confirmación).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        if pid:
            try:
                return TR.estado_pid(lg, int(pid))
            except ValueError:
                return f"error: 'pid' debe ser un número entero, no '{pid}'."
        if not id:
            return TR.listar(lg)
        return TR.estado(lg, id, lineas, desde_out, desde_err)
    except T.TransporteError as e:
        return f"error: {e}"


@mcp.tool()
def run_esperar(id: str = "ultimo", hasta_segundos: int = 600, lineas: int = 40,
                donde: str = "local", hasta_patron: str = "",
                desde_out: int = 0, desde_err: int = 0) -> str:
    """
    Espera (del lado de Witral) a que termine un trabajo de run_async y devuelve
    su estado final, en vez de hacer polling a mano con sleep + run_status.

    Como el cliente MCP corta las llamadas largas (~45s), cada run_esperar
    bloquea a lo sumo ~40s: si el trabajo termina antes, vuelve AL INSTANTE con
    el código y las últimas 'lineas' de salida; si sigue corriendo al llegar al
    tope, devuelve el estado parcial y hay que VOLVER A LLAMAR run_esperar(id)
    para seguir esperando. Aun con el tope, colapsa el polling: una sola llamada
    cubre la espera y detecta el fin en 1-3s (no en el próximo sleep a ciegas).
    'hasta_segundos' es el techo deseado; se acota al tope por llamada. Lectura
    libre (no pide confirmación).

    **'hasta_patron' (regex) es lo que evita la cadena de llamadas**: en vez de
    esperar a que MUERA el proceso, vuelve en cuanto una línea de los logs
    (out.log o err.log) matchea. Si se sabe qué línea se está esperando, una
    batería larga son dos llamadas en vez de diez:

        run_esperar(id, hasta_patron="SONDA IDENTICA|SONDA DIFIERE")

    Devuelve la línea que hizo match, seguida del estado. Si el trabajo termina
    sin que el patrón aparezca, también vuelve —y lo dice—, así que no puede
    quedarse esperando algo que ya no va a salir.

    'id' por defecto es "ultimo": el trabajo más reciente del lugar (la
    respuesta dice a cuál resolvió). Un id inexistente responde con la lista.

    'desde_out'/'desde_err' (delta): solo las líneas NUEVAS después de esa
    línea de cada log, en vez del mismo tail en cada vuelta. Cada respuesta
    termina con un pie [delta] que trae los valores para la próxima llamada.

    Witral no puede avisar por sí solo cuando algo termina; para eso está
    run_async(..., al_terminar=...).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return TR.esperar(lg, id, hasta_segundos, lineas, hasta_patron,
                          desde_out, desde_err)
    except T.TransporteError as e:
        return f"error: {e}"


@mcp.tool()
def run_matar(id: str = "", pid: str = "", donde: str = "local",
              confirmado: bool = False) -> str:
    """
    Mata un trabajo lanzado con run_async (por 'id') o un proceso huérfano (por
    'pid', para el server local que quedó fuera del registro): termina el ÁRBOL
    completo (taskkill /T en Windows, kill del grupo en unix). Requiere
    confirmado=True. Sin 'id' ni 'pid', avisa que falta qué matar.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not id and not pid:
        return ("Falta qué matar: pasar 'id' (trabajo de run_async) o 'pid' "
                "(proceso huérfano cuyo registro se perdió).")
    if not confirmado:
        objetivo = f"el pid {pid}" if pid else f"el trabajo '{id}'"
        return (f"CONFIRMACIÓN REQUERIDA: run_matar terminará {objetivo} "
                f"en '{donde}' con todo su árbol de procesos. "
                f"Reintentar con confirmado=True.")
    try:
        if pid:
            try:
                return TR.matar_pid(lg, int(pid))
            except ValueError:
                return f"error: 'pid' debe ser un número entero, no '{pid}'."
        return TR.matar(lg, id)
    except T.TransporteError as e:
        return f"error: {e}"


# --- Sistema (procesos y servicios, por SO del lugar) -----------------------

@mcp.tool()
def procesos(donde: str = "local", filtro: str = "") -> str:
    """Lista procesos en un lugar. 'filtro' acota por nombre/patrón. Solo lectura."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(S.procesos(lg, filtro))


@mcp.tool()
def matar_proceso(patron: str, donde: str = "local", confirmado: bool = False) -> str:
    """
    Mata procesos cuyo nombre/línea coincide con 'patron' (taskkill en Windows,
    pkill en unix). DESTRUCTIVO => requiere confirmado=True.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not confirmado:
        return (
            f"CONFIRMACIÓN REQUERIDA: matar procesos que coincidan con "
            f"'{patron}' en '{donde}'.\n"
            f"Confirmar con el usuario y reintentar con confirmado=True."
        )
    return _fmt(S.matar_proceso(lg, patron))


@mcp.tool()
def servicio(accion: str, nombre: str, donde: str = "local",
             confirmado: bool = False) -> str:
    """
    Controla un servicio: status | start | stop | restart (systemctl en unix,
    sc en Windows). 'status' es lectura; start/stop/restart requieren confirmado=True.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if accion.lower() != "status" and not confirmado:
        return (
            f"CONFIRMACIÓN REQUERIDA: '{accion}' sobre el servicio '{nombre}' "
            f"en '{donde}'.\n"
            f"Confirmar con el usuario y reintentar con confirmado=True."
        )
    return _fmt(S.servicio(lg, accion, nombre))


# --- Base de datos (cliente nativo del motor, en un lugar) -----------------

@mcp.tool()
def sql(donde: str, comando: str, confirmado: bool = False,
        base: str = "") -> str:
    """
    Corre SQL en la base de un lugar, con el CLIENTE NATIVO del motor que
    declare ese lugar: postgres -> psql, sqlserver -> sqlcmd. El motor sale de
    la config (`db.motor`), así que la tool es la misma para los dos.

    Con VARIAS sentencias en una llamada se muestran TODOS los result sets.
    Lectura libre; las sentencias destructivas (UPDATE/DELETE/DROP/TRUNCATE/
    ALTER/INSERT/CREATE/MERGE/EXEC/BACKUP/RESTORE) requieren confirmado=True.
    En un lugar NO sensible con bloque MIXTO, las LECTURAS corren de inmediato y la
    confirmación se pide solo por las ESCRITURAS. En lugares sensibles,
    cualquier ejecución pide confirmación.
    'base': nombre de base alternativa del mismo lugar (override del -d).

    DATOS DE PRUEBA: un fixture va envuelto en BEGIN ... ROLLBACK en UNA sola
    llamada (cargar, consultar, deshacer). Así se deshace pase lo que pase, sin
    depender de que una segunda llamada de restauración llegue a correr. En
    sqlserver es BEGIN TRANSACTION (BEGIN a secas abre un bloque, no una
    transacción).
    """
    return _correr_sql(donde, comando, confirmado, base)


@mcp.tool()
def psql(donde: str, comando: str, confirmado: bool = False,
         base: str = "") -> str:
    """
    Alias histórico de `sql` (cuando Witral solo hablaba postgres). Mismo
    comportamiento exacto; en lugares con motor sqlserver corre sqlcmd igual.
    Para código nuevo, preferir `sql`.
    """
    return _correr_sql(donde, comando, confirmado, base)


@mcp.tool()
def sqlite(archivo: str, comando: str = "", donde: str = "local",
           confirmado: bool = False, maximo: int = 50) -> str:
    """
    Consulta un ARCHIVO SQLite (no un servidor: sqlite es un archivo). Witral
    corre en Python, así que usa el módulo sqlite3 de la stdlib — no hace falta
    tener instalado el cliente sqlite3 ni escribir `python -c "import
    sqlite3..."` a mano.

    Es el motor que aparece en el mundo Android: la base de una app, un .db
    traído del dispositivo con adb_pull(..., paquete=...) desde el sandbox
    privado de una app debuggable.

    Sin 'comando', lista las tablas de la base. Las LECTURAS abren el archivo
    en modo solo-lectura (URI mode=ro), así una consulta no puede modificarlo
    ni por error; las sentencias que escriben requieren confirmado=True.
    'maximo' acota las filas mostradas.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return DB.sqlite_consulta(lg, archivo, comando, confirmado, maximo)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


def _correr_sql(donde: str, comando: str, confirmado: bool,
                base: str) -> str:
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    destructivo = DB.es_destructivo(comando)
    if (destructivo or lg.sensible) and not confirmado:
        # En un lugar NO sensible con bloque MIXTO (SELECT + UPDATE, etc.), no
        # frenar por todo: correr las LECTURAS de inmediato y pedir confirmación
        # solo por las ESCRITURAS. Así el SELECT no espera una segunda llamada.
        if destructivo and not lg.sensible:
            lecturas, escrituras = DB.separar_lectura_escritura(comando)
            if lecturas and escrituras:
                try:
                    salida = _fmt(DB.psql_comando(
                        lg, ";\n".join(lecturas) + ";", base=base or None))
                except Exception as e:
                    salida = f"(las lecturas fallaron: {e})"
                return (
                    "LECTURAS ejecutadas (sin confirmación):\n" + salida +
                    "\n\nCONFIRMACIÓN REQUERIDA para las ESCRITURAS "
                    "(no se ejecutaron):\n" + ";\n".join(escrituras) + ";\n"
                    f"Lugar: {donde}. Reintentar con confirmado=True para "
                    "aplicar el bloque completo."
                )
        razon = []
        if destructivo:
            razon.append("la sentencia modifica datos/esquema")
        if lg.sensible:
            razon.append(f"'{donde}' es sensible")
        return (
            f"CONFIRMACIÓN REQUERIDA ({'; '.join(razon)}).\n"
            f"Sentencia: {comando}\nLugar: {donde}\n"
            f"Mostrar esto al usuario y reintentar con confirmado=True."
        )
    try:
        return _fmt(DB.psql_comando(lg, comando, base=base or None))
    except Exception as e:
        return f"error: {e}"


@mcp.tool()
def psql_aplicar(donde: str, ruta_sql: str, confirmado: bool = False,
                 origen: str = "", base: str = "") -> str:
    """
    Aplica un archivo .sql en la base de 'donde' (caso central de migración).
    Witral LEE el .sql y se lo entrega al cliente nativo del motor de ese lugar
    (psql o sqlcmd), así que "dónde está el archivo" y "dónde corre el cliente"
    quedan desacoplados:
    - 'origen': lugar donde vive el .sql (por defecto, el mismo 'donde').
      Ej.: origen="local" aplica un .sql local contra una base detrás de
      túnel cuyo psql no ve el filesystem local.
    - 'base': base alternativa del mismo lugar (override del -d de config).
    Siempre requiere confirmado=True porque aplica cambios; reforzado en
    lugares sensibles.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    org = None
    if origen and origen != donde:
        org, aviso = _resolver(origen)
        if aviso:
            return aviso
    if not confirmado:
        extra = " (LUGAR SENSIBLE — revisar el contenido del .sql primero)" if lg.sensible else ""
        de = f" (archivo en '{origen}')" if origen and origen != donde else ""
        en_base = f" base: {base}" if base else ""
        return (
            f"CONFIRMACIÓN REQUERIDA para aplicar migración{extra}.\n"
            f"Archivo: {ruta_sql}{de}\nLugar: {donde}{en_base}\n"
            f"Mostrar al usuario qué se va a aplicar y reintentar con confirmado=True."
        )
    try:
        return _fmt(DB.psql_archivo(lg, ruta_sql, origen=org,
                                    base=base or None))
    except (RutaFueraDeRaiz, FileNotFoundError, T.TransporteError) as e:
        return f"error: {e}"
    except Exception as e:
        return f"error: {e}"


# --- Git --------------------------------------------------------------------

@mcp.tool()
def git_status(repo: str, donde: str = "local") -> str:
    """Estado del repo (git status -sb)."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.status(lg, repo))


@mcp.tool()
def git_log(repo: str, n: int = 15, donde: str = "local") -> str:
    """Últimos n commits (oneline)."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.log(lg, repo, n))


@mcp.tool()
def git_diff(repo: str, args: str = "", donde: str = "local") -> str:
    """git diff (args opcionales separados por espacio, p. ej. 'HEAD~1')."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.diff(lg, repo, args.split() if args else None))


@mcp.tool()
def git_branch(repo: str, donde: str = "local") -> str:
    """Lista de ramas (git branch -vv)."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.branch(lg, repo))


@mcp.tool()
def git_show(repo: str, ref: str, donde: str = "local") -> str:
    """
    Muestra un commit (con --stat) o el CONTENIDO de un archivo en una rama/commit.
    Para ver la versión de un archivo en otra rama (útil en merges), pasar
    'ref' como "rama:ruta" o "commit:ruta" (ej. "develop:app/src/Main.kt") y
    devuelve ese archivo tal cual está en esa rama. Sin ':' muestra el commit.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.show(lg, repo, ref))


@mcp.tool()
def git_conflictos(repo: str, archivo: str = "", donde: str = "local") -> str:
    """
    Conflictos de merge. Sin 'archivo': lista los archivos del repo en
    conflicto sin resolver. Con 'archivo' (ruta relativa al repo, como la
    lista git): muestra los hunks numerados con sus líneas y una vista previa
    de ours/theirs (los lados largos se resumen). Solo lectura. Resolver con
    git_resolver.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        if not archivo:
            r = G.conflictos_listar(lg, repo)
            if r.codigo == 0 and not (r.salida or "").strip():
                return "Sin archivos en conflicto."
            return _fmt(r)
        return G.conflictos(lg, repo, archivo)
    except (RutaFueraDeRaiz, FileNotFoundError, T.TransporteError) as e:
        return f"error: {e}"


@mcp.tool()
def git_resolver(repo: str, archivo: str, lado: str, hunk: int = 0,
                 donde: str = "local") -> str:
    """
    Resuelve hunks de conflicto de merge eligiendo lado: 'ours', 'theirs' o
    'ambos' (ours seguido de theirs, sin marcadores). 'hunk'=N según la
    numeración de git_conflictos, o 0 (defecto) para TODOS los hunks del
    archivo. Backup automático antes de escribir; las líneas sobrevivientes
    conservan su EOL. Tras resolver todo: git_add del archivo para marcarlo
    resuelto (git_conflictos sin 'archivo' confirma qué queda).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return G.resolver(lg, repo, archivo, hunk, lado)
    except (RutaFueraDeRaiz, FileNotFoundError, T.TransporteError) as e:
        return f"error: {e}"


@mcp.tool()
def git_pull(repo: str, donde: str = "local") -> str:
    """git pull --ff-only. Trae cambios en un lugar (transporte de cambios)."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.pull(lg, repo))


@mcp.tool()
def git_fetch(repo: str, donde: str = "local") -> str:
    """git fetch --all. Actualiza refs remotas sin tocar el working tree."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.fetch(lg, repo))


@mcp.tool()
def git_add(repo: str, rutas: str, donde: str = "local") -> str:
    """git add (rutas separadas por espacio)."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.add(lg, repo, rutas.split()))


@mcp.tool()
def git_commit(repo: str, mensaje: str = "", todos: bool = False,
               merge: bool = False, donde: str = "local") -> str:
    """
    git commit -m. Con todos=True agrega -a. Para sellar un MERGE en curso sin
    escribir mensaje, usar merge=True (toma el mensaje automático de git con
    --no-edit). Si se da mensaje, se usa ese.

    Exige que el repo tenga identidad LOCAL (user.name y user.email en su
    propio .git/config): si falta, NO commitea y pide fijarla con
    git_identidad, en vez de firmar con la identidad global de la máquina. La
    salida empieza con "Firma: Nombre <email>". Del mensaje se quitan las
    líneas de atribución a Claude (y se avisa cuáles).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.commit(lg, repo, mensaje, todos, merge))


@mcp.tool()
def git_push(repo: str, donde: str = "local", forzar: bool = False,
             confirmado: bool = False) -> str:
    """
    git push. Publica => requiere confirmado=True. Con forzar=True usa
    --force-with-lease (reescribe la rama remota; úsese con cuidado).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not confirmado:
        modo = " (FORZADO: reescribe la rama remota)" if forzar else ""
        return (
            f"CONFIRMACIÓN REQUERIDA: git push publica cambios desde '{donde}'{modo}.\n"
            f"Confirmar con el usuario y reintentar con confirmado=True."
        )
    return _fmt(G.push(lg, repo, forzar))


@mcp.tool()
def git_publicar(repo: str, mensaje: str, donde: str = "local", rutas: str = "",
                 excluir: str = "", empujar: bool = True, forzar: bool = False,
                 confirmado: bool = False) -> str:
    """
    Ciclo de commit completo EN UNA PASADA: status -> add -> diff (staged) ->
    commit -> push. Ahorra encadenar las 5 tools a mano. Muestra el diff --stat
    antes del commit (no se pierde el punto de control) y para si un paso falla.
    'mensaje': el del commit. 'rutas': qué agregar separado por espacios (por
    defecto todo). 'excluir': rutas/patrones que NO se agregan (pathspec
    ':(exclude)', separado por espacios) — para dejar afuera archivos sueltos
    del working tree. Al agregar todo, los NUEVOS (untracked) se listan
    explícitamente en la confirmación y en la salida. 'empujar': si False,
    solo commitea local (no push, no pide confirmado). 'forzar': push con
    --force-with-lease.
    Como publica al remoto, con empujar=True requiere confirmado=True.
    Exige identidad LOCAL en el repo, igual que git_commit: sin ella corta
    antes del add. El paso de commit muestra con qué identidad se firmó.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if empujar and not confirmado:
        modo = " (FORZADO: reescribe la rama remota)" if forzar else ""
        # Polizones a la vista ANTES de aprobar: si se agrega todo, listar
        # los untracked que el add se va a llevar.
        nota_nuevos = ""
        if not rutas:
            try:
                nuevos = G.untracked(lg, repo)
                if nuevos:
                    nota_nuevos = (
                        "\nNUEVOS (untracked) que se agregarán: "
                        + ", ".join(nuevos)
                        + "\n(Para dejar alguno afuera, usar 'excluir' o 'rutas'.)"
                    )
            except Exception:
                pass
        return (
            f"CONFIRMACIÓN REQUERIDA: git_publicar hará commit y push desde "
            f"'{donde}'{modo}.{nota_nuevos}\nConfirmar con el usuario y reintentar "
            f"con confirmado=True. (O usar empujar=False para commitear solo local.)"
        )
    lista = rutas.split() if rutas else None
    lista_excluir = excluir.split() if excluir else None
    try:
        return G.publicar(lg, repo, mensaje, lista, empujar, forzar,
                          excluir=lista_excluir)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


@mcp.tool()
def git_reset_hard(repo: str, ref: str = "HEAD", donde: str = "local",
                   confirmado: bool = False) -> str:
    """git reset --hard. DESTRUCTIVO (descarta cambios) => requiere confirmado=True."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not confirmado:
        return (
            f"CONFIRMACIÓN REQUERIDA: reset --hard a {ref} DESCARTA cambios en '{donde}'.\n"
            f"Confirmar con el usuario y reintentar con confirmado=True."
        )
    return _fmt(G.reset_hard(lg, repo, ref))


@mcp.tool()
def git_init(repo: str, rama: str = "main", donde: str = "local") -> str:
    """Inicializa un repo git en 'repo' (el directorio debe existir) y fija la rama inicial."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.init(lg, repo, rama))


@mcp.tool()
def git_clone(url: str, destino: str, rama: str = "", donde: str = "local") -> str:
    """
    Clona el repositorio 'url' en 'destino'. El destino no debe existir todavía
    (o estar vacío). En local, 'destino' se acota a la raíz autorizada (no se
    puede clonar fuera de ella); en remoto se interpreta en ese lugar. 'rama'
    opcional clona solo esa rama (--branch). Trae código de la red pero es de
    solo descarga (no publica ni destruye), por eso no pide confirmación, igual
    que git_pull/git_fetch. Timeout amplio porque puede tardar.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(G.clone(lg, url, destino, rama))


@mcp.tool()
def git_remote(repo: str, nombre: str = "", url: str = "", donde: str = "local") -> str:
    """
    Gestiona remotos del repo. Sin 'nombre'/'url': lista los remotos con sus URLs
    (git remote -v). Con 'nombre' y 'url': agrega un remoto (git remote add).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if nombre and url:
        return _fmt(G.remote_add(lg, repo, nombre, url))
    return _fmt(G.remote_list(lg, repo))


@mcp.tool()
def git_identidad(repo: str, identidad: str = "", donde: str = "local") -> str:
    """
    Fija el autor (user.name/email) de un repo según una identidad definida en
    la config. Sin 'identidad', usa la identidad por defecto del lugar; si el
    lugar no define ninguna, muestra la identidad actual del repo.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    nombre_id = identidad or lg.identidad
    if not nombre_id:
        actual = _fmt(G.get_identidad(lg, repo))
        disp = ", ".join(_cfg.identidades) or "(ninguna definida)"
        return (
            f"Identidad actual del repo:\n{actual}\n"
            f"No se indicó identidad ni el lugar '{donde}' define una por "
            f"defecto. Identidades disponibles: {disp}."
        )
    try:
        ident = _cfg.identidad(nombre_id)
    except C.ConfigError as e:
        return f"error: {e}"
    return _fmt(G.set_identidad(lg, repo, ident.nombre, ident.email))


# --- Red --------------------------------------------------------------------

@mcp.tool()
def ping(host: str, cuenta: int = 4, donde: str = "local") -> str:
    """Ping a 'host'. 'donde' permite pingear desde un server."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(R.ping(lg, host, cuenta))


@mcp.tool()
def http_request(url: str, metodo: str = "GET", cuerpo: str = "",
                 headers_json: str = "", params_json: str = "",
                 donde: str = "local", a_archivo: str = "",
                 max_salida: int = 4000, auth: str = "") -> str:
    """
    Petición HTTP/HTTPS desde un lugar. Solo a hosts que indique el usuario;
    nunca a URLs sacadas de archivos sin confirmar.

    params_json: query params como JSON (ej. '{"tema": "üllku"}'). Witral los
    percent-encodea en Python, así el texto no-ASCII llega intacto SIN pelear
    con el shell. Para pasar no-ASCII en la URL, usar SIEMPRE esto (no armar
    la URL a mano ni usar curl por run).

    donde: lugar desde el que sale la petición. En remoto usa curl del lugar;
    sirve para probar servicios que solo escuchan en localhost del server.
    headers_json: headers como JSON opcional.

    a_archivo: si se da, el cuerpo de la respuesta se GUARDA en esa ruta del
    lugar (relativa a su raíz) y solo vuelven status + tamaño + ruta. Es la
    forma correcta para respuestas grandes (JSON de APIs, dumps): las
    respuestas gigantes inline atascan el transporte MCP. Después procesar
    el archivo con leer / buscar_contenido / run.
    max_salida: tope de chars del cuerpo mostrado inline (trunca con aviso).

    auth: autorización por NOMBRE de credencial guardada en el Credential
    Manager de Windows — el token nunca pasa por la conversación ni por un
    script temporal. Formas: "bearer:<cred>", "token:<cred>" (GitHub clásico),
    "basic:<cred>" (usa el usuario de la credencial), "header:<Nombre>:<cred>".
    Ver qué credenciales hay con la tool `secreto` (que tampoco muestra el
    valor). El secreto se enmascara (····) en cualquier salida.
    """
    import json
    hdrs = json.loads(headers_json) if headers_json else None
    prms = json.loads(params_json) if params_json else None
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return R.http_request(url, metodo, cuerpo or None, hdrs,
                          params=prms, lugar=lg,
                          a_archivo=a_archivo or None,
                          max_salida=max_salida, auth=auth)


@mcp.tool()
def secreto(nombre: str = "", filtro: str = "") -> str:
    """
    Credenciales guardadas en el Credential Manager de Windows, POR NOMBRE y
    sin exponer el valor. Sin 'nombre': lista las credenciales genéricas
    disponibles ('filtro' acota, admite * al final). Con 'nombre': dice si
    existe, con qué usuario, cuántos caracteres mide y cuándo se escribió.

    El valor NUNCA se devuelve: se usa pasarndolo por nombre a otra tool, hoy
    http_request(..., auth="bearer:<nombre>"). Eso reemplaza el patrón de
    escribir un script de PowerShell descartable para leer un token y probarlo.

    Guardar una credencial (una vez, desde la terminal del usuario):
      cmdkey /generic:<nombre> /user:<usuario> /pass
    Alternativa sin Windows: variable de entorno WITRAL_SECRETO_<NOMBRE>.
    Solo lectura, no pide confirmación.
    """
    from . import secretos as SEC
    try:
        if not nombre:
            return SEC.listar(filtro)
        return SEC.describir(nombre)
    except SEC.SecretoNoEncontrado as e:
        return f"error: {e}"
    except Exception as e:
        return f"error leyendo credenciales: {e}"


@mcp.tool()
def sonar_archivo(ruta: str = "", proyecto: str = "",
                  nuevos: bool = False, rama: str = "") -> str:
    """
    Issues ABIERTOS de SonarCloud, compactos y ya formateados. Con 'ruta'
    (relativa a la raíz del repo, acepta / o \\): el detalle de ESE archivo
    — L<línea> [SEVERIDAD] regla: mensaje, ordenado por severidad — para
    mirar ANTES de tocar un archivo y verificar después. Sin 'ruta':
    resumen del proyecto por severidad. 'nuevos'=True: solo código nuevo
    (leak period). El token se lee de ~/.gradle/gradle.properties
    (systemProp.sonar.token, el mismo de `gradlew sonar`). Solo lectura.
    'proyecto' vacío => WITRAL_SONAR_PROYECTO o systemProp.sonar.projectKey
    del mismo gradle.properties.

    'rama': la rama de SonarCloud a consultar. SIN ESTE PARAMETRO SE RESPONDE
    POR LA RAMA POR DEFECTO del proyecto, que casi nunca es la que uno acaba
    de analizar. Si el análisis se subió con
    `gradle_build(proyecto, "sonar -Dsonar.branch.name=<rama>")`, hay que
    pasar aquí esa MISMA rama o los números van a ser de otra cosa. La salida
    siempre dice a qué rama corresponde.

    ATENCION: refleja el ÚLTIMO análisis subido, no el working tree — tras
    editar, refrescar con gradle_build(proyecto, "sonar") (~5 min).
    """
    return R.sonar_issues(ruta, proyecto, nuevos, rama)


# --- Audio --------------------------------------------------------------------

@mcp.tool()
def transcribir(archivo: str, donde: str = "local", modelo: str = "medium",
                idioma: str = "es", salida: str = "", vad: bool = True,
                prompt: str = "", umbral: float = 0.5) -> str:
    """
    Transcribe un audio (mp3, wav, m4a, ogg, flac, también el audio de un
    video) con faster-whisper. Se lanza como TRABAJO y RETORNA DE INMEDIATO
    con el id: seguirlo con run_esperar(id, donde), que muestra el texto
    segmento a segmento. En CPU tarda del orden de la duración del audio
    (más con modelos grandes); la primera vez con cada modelo se descarga.

    Salidas, con el nombre base del audio, junto a él o en 'salida':
    .txt (texto limpio), .tiempos.txt ([mm:ss.ss] por segmento; palabras de
    baja confianza como [palabra?], segmentos dudosos con (?)), .srt y .lrc.

    'modelo': tiny, base, small, medium (por defecto), large-v3 — más grande,
    más preciso y más lento. 'idioma': código (es, en…) o "auto" para
    detectarlo; Whisper NO conoce el mapudungun: esas partes salen
    aproximadas y marcadas como dudosas. 'prompt': vocabulario o estilo que
    orienta al modelo (nombres propios, palabras en otra lengua, la primera
    línea de la letra). 'vad': salta los silencios (desactivarlo si se come
    partes cantadas). 'umbral': confianza bajo la cual una palabra se marca.
    En local corre con el venv de Witral (extra 'audio'); en remoto, con
    python3 del lugar, que debe tener faster-whisper.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return AU.transcribir(lg, archivo, modelo, idioma, salida, vad, prompt, umbral)
    except (RutaFueraDeRaiz, T.TransporteError) as e:
        return f"error: {e}"


# --- Descargas ----------------------------------------------------------------

@mcp.tool()
def bajar_youtube(url: str, formato: str = "original", salida: str = "",
                  calidad: int = 0, resolucion: int = 0,
                  desde: str = "", hasta: str = "", max_minutos: int = 30,
                  lista: bool = False, max_videos: int = 25,
                  indice: bool = True, donde: str = "local") -> str:
    """
    Baja el audio o el video de un enlace con yt-dlp. Pese al nombre, acepta
    YouTube, Bandcamp, SoundCloud y Vimeo. Se lanza como TRABAJO y RETORNA DE
    INMEDIATO con el id: seguirlo con run_esperar(id, donde,
    hasta_patron="^LISTO |ERROR|does not pass filter"); la línea
    'LISTO <ruta>' trae el archivo final.

    'formato':
    - "original" (por defecto): el audio tal como lo entrega el sitio (opus o
      m4a), SIN recomprimir. Es la mejor calidad disponible.
    - "mp3": convertido; 'calidad' en kbps (por defecto 320).
    - "wav": convertido. No mejora la calidad; queda cómodo para editar.
    - "mp4": video con audio; 'resolucion' es el alto MÁXIMO en píxeles (720,
      1080...). Sin 'resolucion', la mejor disponible (sobre 1080p el video
      viene en VP9/AV1, no en h264).

    'desde' / 'hasta': baja SOLO ese tramo. En segundos (80) o como 1:20 /
    1:02:03. Sirve uno solo: sin 'desde' parte del inicio, sin 'hasta' llega
    al final. El archivo lleva el tramo en el nombre.

    'max_minutos' (por defecto 30): un video más largo NO se baja (el trabajo
    termina sin 'LISTO' y el log dice 'does not pass filter'). 0 = sin tope.
    Con 'hasta', el tope se le aplica al tramo y no al video entero.

    'lista'=True: baja la lista entera, hasta 'max_videos' (por defecto 25),
    en una subcarpeta con el nombre de la lista; sale un 'LISTO' por video.
    Sin 'lista', de un enlace con lista se baja SOLO ese video.

    'salida': carpeta de destino; por defecto 'referencias' en la raíz del
    lugar. El archivo se llama '<título> [<id>].<ext>'. 'indice' (por defecto
    True) agrega una línea por archivo a 'referencias.tsv' en esa carpeta
    (fecha, título, canal, duración, tramo, enlace, archivo); además el título,
    el autor y el enlace quedan dentro del archivo (salvo en wav).

    Solo lugares locales. Requiere el extra 'descargas' (uv sync --extra
    descargas --inexact) y ffmpeg para todo salvo "original" de un video
    entero. Si un sitio empieza a rechazar las descargas, lo primero es
    actualizar yt-dlp.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return DE.bajar_youtube(lg, url, formato, salida, calidad, resolucion,
                                desde, hasta, max_minutos, lista, max_videos,
                                indice)
    except (RutaFueraDeRaiz, T.TransporteError) as e:
        return f"error: {e}"


@mcp.tool()
def limpiar_witral(dias: int = 30, donde: str = "local",
                   confirmado: bool = False) -> str:
    """
    Limpia lo que se acumula en '.witral' de un lugar LOCAL y nunca se borra
    solo: 'jobs' (los logs de cada trabajo) y 'tmp'. Alcanza a lo que lleva
    más de 'dias' sin modificarse (mínimo 1). No toca 'bak' (ya tiene su
    propia rotación) ni la papelera (para eso está vaciar_papelera).

    Sin confirmado=True es un ENSAYO: dice cuántos elementos y cuánto espacio
    se liberaría por carpeta, con los más pesados de cada una, y no toca nada.
    Con confirmado=True borra DEFINITIVAMENTE (no pasa por la papelera, que
    también vive en '.witral'). Un trabajo que sigue corriendo no se borra.

    OJO con 'tmp': ahí también quedan archivos que dejó el usuario o una
    sesión anterior (scripts, comprimidos). Mirar el ensayo antes de confirmar.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return S.limpiar_witral(lg, dias, confirmado)



@mcp.tool()
def tcp_socket(host: str, puerto: int, enviar: str = "", recibir_bytes: int = 4096) -> str:
    """Conecta TCP a host:puerto, opcionalmente envía y devuelve lo recibido."""
    return R.tcp_socket(host, puerto, enviar or None, recibir_bytes)


# --- ADB --------------------------------------------------------------------

@mcp.tool()
def adb_devices(donde: str = "local") -> str:
    """Lista dispositivos ADB. 'donde' = máquina que corre adb."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(M.adb_devices(lg))


@mcp.tool()
def adb_shell(serial: str, comando: str, donde: str = "local") -> str:
    """
    Ejecuta 'comando' en el shell del dispositivo 'serial'. Si falla sin
    ninguna salida, agrega un AVISO con las causas probables (run-as sobre una
    app no debuggable o una carpeta que no existe, comillas anidadas de
    `sh -c '...'` que se pierden entre cmd, adb y el sh del equipo).
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    r = M.adb_shell(lg, serial, comando)
    salida = _fmt(r)
    nota = M.aviso_shell_mudo(comando, r)
    return f"{salida}\n{nota}" if nota else salida


@mcp.tool()
def adb_install(serial: str, apk: str, donde: str = "local",
                permitir_downgrade: bool = False) -> str:
    """
    Instala un APK en el dispositivo (con -r). 'permitir_downgrade'=True agrega
    -d, para instalar sobre una build con versionCode MAYOR sin desinstalar la
    app ni perder sus datos.

    Los fallos típicos de install se devuelven traducidos: qué significa
    INSTALL_FAILED_VERSION_DOWNGRADE (hay una build más nueva instalada, y la
    comparación es por versionCode, no por versionName), UPDATE_INCOMPATIBLE
    (firma distinta), falta de espacio y equipo sin autorizar. El mensaje crudo
    de adb no dice ninguna de esas causas.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(M.adb_install(lg, serial, apk,
                              permitir_downgrade=permitir_downgrade))


@mcp.tool()
def adb_estado_app(serial: str, paquete: str, donde: str = "local") -> str:
    """
    Qué build está instalada de un paquete: versionName, versionCode, minSdk /
    targetSdk, cuándo se instaló y se actualizó, el instalador, la ruta del APK
    y si es debuggable. Es la pregunta natural después de cada install, y a
    mano son varios `dumpsys package | grep` seguidos. Solo lectura.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return M.adb_estado_app(lg, serial, paquete)


@mcp.tool()
def adb_pull(serial: str, remoto: str, destino: str, paquete: str = "",
             donde: str = "local") -> str:
    """
    Trae un archivo del dispositivo al lugar. Con 'paquete', usa run-as para
    alcanzar el sandbox privado de una app DEBUGGABLE, que es donde viven sus
    bases y preferencias y adonde un `adb pull` directo no llega.

    Los bytes viajan crudos (exec-out, sin decodificar como texto), así un .db
    o cualquier binario llega intacto. Después, para mirar una base:
    sqlite(archivo, "SELECT ...").
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return _fmt(M.adb_pull(lg, serial, remoto, destino, paquete))
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


@mcp.tool()
def adb_push(serial: str, origen: str, remoto: str, donde: str = "local") -> str:
    """Sube un archivo del lugar al dispositivo (adb push)."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return _fmt(M.adb_push(lg, serial, origen, remoto))
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


@mcp.tool()
def adb_forcestop(serial: str, paquete: str, donde: str = "local") -> str:
    """force-stop de un paquete en el dispositivo."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(M.adb_forcestop(lg, serial, paquete))


@mcp.tool()
def adb_relanzar(serial: str, paquete: str, donde: str = "local") -> str:
    """Relanza la app (LAUNCHER) en el dispositivo."""
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(M.adb_relanzar(lg, serial, paquete))


@mcp.tool()
def adb_logcat(serial: str, tags: str = "", nivel: str = "V", lineas: int = 200,
               limpiar_antes: bool = False, donde: str = "local",
               filtro: str = "") -> str:
    """
    Captura logcat del dispositivo (modo dump: vuelca y sale, no streaming).
    'tags': tags separados por coma para filtrar (ej. "NavMenuOperacion,Anulacion");
    vacío = todo. 'nivel': mínimo V/D/I/W/E. 'lineas': últimas N líneas (tail).
    'limpiar_antes': limpia el buffer para capturar solo lo nuevo (flujo: limpiar,
    reproducir el caso en el POS, volver a llamar sin limpiar_antes).

    'filtro': consulta con la sintaxis del Logcat de Android Studio. Ej.:
      package:com.ejemplo.pagos package:com.ejemplo.launcher -tag:chatty
      tag:Red level:W message:venta     tag~:^Red     -message~:GC.freed
    Claves: package (por PID, resuelto al momento con pidof), pid, tag, message,
    level; '~' después de la clave = regex; '-' adelante = excluir; palabra
    suelta = message. Misma clave = O, claves distintas = Y. Comillas dobles
    para espacios: message:"no se pudo".
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return _fmt(M.adb_logcat(lg, serial, tags, nivel, lineas, limpiar_antes, filtro))


@mcp.tool()
def adb_captura(serial: str, donde: str = "local"):
    """
    Captura la pantalla del dispositivo y devuelve la IMAGEN directamente (PNG),
    en UNA sola llamada — sin el rodeo screencap -> pull -> stage. Usa `exec-out
    screencap -p`. 'serial': dispositivo; 'donde': la máquina que corre adb.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        data = M.adb_captura(lg, serial)
    except (ValueError, T.TransporteError) as e:
        return f"error: {e}"
    return Image(data=data, format="png")


@mcp.tool()
def adb_ui(serial: str, solo_clickeables: bool = False, donde: str = "local") -> str:
    """
    Vuelca el árbol de vistas (uiautomator dump) PARSEADO: por cada elemento con
    texto / content-desc / clickable, muestra el CENTRO (x,y) para tapear POR
    TEXTO en vez de por píxel, si es clickeable, su clase y su resource-id. Así,
    si un botón se mueve, no se equivoca de coordenada, y se puede decidir varios
    pasos por llamada. Con 'solo_clickeables'=True filtra a los tapeables. Tras
    ubicar el centro, tapeás con adb_shell "input tap x y".
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return M.adb_ui(lg, serial, solo_clickeables)


@mcp.tool()
def adb_tap_texto(serial: str, texto: str, timeout: int = 12,
                  parcial: bool = True, confirmado: bool = False,
                  donde: str = "local") -> str:
    """
    Busca 'texto' (o content-desc) en pantalla, saca su centro y TAPEA — en una
    llamada, sin volcado -> leer -> elegir -> tapear. ESPERA a que aparezca
    (hasta 'timeout' s) en vez de tapear al vacío, y mata el error de coordenada
    vieja si el botón se movió. 'parcial'=True permite match parcial. Los textos
    de la lista negra del POS (cierre de turno, anulación, borrar llaves...) se
    niegan salvo confirmado=True.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return M.adb_tap_texto(lg, serial, texto, timeout, parcial, confirmado)


@mcp.tool()
def adb_escribir(serial: str, texto: str, donde: str = "local") -> str:
    """
    Teclea una secuencia de dígitos en un teclado numérico EN PANTALLA de una
    sola pasada: ubica los botones con UN volcado y tapea todos sin esperar entre
    teclas. Mucho más rápido que un tap por dígito (ideal para montos). 'texto':
    los dígitos (ej. "4730"); no-dígitos se ignoran.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return M.adb_escribir(lg, serial, texto)


@mcp.tool()
def adb_esperar(serial: str, texto: str = "", patron_log: str = "",
                timeout: int = 15, tags: str = "", donde: str = "local") -> str:
    """
    Espera una CONDICIÓN en vez de un 'sleep N' adivinado. Con 'texto': hasta que
    ese texto/desc aparezca en la UI. Con 'patron_log' (regex): hasta que una
    línea de logcat lo matchee — determinista y barato, ideal para aserciones de
    tags estables (ej. 'Scan C2C: code=00'). 'tags' filtra por tag (coma-
    separados). Devuelve una línea. Tope de espera por llamada: 40s.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return M.adb_esperar(lg, serial, texto, patron_log, timeout, tags)


@mcp.tool()
def serial_puertos(donde: str = "local") -> str:
    """
    Lista los puertos serie visibles con su descripción (COM3, /dev/ttyUSB0…).
    Solo lectura. Por ahora solo 'local': el puerto es físico de la máquina que
    corre Witral.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return PS.serial_puertos(lg)


@mcp.tool()
def serial_enviar(puerto: str, texto: str, baud: int = 9600, bits: int = 8,
                  paridad: str = "N", stop: float = 1, framing: str = "crudo",
                  ack: bool = True, timeout: int = 30, reintentos: int = 3,
                  hexa: bool = False, donde: str = "local") -> str:
    """
    Envía 'texto' por un puerto serie y espera la respuesta.

    GENÉRICA A PROPÓSITO: el encuadre es un PARÁMETRO, no algo cableado.
      - framing="crudo": se manda tal cual y se lee lo que vuelva. Sirve para
        cualquier equipo que hable por serial (balanza, impresora, módem, placa).
      - framing="stx_etx_crc16arc": encuadre STX+payload+ETX+CRC16. La
        herramienta CALCULA el CRC al enviar y lo VALIDA al recibir; el que
        llama nunca ve un CRC. Es el encuadre típico de los protocolos de
        POS integrado de varios adquirentes. Se llama 'arc' porque
        "CRC-16" a secas es ambiguo
        (ARC, MODBUS, CCITT y XMODEM difieren); este es ARC, poly 0xA001.

    'ack'=True (solo con encuadre) acusa recibo con ACK cuando el CRC da bien y
    manda NAK cuando da mal. El POS ESPERA ese ACK: sin él reenvía la respuesta
    y parece que llegara duplicada. También reenvía si el otro lado manda NAK,
    hasta 'reintentos' veces, y corta si recibe EOT.

    'hexa'=True agrega el volcado hexadecimal de la trama, que es lo primero que
    se quiere ver cuando algo no contesta. Tope de espera por llamada: 40s.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return PS.serial_enviar(lg, puerto, texto, baud, bits, paridad, stop,
                            framing, ack, timeout, reintentos, hexa)


@mcp.tool()
def adb_guion(serial: str, archivo: str, paquete: str = "", desde: int = 1,
              origen: str = "", donde: str = "local", confirmado: bool = False,
              valores: str = ""):
    """
    Corre un GUIÓN de UI del lado del dispositivo y devuelve UNA línea si pasó;
    ante el primer fallo junta captura + textos de pantalla + logcat (barato
    cuando pasa, caro solo cuando falla). Verbos: inicio (estado conocido:
    logcat 16M/limpio + force-stop + relanzar), limpiar_log (logcat -c sin
    force-stop), tap, escribir (teclea/tapea; acepta cadenas 'a+b+c'), permitir,
    esperar, esperar_log, verificar, no_debe, atras, captura, humano (pausa y
    pide el paso al usuario), pin (teclea un PIN sin valor de seguridad; SOLO
    con confirmado=True). 'archivo' es la ruta del guión (en 'origen', por
    defecto el mismo 'donde'); 'paquete' la app (o la directiva 'paquete <pkg>'
    dentro del guión). 'valores': pares "nombre=valor" separados por ';' que
    expanden las variables $nombre del guión (ej. guión con `pin $clave` y
    valores="clave=1234"): el valor vive SOLO en esta llamada — ni en el .txt
    ni en disco — y en los `pin` se enmascara en toda salida. 'confirmado'
    habilita los pasos pin de la corrida (un dale por corrida). ALEATORIOS por
    corrida: en 'valores', monto=rnd(10000,30000,500) resuelve UN valor que
    todos los $monto comparten; inline, $rnd(min,max,paso) y
    $rnd_opcion(10%,20%,30%) ruedan un valor por ocurrencia. Lo elegido sale
    en la traza y en la línea final ("Aleatorios: ..."). Como el cliente
    MCP corta las llamadas largas, un guión largo se pausa y devuelve
    'seguir con desde=K'.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    org = None
    if origen and origen != donde:
        org, aviso = _resolver(origen)
        if aviso:
            return aviso
    try:
        res = GU.correr(lg, serial, archivo, origen=org, paquete=paquete,
                        desde=desde, confirmado=confirmado, valores=valores)
    except Exception as e:
        return f"error inesperado corriendo el guión: {e}"
    contenido = [res["texto"]]
    for png in res.get("imagenes", []):
        contenido.append(Image(data=png, format="png"))
    return contenido if len(contenido) > 1 else res["texto"]


@mcp.tool()
def datastore_get(serial: str, paquete: str, archivo: str,
                  donde: str = "local") -> str:
    """
    Lista las claves de un Jetpack DataStore (Preferences) de una app Android,
    con su tipo y valor decodificado. 'archivo' es el nombre del .preferences_pb
    en files/datastore/ del paquete (con o sin extensión, ej. "indicators_data").
    Solo lectura. Requiere que la app sea debuggable (usa run-as); en release no
    hay acceso. Útil para inspeccionar parámetros del POS en QA.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    return M.datastore_get(lg, serial, paquete, archivo)


@mcp.tool()
def datastore_set(serial: str, paquete: str, archivo: str, clave: str,
                  valor: str, tipo: str = "auto", donde: str = "local",
                  confirmado: bool = False) -> str:
    """
    Cambia el valor de UNA clave en un Jetpack DataStore (Preferences) de una app
    Android, dejando el resto del archivo intacto. Pensado para alternar
    parámetros en QA (ej. operativa REST/RETAIL) sin tener UI para ello.

    'archivo': nombre del .preferences_pb (ej. "indicators_data"). 'clave': la
    preferencia (ej. "operativa"). 'valor': el nuevo valor en texto. 'tipo':
    "auto" (por defecto) detecta y respeta el tipo actual de la clave; si no
    existe, hay que indicar tipo explícito (string/int/long/bool/float/double).

    DESTRUCTIVO (modifica datos persistentes de la app) => requiere
    confirmado=True. Antes de escribir hace backup en /sdcard y detiene la app
    (force-stop), porque DataStore cachea en memoria y podría sobrescribir el
    cambio. Tras escribir hay que relanzar la app (adb_relanzar) para que cargue.
    Requiere app debuggable (run-as); en release no funciona.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not confirmado:
        return (
            f"CONFIRMACIÓN REQUERIDA: se va a cambiar '{clave}' = '{valor}' "
            f"(tipo {tipo}) en el datastore '{archivo}' del paquete '{paquete}' "
            f"en '{donde}'.\n"
            f"Modifica datos persistentes de la app. Se hace backup en /sdcard y "
            f"se detiene la app antes de escribir; después hay que relanzarla.\n"
            f"Confirmar con el usuario y reintentar con confirmado=True."
        )
    return M.datastore_set(lg, serial, paquete, archivo, clave, valor, tipo)


@mcp.tool()
def datastore_poblar(serial: str, paquete: str, archivo: str, claves: str,
                     modo: str = "fusionar", donde: str = "local",
                     confirmado: bool = False) -> str:
    """
    Escribe MUCHAS claves de un Jetpack DataStore en UNA pasada: un solo
    force-stop, un solo backup, un solo archivo escrito. Es la versión en bloque
    de datastore_set (que hace todo eso por CADA clave). Para poblar un
    datastore entero — dejar un POS operativo sin descargar parámetros desde el
    TMS, montar un banco de pruebas, clonar la config de un terminal a otro —
    son ~60 llamadas contra una.

    'claves': JSON {clave: valor}. El valor puede ser:
      - escalar JSON -> el tipo se resuelve así: si la clave YA existe en el
        archivo se respeta su tipo actual; si no, se infiere del tipo JSON
        (bool -> bool, entero -> int o long según quepa en int32, decimal ->
        double, lista -> string_set, resto -> string).
      - {"tipo": "long", "valor": 0} -> tipo explícito. USARLO cuando el tipo
        JSON no alcanza: en Kotlin intPreferencesKey("x") y
        longPreferencesKey("x") son claves DISTINTAS, así que un long escrito
        donde la app espera int queda invisible para la app y el síntoma es un
        valor por defecto inexplicable, no un error.
      - null -> BORRA la clave.

    'modo': "fusionar" (por defecto) conserva las claves que no se mencionan —
    es lo que hay que usar cuando el propio terminal ya escribió algo ahí (un
    TID de registro, contadores de operación). "reemplazar" deja el archivo con
    exactamente las claves entregadas.

    Si el archivo (o files/datastore/) no existe, lo crea. Verifica releyendo y
    avisa si alguna clave no quedó escrita.

    DESTRUCTIVO (modifica datos persistentes de la app) => requiere
    confirmado=True. Requiere app debuggable (run-as); en release no funciona.
    Tras escribir hay que relanzar la app (adb_relanzar) para que cargue.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    if not confirmado:
        import json as _json
        try:
            n = len(_json.loads(claves))
        except Exception:
            n = "?"
        return (
            f"CONFIRMACIÓN REQUERIDA: se van a escribir {n} claves en el "
            f"datastore '{archivo}' del paquete '{paquete}' en '{donde}' "
            f"(modo {modo}).\n"
            f"Modifica datos persistentes de la app. Se hace backup en /sdcard "
            f"y se detiene la app antes de escribir; después hay que "
            f"relanzarla.\n"
            f"{'ATENCIÓN: modo reemplazar DESCARTA las claves no mencionadas.' if modo == 'reemplazar' else ''}\n"
            f"Confirmar con el usuario y reintentar con confirmado=True."
        )
    return M.datastore_poblar(lg, serial, paquete, archivo, claves, modo)


# --- Gradle -----------------------------------------------------------------

@mcp.tool()
def gradle_build(proyecto: str, tarea: str = "assembleDebug",
                 donde: str = "local") -> str:
    """
    Compila un proyecto con su gradlew. En local Windows se lanza como TRABAJO
    asíncrono y esta función RETORNA DE INMEDIATO
    con el id del trabajo: seguirlo con run_esperar(id) hasta el código final
    (0 = BUILD SUCCESSFUL). Si falla, gradle_errores(job_id) devuelve las
    líneas 'e:' deduplicadas — que salen por err.log, no por out.log. En
    unix/remoto compila síncrono y devuelve la salida directamente.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return M.gradle_build(lg, proyecto, tarea)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


@mcp.tool()
def gradle_errores(job_id: str, donde: str = "local", maximo: int = 60) -> str:
    """
    Los errores de compilación de un build lanzado como trabajo: las líneas
    'e:' de los logs del job, DEDUPLICADAS y en orden, en una sola llamada.

    Es lo primero que se quiere después de un build fallido. Mira err.log Y
    out.log: Gradle emite los errores de Kotlin por stderr, así que están en
    err.log — recordarlo mal costaba dos búsquedas. Si no hay líneas 'e:', cae
    al bloque "What went wrong" de Gradle, que es lo que explica los fallos que
    no son de compilación. Solo lectura.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return M.gradle_errores(lg, job_id, maximo)
    except T.TransporteError as e:
        return f"error: {e}"


# --- Descompilar ------------------------------------------------------------

@mcp.tool()
def descompilar(archivo: str, destino: str = "", recursos: bool = False,
                rehacer: bool = False, donde: str = "local") -> str:
    """
    Descompila un APK / JAR / AAR / DEX con jadx y deja el código Java en
    '<destino>/sources' (por defecto _qa_out/<nombre>-src). Corre como TRABAJO
    asíncrono: devuelve el id al instante; seguirlo con run_esperar(id).
    Después se lee con buscar_contenido(objetivo=..., incluir="*.java") y leer.

    Para entender cómo hace algo una app sin documentación (un launcher, un
    SDK cerrado): firmas, endpoints, tópicos, formatos de mensaje.

    'recursos'=True también decodifica recursos (más lento; por defecto solo
    código). Si el destino ya tiene contenido no se repite, salvo rehacer=True.
    jadx termina con código 1 cuando alguna clase no se pudo reconstruir: es
    normal y el resto queda bien. Solo lugar local. Requiere jadx en
    <raiz>/.witral/herramientas/jadx (o WITRAL_JADX); si falta, el error dice
    cómo instalarlo.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return DC.descompilar(lg, archivo, destino, recursos, rehacer)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


# --- Búsqueda ---------------------------------------------------------------

@mcp.tool()
def buscar_nombre(objetivo: str = "", patron: str = "", donde: str = "local",
                  proyecto: str = "", excluir: str = "") -> str:
    """
    Busca por NOMBRE de archivo bajo 'objetivo': un proyecto, o cualquier
    carpeta del lugar. El patrón es REGEX (ej. '\\.apk$'), pero si no compila
    como regex y parece un glob (ej. '*.apk'), se interpreta como glob
    automáticamente en vez de dar error.

    'objetivo' es el MISMO parámetro que usa buscar_contenido —dónde buscar—.
    Antes esta tool lo llamaba 'proyecto' y la de al lado 'objetivo', dos
    nombres para el mismo concepto. 'proyecto' se sigue aceptando como alias
    para no romper llamadas viejas.

    'excluir': globs separados por espacio, de carpetas o archivos que no se
    recorren, además de los de siempre (build, .git, node_modules, .next,
    .venv…). '.*' descarta todo lo oculto. Se corta a los 40 s con lo hallado.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    donde_buscar = objetivo or proyecto
    if not donde_buscar:
        return ("error: falta 'objetivo' (la carpeta o proyecto donde buscar). "
                "Es el mismo parámetro que usa buscar_contenido.")
    if not patron:
        return "error: falta 'patron' (regex o glob del nombre de archivo)."
    try:
        return B.buscar_nombre(lg, donde_buscar, patron, excluir)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"


@mcp.tool()
def buscar_contenido(objetivo: str, patron: str, incluir: str = "",
                     antes: int = 0, despues: int = 0,
                     max_resultados: int = 200, donde: str = "local",
                     excluir: str = "") -> str:
    """
    grep de contenido (regex) en un ARCHIVO o una CARPETA/proyecto.
    Si 'objetivo' es un archivo, busca solo en él (reemplaza al viejo
    buscar_en_archivo). Si es carpeta, recorre recursivo aplicando 'incluir'
    (globs separados por espacio; por defecto *.kt *.java *.xml *.kts *.gradle).

    'antes'/'despues': líneas de CONTEXTO antes/después de cada match (como -B/-A
    de grep). Con contexto, las líneas de alrededor salen con '-' (ruta-linea-
    texto) y los grupos se separan con '--' — así el match llega con su entorno
    sin un `leer` posterior. Salida sin contexto: ruta:linea: texto.

    'max_resultados' (por defecto 200): tope de coincidencias; al alcanzarlo corta
    y avisa, para que una búsqueda amplia no devuelva un muro. 0 = sin tope.

    'excluir': globs separados por espacio, de carpetas o archivos que no se
    recorren, además de los de siempre (build, .git, node_modules, .next,
    .venv, *.min.js, *.map…). '.*' descarta todo lo oculto. Cada línea
    encontrada se recorta a 300 chars (el JS minificado llenaba la respuesta) y
    en local la búsqueda se corta a los 40 s devolviendo lo hallado.
    """
    lg, aviso = _resolver(donde)
    if aviso:
        return aviso
    try:
        return B.buscar_contenido(lg, objetivo, patron,
                                  incluir.split() if incluir else None,
                                  antes=antes, despues=despues,
                                  max_resultados=max_resultados,
                                  excluir=excluir)
    except RutaFueraDeRaiz as e:
        return f"error: {e}"

def main():
    mcp.run()


if __name__ == "__main__":
    main()
