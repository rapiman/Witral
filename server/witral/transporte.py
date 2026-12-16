"""
Transporte: cómo viaja una operación a su lugar.

- Local: se ejecuta directo (subprocess / acceso a disco).
- Remoto: vía SSH (comandos) y SFTP (archivos), usando paramiko.

Las conexiones SSH se abren una vez por lugar y se reutilizan (cache simple
por nombre de lugar), reflejando "el destino se resuelve primero y la sesión
se reutiliza".

paramiko es opcional en import: si no está instalado, las operaciones locales
siguen funcionando y solo fallan las remotas, con un mensaje claro.
"""

from __future__ import annotations

import subprocess
import os as _os
import tempfile as _tempfile
import threading as _threading
from dataclasses import dataclass

from .config import Lugar, SSHConfig

try:
    import paramiko  # type: ignore
    _HAY_PARAMIKO = True
except Exception:  # pragma: no cover
    paramiko = None  # type: ignore
    _HAY_PARAMIKO = False


@dataclass
class Resultado:
    """Resultado uniforme de ejecutar un comando, local o remoto."""
    codigo: int
    salida: str
    error: str

    @property
    def ok(self) -> bool:
        return self.codigo == 0


class TransporteError(Exception):
    pass


# --- Cache de clientes SSH por nombre de lugar -----------------------------

_clientes: dict[str, "paramiko.SSHClient"] = {}

# Las tools corren en hilos (ronda 21): dos llamadas simultáneas al mismo lugar
# no deben abrir dos conexiones ni pisarse el cache. El candado cubre solo la
# obtención del cliente; una vez obtenido, paramiko abre un canal por comando y
# el Transport es seguro entre hilos.
_candado_clientes = _threading.RLock()


def _cliente_ssh(lugar: Lugar) -> "paramiko.SSHClient":
    with _candado_clientes:
        return _cliente_ssh_sin_candado(lugar)


