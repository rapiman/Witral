# Guia de Witral — Seccion 4: limitaciones conocidas

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

## 4. LIMITACIONES CONOCIDAS

- **Build de Gradle en local Windows: RESUELTO (ronda 10).** El famoso `Unable to
  establish loopback connection` NO era el loopback TCP: era el socket **AF_UNIX**
  que los pipes NIO de Java (JDK 16+) crean en el TMP, donde el sandbox del cliente
  MCP lo rompe con EINVAL (diagnostico: TCP loopback de Java funciona, AF_UNIX en
  Proyectos funciona, AF_UNIX en TMP falla). Fix: `JAVA_TOOL_OPTIONS` con
  `-Djdk.net.unixdomain.tmpdir=<raiz>\.witral\tmpjava`. **Desde la ronda 15 ese fix vive
  en el TRANSPORTE** (`transporte.entorno_jvm`), no en `gradle_build`: lo aplican por igual
  `run`, `run_async` y los trabajos. Antes estaba solo en `gradle_build`, y por eso el mismo
  `gradlew --stop` moria por `run` con "Unable to establish loopback connection" y funcionaba
  por `gradle_build` — una diferencia entre dos tools del mismo servidor que no habia forma
  de adivinar la primera vez. Segundo obstaculo (tambien resuelto): hay proyectos que fijan
  `kotlin.compiler.execution.strategy=in-process` en gradle.properties, que con
  metaspace 512m muere con OOM; `gradle_build` agrega
  `-Pkotlin.compiler.execution.strategy=daemon` (el daemon de Kotlin usa TCP
  loopback, que funciona bajo el sandbox). VERIFICADO EN VIVO: assembleDevDebug
  de un proyecto multi-modulo => BUILD SUCCESSFUL en 5m, 1258 tareas, APK generado
  (app-dev-debug.apk) — el ciclo editar -> compilar -> adb_install -> guion de
  humo queda entero dentro de Witral.
- **No hay verificacion real de tipos en Kotlin/Java.** `verificar_sintaxis` en `.kt` solo hace
  la capa universal (balance de llaves): NO detecta un tipo mal, un import faltante ni un `when`
  no exhaustivo. Un `kotlinc` de un solo archivo NO ayuda: sin el classpath del proyecto reporta
  "unresolved reference" en cada clase propia (falsos positivos). Compilacion real: el usuario en
  su terminal, o `gradle_build` en un lugar unix/remoto. **Mitigacion practica** para un cambio
  que toca varios puntos (ej. volver `portType` nullable): antes y despues, `buscar_contenido` del
  simbolo en el proyecto para enumerar TODAS las usos y no dejarse ninguno — no es un compilador,
  pero atrapa el "me falto un punto de uso".
- **Escapes `\uXXXX` en el input (Kotlin/Java/JSON).** La capa JSON/MCP DESESCAPA las secuencias
  unicode del argumento antes de que lleguen a Witral (Witral no desescapa nada). Si el archivo
   tiene una secuencia de escape unicode en el fuente (p. ej. los seis caracteres
   backslash-u-0-0-B-7, que Kotlin compila a un caracter no-ASCII) y vos anclas/buscas con
   ese caracter, no matchea: en el archivo estan los seis chars del escape, no el caracter.
   Anclar en texto ASCII adyacente, o editar por numero de linea sin incluir el escape.
  Las tools de edicion ahora detectan este caso y lo avisan en el error.
- **Tools nuevas solo aparecen en conversaciones nuevas.** Tras agregar o modificar tools, el
  usuario reinicia Claude Desktop (salir desde la bandeja, no solo cerrar la ventana) y conviene
  abrir conversacion nueva. Si una tool da "not loaded", llamar `tool_search` antes de usarla.
- **El `ssh.exe` de Windows NO funciona bajo el sandbox del cliente MCP.**
  `C:\Windows\System32\OpenSSH\ssh.exe` via `run` devuelve codigo 255 y CERO salida —
  ni siquiera `ssh -V`, ni redirigiendo stderr a un archivo. No es la red: `tcp_socket`
  al mismo host:22 conecta perfecto. **Usar el ssh que trae Git**:
  `C:\Program Files\Git\usr\bin\ssh.exe` (OpenSSH 9.7p1) funciona bien. Para no pelear
  con las comillas del espacio en "Program Files", usar la ruta corta 8.3
  `C:/PROGRA~1/Git/usr/bin/ssh.exe`. Se fija por repo con
  `core.sshCommand "C:/PROGRA~1/Git/usr/bin/ssh.exe -i <llave> -o IdentitiesOnly=yes"`.
  Descubierto en la instalacion de finoli (2026-08-07); aplica a cualquier maquina Windows.
- **`ssh-keygen` no se puede correr por `run`** (cmd sin TTY): devuelve codigo 0 y no genera
  nada. Se le pide al usuario en SU PowerShell, en forma interactiva (Enter dos veces para
  passphrase vacia). Atencion: `-N ""` desde PowerShell tampoco sirve — el argumento vacio se
  pierde antes de llegar al ejecutable nativo.
- **Comandos multilinea en `run`**: no funcionan. Encadenar con `&` en UNA sola linea, o
  usar `shell="powershell"`.
- **No abrir apps con ventana via `run` + `start` (2026-10-22).** La ventana hereda los pipes
  de salida de cmd y queda huerfana (cmd termina), asi que `taskkill /T` no la alcanza. Antes,
  al vencer el tope, `_ejecutar_local` cerraba los pipes y `close()` quedaba esperando el lock
  del hilo lector bloqueado: Witral colgado ~1 hora (hasta reiniciar Claude Desktop), y con el
  todas las llamadas siguientes. Arreglado: ya no se cierran los pipes tras el tope, y si el hijo
  directo ya habia terminado el 124 explica que quedo un descendiente vivo. Forma correcta de
  abrir una app: `shell="powershell"` con `Start-Process -FilePath <exe>` (no hereda la salida).