def _cliente_ssh_sin_candado(lugar: Lugar) -> "paramiko.SSHClient":
    if not _HAY_PARAMIKO:
        raise TransporteError(
            "paramiko no está instalado; no se puede operar en remoto. "
            "Instalar con: pip install paramiko"
        )
    if lugar.nombre in _clientes:
        cli = _clientes[lugar.nombre]
        # Verificar que el transporte siga vivo.
        tr = cli.get_transport()
        if tr is not None and tr.is_active():
            return cli
        _clientes.pop(lugar.nombre, None)

    ssh: SSHConfig = lugar.requiere_ssh()
    cli = paramiko.SSHClient()

    # TOFU (Trust On First Use) con known_hosts propio: la primera conexión a
    # un host guarda su clave en ~/.witral/known_hosts; si en una conexión
    # posterior la clave cambió, paramiko lanza BadHostKeyException (posible
    # MITM o server reinstalado) en vez de aceptarla en silencio.
    ruta_kh = _ruta_known_hosts()
    if ruta_kh.exists():
        try:
            cli.load_host_keys(str(ruta_kh))
        except Exception:
            pass  # archivo corrupto => se regenera al guardar

    class _TOFU(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            client.get_host_keys().add(hostname, key.get_name(), key)
            try:
                client.save_host_keys(str(ruta_kh))
            except Exception:
                pass  # no poder persistir no impide conectar

    cli.set_missing_host_key_policy(_TOFU())
    destino = f"{ssh.usuario}@{ssh.host}:{ssh.puerto}"
    try:
        cli.connect(
            hostname=ssh.host,
            port=ssh.puerto,
            username=ssh.usuario,
            key_filename=ssh.clave,
            password=ssh.password,
            passphrase=ssh.passphrase,
            timeout=15,
            banner_timeout=15,
            auth_timeout=15,
            allow_agent=True,
            # Solo buscar claves por defecto si no hay ni clave ni password
            # configurados (evita intentos de más en servidores estrictos).
            look_for_keys=(ssh.clave is None and ssh.password is None),
        )
    except Exception as e:
        raise TransporteError(_diagnostico_ssh(e, destino)) from e
    _clientes[lugar.nombre] = cli
    return cli


def _diagnostico_ssh(e: Exception, destino: str) -> str:
    """Traduce el fallo de conexión SSH a un mensaje claro según su causa."""
    import socket
    nombre = type(e).__name__
    if _HAY_PARAMIKO and isinstance(e, paramiko.BadHostKeyException):
        return (f"SSH a {destino}: LA CLAVE DEL HOST CAMBIÓ respecto de la "
                f"guardada en ~/.witral/known_hosts (posible MITM, o server "
                f"reinstalado). Si el cambio es legítimo, borrar la línea de "
                f"ese host en el archivo y reconectar.")
    if _HAY_PARAMIKO and isinstance(e, paramiko.AuthenticationException):
        return (f"SSH a {destino}: autenticación rechazada. Revisar usuario, "
                f"clave o password en lugares.json.")
    if isinstance(e, socket.gaierror):
        return (f"SSH a {destino}: el host no resuelve (DNS). Revisar el nombre "
                f"del host o tu conexión/VPN.")
    if isinstance(e, socket.timeout) or "timed out" in str(e).lower():
        return (f"SSH a {destino}: timeout de conexión (15s). El host no "
                f"responde: puede estar caído, bloqueado por firewall, o "
                f"hace falta VPN.")
    if isinstance(e, ConnectionRefusedError) or "refused" in str(e).lower():
        return (f"SSH a {destino}: conexión rechazada. ¿El puerto es correcto y "
                f"el servicio SSH está corriendo?")
    return f"SSH a {destino}: fallo de conexión ({nombre}: {e})."


def _ruta_known_hosts():
    """Ruta del known_hosts propio de Witral (~/.witral/known_hosts)."""
    from pathlib import Path
    d = Path.home() / ".witral"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return d / "known_hosts"


def cerrar_todo() -> None:
    with _candado_clientes:
        for cli in _clientes.values():
            try:
                cli.close()
            except Exception:
                pass
        _clientes.clear()


# --- Ejecución de comandos --------------------------------------------------

def ejecutar(lugar: Lugar, argv: list[str] | str, *, cwd: str | None = None,
             entrada: str | None = None, timeout: int = 120,
             env_extra: dict[str, str] | None = None) -> Resultado:
    """
    Ejecuta un comando en el lugar. En local usa subprocess (lista de args =
    sin shell; string = con shell). En remoto manda la línea por SSH.
    'env_extra': variables de entorno adicionales; en remoto se prefijan
    como asignaciones VAR=valor en la línea (shell POSIX).
    """
    if lugar.es_local:
        return _ejecutar_local(argv, cwd=cwd, entrada=entrada, timeout=timeout,
                               env_extra=env_extra)
    return _ejecutar_remoto(lugar, argv, cwd=cwd, entrada=entrada,
                            timeout=timeout, env_extra=env_extra)


def _decodificar_salida(data: bytes) -> str:
    """
    Decodifica la salida de un subproceso: UTF-8 primero (git y las
    herramientas modernas emiten UTF-8; con text=True Python usaba la ANSI
    de Windows y aparecía mojibake tipo 'MigraciÃ³n'). Si no es UTF-8
    válido, cae al codepage OEM de la consola (tasklist, sc, etc.).
    """
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    if _os.name == "nt":
        try:
            import ctypes
            oem = f"cp{ctypes.windll.kernel32.GetOEMCP()}"
        except Exception:
            oem = "cp850"
        return data.decode(oem, "replace")
    return data.decode("latin-1", "replace")


def entorno_jvm(raiz: str | None = None) -> dict[str, str]:
    """
    Variables que necesita cualquier JVM lanzada bajo el sandbox del cliente
    MCP, no solo Gradle. Desde JDK 16 los pipes NIO de Java crean un socket
    AF_UNIX en el TMP y ahí el sandbox lo rompe con EINVAL — el histórico
    "Unable to establish loopback connection". Apuntar
    -Djdk.net.unixdomain.tmpdir a una carpeta de la raíz lo evita.

    Vive en el TRANSPORTE, no en gradle_build, justamente porque tenerlo en una
    sola tool era una trampa: el mismo `gradlew --stop` moría por `run` y
    funcionaba por `gradle_build`, sin forma de saberlo la primera vez.
    Fuera de Windows no aplica y devuelve {}.
    """
    if _os.name != "nt":
        return {}
    from pathlib import Path
    base = Path(raiz) if raiz else Path.home()
    destino = base / ".witral" / "tmpjava"
    try:
        destino.mkdir(parents=True, exist_ok=True)
    except OSError:
        return {}
    return {"JAVA_TOOL_OPTIONS": f"-Djdk.net.unixdomain.tmpdir={destino}"}


def _matar_arbol(proc) -> None:
    """
    Mata el ÁRBOL de procesos de 'proc', no solo el hijo directo. Con
    shell=True el hijo es cmd.exe/sh y el comando real es un NIETO:
    proc.kill() deja al nieto vivo sujetando los pipes, y el drenaje
    posterior se cuelga para siempre. taskkill /T /F en Windows;
    killpg en unix (requiere start_new_session=True al lanzar).
    """
    try:
        if _os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True, timeout=15)
        else:
            import signal
            _os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _ejecutar_local(argv, *, cwd, entrada, timeout, env_extra=None) -> Resultado:
    usar_shell = isinstance(argv, str)
    # _os y _tempfile ya están importados a nivel de módulo (arriba).
    env = _os.environ.copy()
    # Nunca esperar credenciales interactivas: mejor fallar al instante con
    # mensaje claro que colgarse en un prompt que nadie va a responder.
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    env.setdefault("GCM_INTERACTIVE", "never")
    # Fix de la JVM bajo sandbox para TODA ejecución local, no solo gradle_build
    # (ver entorno_jvm). Si quien llama ya lo fijó, se respeta.
    for k, v in entorno_jvm(cwd).items():
        env.setdefault(k, v)
    if env_extra:
        env.update(env_extra)
    # PATH al día: un programa instalado después de arrancar el servidor se ve
    # sin reiniciar (ver path_al_dia). Con una lista de argumentos Windows
    # busca el ejecutable con el PATH del proceso PADRE, no con el de 'env':
    # si ese no lo encuentra y el PATH al día sí, se pasa la ruta completa.
    if _os.name == "nt":
        env["PATH"] = path_al_dia()
        if (not usar_shell and argv and not _os.path.dirname(str(argv[0]))):
            import shutil as _shutil
            if _shutil.which(str(argv[0])) is None:
                hallado = _shutil.which(str(argv[0]), path=env["PATH"])
                if hallado:
                    argv = [hallado] + list(argv[1:])
    # Asegurar TMP/TEMP válidos: el entorno heredado del cliente MCP puede
    # traerlos sin definir o con valores rotos (p. ej. "%TMP%" literal). La JVM
    # los necesita para crear el socket de su selector NIO; sin esto, Gradle/
    # Java fallan con "Unable to establish loopback connection".
    tmp_ok = _tempfile.gettempdir()
    for var in ("TMP", "TEMP"):
        valor = env.get(var, "")
        if (not valor) or ("%" in valor) or (not _os.path.isdir(valor.strip())):
            env[var] = tmp_ok
        else:
            env[var] = valor.strip()
    popen_kwargs = dict(
        shell=usar_shell,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if _os.name != "nt":
        # Grupo de procesos propio: permite matar el árbol completo (killpg).
        popen_kwargs["start_new_session"] = True
    # Modo bytes (sin text=True): la decodificación la hace _decodificar_salida
    # (UTF-8 primero) para evitar el mojibake de la codepage ANSI de Windows.
    # stdin como pipe con EOF inmediato (b"" si no hay entrada), NO DEVNULL:
    # evita que git cuelgue esperando entrada, pero le da a la JVM/Gradle un
    # handle de stdin válido para su selector NIO (DEVNULL rompe el loopback
    # en Windows).
    datos = entrada.encode("utf-8") if entrada is not None else b""
    try:
        proc = subprocess.Popen(argv, **popen_kwargs)
    except (OSError, ValueError) as e:
        return Resultado(127, "", f"no se pudo lanzar el comando: {e}")
    try:
        out, err = proc.communicate(input=datos, timeout=timeout)
    except subprocess.TimeoutExpired:
        # Con subprocess.run, tras el timeout se mataba SOLO al hijo directo y
        # el drenaje de pipes quedaba colgado para siempre si un nieto seguía
        # vivo (los cuelgues de 4 min que ni siquiera devolvían 124). Ahora se
        # mata el árbol entero y el drenaje termina.
        # Si el hijo directo YA terminó, lo que mantiene abierta la salida es un
        # descendiente que la heredó y quedó huérfano (típico: una ventana abierta
        # con `start`). taskkill /T no lo alcanza porque su padre ya no existe.
        hijo_termino = proc.poll() is not None
        _matar_arbol(proc)
        try:
            out, err = proc.communicate(timeout=5)
        except Exception:
            # NO cerrar proc.stdout/stderr aquí. Con un descendiente vivo, el hilo
            # lector de communicate sigue bloqueado en read() y close() espera su
            # lock: la llamada quedaba colgada para siempre (y con ella todas las
            # siguientes, porque el servidor atiende de a una). Se abandonan los
            # pipes; los hilos lectores son daemon y terminan cuando el
            # descendiente cierre su copia del handle.
            out, err = b"", b""
        detalle = _decodificar_salida(err or b"").strip()
        msj = f"timeout tras {timeout}s (árbol de procesos terminado)"
        if hijo_termino:
            msj = (f"timeout tras {timeout}s: el comando terminó, pero un proceso que "
                   "lanzó sigue vivo con la salida heredada (p. ej. una ventana abierta "
                   "con `start`). Ese proceso NO se cerró. Para abrir programas con "
                   "ventana sin esperar: shell=\"powershell\" con "
                   "Start-Process -FilePath <exe> (no hereda la salida).")
        return Resultado(124, _decodificar_salida(out or b""),
                         f"{detalle}\n{msj}".strip() if detalle else msj)
    return Resultado(proc.returncode, _decodificar_salida(out),
                     _decodificar_salida(err))



def comillas(s: str) -> str:
    """
    Comilla simple segura para una palabra en shell POSIX. ORIGEN ÚNICO: los
    demás módulos la usan como `T.comillas` (aliaseada localmente como `_q`),
    para no repetir esta lógica en cada archivo.
    """
    return "'" + s.replace("'", "'\\''") + "'"


def comillas_cmd(s: str) -> str:
    """
    Un argumento para una línea que va a un .cmd de Windows (los trabajos de
    trabajos.lanzar). ORIGEN ÚNICO, igual que `comillas` para POSIX: antes cada
    tool resolvía esto por su cuenta (una rechazaba el %, otra lo duplicaba).

    - SIEMPRE entre comillas dobles: un & o un | sueltos (una URL con
      ?a=1&b=2) cortarían la línea en dos comandos.
    - % duplicado: en un .cmd el % se expande aunque esté entre comillas.
    - Barras invertidas finales duplicadas: `\\"` al cierre le escaparía la
      comilla al programa que recibe el argumento.
    - Una comilla doble adentro no tiene escape confiable en cmd: se rechaza.
    """
    if '"' in s:
        raise TransporteError(
            f"un argumento para cmd no puede llevar comillas dobles: {s!r}")
    cola = len(s) - len(s.rstrip("\\"))
    return '"' + s.replace("%", "%%") + "\\" * cola + '"'


def linea_de_comando(partes: list[str], windows: bool) -> str:
    """Arma UNA línea de comando a partir de sus argumentos, con el comillado
    del shell que la va a leer: cmd (.cmd de un trabajo) o sh."""
    q = comillas_cmd if windows else comillas
    return " ".join(q(str(x)) for x in partes)


def path_al_dia() -> str:
    """
    El PATH del proceso MÁS lo que el registro de Windows tiene hoy.

    Un proceso conserva el PATH con que arrancó: si se instala un programa
    (winget, un instalador) mientras Witral corre, sus comandos no lo ven hasta
    reiniciar el servidor, y el error ("no se reconoce como comando") no dice
    por qué. Aquí se relee el PATH de máquina y de usuario del registro y se
    AGREGAN al final las carpetas que falten; las que ya estaban conservan su
    orden. Fuera de Windows devuelve el PATH tal cual.
    """
    actual = _os.environ.get("PATH", "")
    if _os.name != "nt":
        return actual
    try:
        import winreg
    except ImportError:
        return actual
    carpetas = [c for c in actual.split(_os.pathsep) if c]
    vistas = {_os.path.normcase(c.rstrip("\\/")) for c in carpetas}
    fuentes = (
        (winreg.HKEY_LOCAL_MACHINE,
         r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        (winreg.HKEY_CURRENT_USER, "Environment"),
    )
    for raiz, clave in fuentes:
        try:
            with winreg.OpenKey(raiz, clave) as k:
                valor, _tipo = winreg.QueryValueEx(k, "Path")
        except OSError:
            continue
        for c in winreg.ExpandEnvironmentStrings(str(valor)).split(_os.pathsep):
            c = c.strip()
            llave = _os.path.normcase(c.rstrip("\\/"))
            if c and llave not in vistas:
                vistas.add(llave)
                carpetas.append(c)
    return _os.pathsep.join(carpetas)


def _es_error_conexion(e: Exception) -> bool:
    """¿La excepción delata una conexión muerta/reseteada (no un error lógico)?"""
    if isinstance(e, (EOFError, ConnectionResetError, BrokenPipeError)):
        return True
    txt = str(e).lower()
    return any(s in txt for s in (
        "10054", "forcibly closed", "reset by peer", "connection reset",
        "session not active", "not active", "broken pipe", "socket is closed",
    ))


def _descartar_cliente(lugar: Lugar) -> None:
    """Saca el cliente del cache y lo cierra, para forzar reconexión limpia."""
    with _candado_clientes:
        cli = _clientes.pop(lugar.nombre, None)
    if cli is not None:
        try:
            cli.close()
        except Exception:
            pass


def _ejecutar_remoto(lugar, argv, *, cwd, entrada, timeout,
                     env_extra=None) -> Resultado:
    # comillas y "cd &&" asumen shell POSIX: un Windows remoto por SSH aún no
    # está soportado; fallar con mensaje claro en vez de mandar sintaxis rota.
    if getattr(lugar, "es_windows", False):
        raise TransporteError(
            f"El lugar '{lugar.nombre}' es Windows remoto: la ejecución remota "
            f"de Witral hoy asume shell POSIX (quoting y 'cd &&'). No soportado."
        )
    if isinstance(argv, list):
        linea = " ".join(comillas(a) for a in argv)
    else:
        linea = argv
    if env_extra:
        prefijo = " ".join(f"{k}={comillas(str(v))}" for k, v in env_extra.items())
        linea = f"{prefijo} {linea}"
    if cwd:
        linea = f"cd {comillas(cwd)} && {linea}"
    import socket as _socket

    # Hasta 2 intentos, pero SOLO reintenta si el canal no llegó a abrirse (el
    # comando no corrió): así absorbe la conexión cacheada muerta (WinError
    # 10054, "reset by peer") sin arriesgar repetir un comando ya lanzado.
    intentos = 2
    for intento in range(1, intentos + 1):
        cli = _cliente_ssh(lugar)
        try:
            stdin, stdout, stderr = cli.exec_command(linea, timeout=timeout)
        except Exception as e:
            if intento < intentos and _es_error_conexion(e):
                _descartar_cliente(lugar)
                continue
            raise TransporteError(_diagnostico_ssh(e, lugar.nombre))
        try:
            # EOF de stdin SIEMPRE: sin esto, cualquier comando remoto que lea
            # stdin (python -c con sys.stdin, cat, psql, etc.) queda esperando
            # entrada hasta el timeout del MCP (el cuelgue de 4 minutos).
            if entrada is not None:
                stdin.write(entrada)
            stdin.channel.shutdown_write()
            salida = stdout.read().decode("utf-8", "replace")
            error = stderr.read().decode("utf-8", "replace")
            codigo = stdout.channel.recv_exit_status()
        except _socket.timeout:
            # Mismo contrato que en local: timeout => código 124, no excepción.
            return Resultado(124, "", f"timeout tras {timeout}s (remoto {lugar.nombre})")
        except Exception as e:
            # Cayó DESPUÉS de lanzar el comando: no se sabe si corrió parcial.
            # No reintentar en silencio (podría duplicar una escritura); avisar.
            _descartar_cliente(lugar)
            if _es_error_conexion(e):
                return Resultado(1, "", (
                    f"conexión perdida durante el comando en {lugar.nombre} ({e}). "
                    f"No se reintentó para no duplicar efectos; verificar el estado "
                    f"con una lectura y reintentar si corresponde."))
            raise TransporteError(_diagnostico_ssh(e, lugar.nombre))
        return Resultado(codigo, salida, error)


# --- Transferencia de archivos (SFTP) --------------------------------------

def subir(lugar: Lugar, local_path: str, remoto_path: str) -> None:
    cli = _cliente_ssh(lugar)
    sftp = cli.open_sftp()
    try:
        sftp.put(local_path, remoto_path)
    finally:
        sftp.close()


def bajar(lugar: Lugar, remoto_path: str, local_path: str) -> None:
    cli = _cliente_ssh(lugar)
    sftp = cli.open_sftp()
    try:
        sftp.get(remoto_path, local_path)
    finally:
        sftp.close()


# --- Lectura/escritura de archivos remotos vía SFTP ------------------------

def leer_remoto(lugar: Lugar, ruta: str) -> bytes:
    cli = _cliente_ssh(lugar)
    sftp = cli.open_sftp()
    try:
        with sftp.open(ruta, "rb") as f:
            return f.read()
    finally:
        sftp.close()


def escribir_remoto(lugar: Lugar, ruta: str, contenido: bytes) -> None:
    cli = _cliente_ssh(lugar)
    sftp = cli.open_sftp()
    try:
        with sftp.open(ruta, "wb") as f:
            f.write(contenido)
    finally:
        sftp.close()
