# Changelog

Todos los cambios notables de Witral se documentan en este archivo.

El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/)
y el proyecto adhiere a [Versionado Semántico](https://semver.org/lang/es/).

## [No publicado]

### Ronda 24 — referencias con tramo y origen, y cuatro fricciones de la base

**Añadido**
- `bajar_youtube`: tramo con `desde` / `hasta` (corte exacto; el tramo va en el
  nombre del archivo), tope de duración `max_minutos` (30 por defecto), listas
  con `lista=True` y `max_videos`, y un índice `referencias.tsv` en la carpeta
  de destino con fecha, título, canal, duración, tramo, enlace y archivo. El
  título, el autor y el enlace quedan además dentro del archivo (salvo en wav).
- `bajar_youtube` acepta también Bandcamp, SoundCloud y Vimeo. Solo YouTube
  está probado con descargas reales.
- `limpiar_witral(dias, donde, confirmado)`: borra de `.witral/jobs` y
  `.witral/tmp` lo que lleva más de `dias` sin modificarse. Sin `confirmado`
  es un ensayo. No toca un trabajo que sigue corriendo, ni `bak`, ni la
  papelera.
- `python -m witral.probar <tool> clave=valor ...`: llama a una tool con el
  código que hay en disco, sin reiniciar el servidor. Convierte cada valor al
  tipo que la tool declara.
- `pruebas_ronda24_red.py`: prueba opcional que baja de verdad un video de 19
  segundos (entero, un tramo, el índice y el tope). Las pruebas sin red no
  detectan que yt-dlp deje de aceptar un argumento.

**Cambiado**
- `WITRAL_PARA_CLAUDE.md` pasa a ser un núcleo de unas 220 líneas; el catálogo,
  las limitaciones y el recetario se mudaron sin cambios a
  `references/guia/*.md`, uno por área. Con el archivo único, la lectura
  inicial se cortaba a la tercera parte.
- En Windows, `run`, `run_async` y los trabajos releen el PATH del registro en
  cada llamada: un programa instalado con el servidor corriendo se ve sin
  reiniciar (`transporte.path_al_dia`).
- El comillado de una línea que va a un `.cmd` vive en un solo lugar
  (`transporte.comillas_cmd` / `linea_de_comando`). `transcribir` ya no rechaza
  un `%` en el prompt.
- `.gitignore`: `*.bak` y `*.bak-*`. La copia `server/lugares.json.bak-…` se
  ofrecía en cada `git_publicar`.

**Corregido**
- Un tramo de audio pedido con `--download-sections` salía del doble de largo
  (5 s pedidos, 10 s entregados) y, forzando el corte, yt-dlp lo recomprimía a
  unos 80 kbps antes de convertirlo. El audio ahora se baja entero y se corta
  al convertir.

### Ronda 23 — bajar referencias de YouTube

**Añadido**
- `bajar_youtube(url, formato, salida, calidad, resolucion, donde)`: baja el
  audio o el video de un enlace de YouTube con yt-dlp, como trabajo en segundo
  plano. Formatos: `original` (el audio tal como viene, sin recomprimir), `mp3`
  (320 kbps salvo que se pida otra calidad), `wav` y `mp4` (con tope de
  resolución opcional). Destino por defecto: `referencias` en la raíz del
  lugar. Si el enlace trae una lista, baja solo ese video. Solo lugares
  locales.
- Extra `descargas` en el `pyproject` (`uv sync --extra descargas --inexact`).
  Para mp3, wav y mp4 hace falta además ffmpeg en la máquina; Witral lo busca
  en el PATH y en las carpetas donde lo deja winget.
- Si hay deno en la máquina, se le pasa a yt-dlp como runtime de JavaScript
  (`--js-runtimes`): sin él yt-dlp avisa que pueden faltar formatos. El extra
  es `yt-dlp[default]` para traer `yt-dlp-ejs`, los scripts que deno ejecuta;
  así quedan fijados en el lock en vez de bajarse de GitHub en cada corrida.
- Cada descarga usa una carpeta propia de intermedios: dos trabajos simultáneos
  sobre el mismo video (uno en mp3 y otro en wav) se corrompían el archivo
  intermedio entre sí.
- `pruebas_ronda23.py`: URL aceptadas, argumentos por formato, escapado de la
  línea que va a un `.cmd` y validaciones. No usa la red.

### Ronda 22 — reglas que impone la tool, y el documento que se contradecía

Feedback de una sesión de trabajo contra un servidor remoto. De cuatro
fricciones, tres ya tenían solución: no se usó porque la guía y la descripción
de `run` decían cosas opuestas a lo que hace el código.

**Cambiado**
- `run` sin confirmación para comandos de solo lectura ahora acepta tuberías
  (`grep x a.log | head`) cuando todos los tramos son de lectura. El análisis
  respeta comillas, así que un `|` o `>` entre comillas ya no descalifica
  (`grep 'a\|b'`). Las comillas se leen como las lee el shell del lugar: en cmd
  la simple no agrupa y `^` descalifica; en unix un `\` fuera de comillas
  descalifica. Ante la duda, pide confirmación.
- `md5sum`, `sha1sum` y `sha256sum` entran a la lista de lectura.
- `git_commit` y `git_publicar` exigen identidad LOCAL en el repo (`user.name`
  y `user.email` en su `.git/config`). Sin ella no commitean (`git_publicar`
  corta antes del add) y piden `git_identidad`. Antes git firmaba en silencio
  con la identidad global de la máquina. La salida del commit muestra
  `Firma: Nombre <email>`.

**Corregido**
- `git branch -D rama` (y `-m`, `-f`, crear rama) corría sin confirmación porque
  la lista aceptaba `git branch` por prefijo. Ahora solo pasan las formas que
  listan: sin argumentos, `-a`, `-r`, `-v`, `-vv`, `--show-current`, `--list`.
- `env <comando>` ejecutaba el comando sin confirmación. Ahora solo pasa `env`
  sin argumentos.
- `git diff|log|show --output=archivo` escribía un archivo sin confirmación.
- La descripción de `run` decía "SIEMPRE requiere confirmado=True", contra lo
  que hace el código desde antes: es lo que ve el modelo al llamar la tool, y lo
  llevaba a mandar `confirmado=True` en cada lectura.

**Añadido**
- `instalar_witral.ps1 -HookAtribucion`: activa `hooks/commit-msg` para todos
  los repos de la máquina (`core.hooksPath` global). El hook existía pero su
  instalación solo estaba explicada en un comentario del propio archivo.
  `INSTALL.md`, sección 10.

**Documentación**
- Guía: unificado cuándo `run` pide confirmación (tres lugares decían
  "siempre"). Recetario: la ruta sandbox ↔ lugar por la máquina del usuario
  vale desde decenas de KB y en los dos sentidos; fuera la entrada que
  recomendaba `subir_b64` en trozos de 100-200 KB. Entradas nuevas: editar en
  remoto con `editar_literal`/`editar_linea` y no con `sed -i`; `git_fetch`
  antes de editar un repo que se trabaja desde más de una máquina.

**Pruebas**
- `server/pruebas_ronda22.py` (la parte de identidad crea un repo git temporal).

### Ronda 21 — llamadas en paralelo, búsqueda acotada, logcat filtrado y descompilar

Feedback de una jornada con un POS, una nube de terceros y un servidor propio.

**Cambiado**
- **Las tools corren en hilos** (hasta 8 a la vez). FastMCP llamaba a las tools
  síncronas dentro del bucle de eventos: una sola llamada lenta (un
  `buscar_contenido` sobre un árbol enorme) congelaba al servidor y hasta un
  `adb_devices` vencía a los 60 s. Ahora `mcp.tool` registra cada tool envuelta
  en una corrutina que la corre en un hilo; nombre, docstring y esquema no
  cambian. El cache de conexiones SSH y la bitácora tienen candado.
- La guía (`WITRAL_PARA_CLAUDE.md`) quedó con lo de uso diario: catálogo, tabla,
  limitaciones, recetario y operación (de ~1.470 a ~850 líneas). Las notas de
  sesión de las rondas 2-18 pasaron tal cual a `references/historial.md`.
- Una copia de la guía fuera del repo pasa a ser solo un aviso que apunta a la
  del repo. Plantilla para otras instalaciones: `references/aviso-guia.ejemplo.md`
  (y sección 9 de `INSTALL.md`).

**Añadido**
- `buscar_contenido` / `buscar_nombre`: parámetro `excluir` (globs de carpetas
  o archivos; `.*` descarta todo lo oculto). Exclusiones por defecto nuevas:
  `.next`, `.nuxt`, `.turbo`, `.angular`, `coverage`, `*.min.js`, `*.min.css`,
  `*.map`, `*.lock`. Cada línea encontrada se recorta a 300 chars y en local el
  recorrido se corta a los 40 s con lo hallado. Una búsqueda sobre una app
  Next.js había devuelto 1,9 MB de JS minificado.
- `run` / `run_async`: parámetro `progreso` (False por defecto). En PowerShell
  se antepone `$ProgressPreference='SilentlyContinue'`: con la salida
  redirigida, cada barra de progreso se volvía un registro CLIXML en stderr (un
  `Expand-Archive` dejó 4 MB en `err.log` y `run_esperar` los devolvió). Aplica
  también al `al_terminar` de `run_async`.
- `adb_shell`: si el comando falla sin ninguna salida, agrega un AVISO con las
  causas probables (`run-as` sobre app no debuggable o carpeta inexistente;
  comillas anidadas de `sh -c '...'` perdidas entre cmd, adb y el sh del equipo).
- `adb_logcat`: parámetro `filtro` con la sintaxis del Logcat de Android Studio
  (`package:`, `pid:`, `tag:`, `message:`, `level:`, `~` para regex, `-` para
  excluir). `package:` resuelve los PID con `pidof` al momento.
- `descompilar(archivo, destino, recursos, rehacer, donde)` — corre jadx sobre
  un APK / JAR / AAR / DEX como trabajo asíncrono y deja el código en
  `<destino>/sources` (por defecto `_qa_out/<nombre>-src`). No repite si el
  destino ya está poblado. Nació para leer una app de terceros cuyo protocolo
  (firma de un login, tópicos MQTT) no estaba documentado en ninguna parte.
  jadx se instala fuera del repo, en `<raiz>/.witral/herramientas/jadx` (o
  `WITRAL_JADX`); si falta, el error trae el comando de instalación.

**Pruebas**
- `server/pruebas_ronda21.py` (`--serial` agrega el filtro de logcat contra un
  equipo real y `--apk` una descompilación real). En `pruebas_ronda14.py` se
  ajustó la que verificaba el comando codificado, que ahora lleva el silenciado
  del progreso adelante.

### Ronda 19 — transcribir audio

**Añadido**
- Tool `transcribir(archivo, donde, modelo, idioma, salida, vad, prompt, umbral)`:
  transcripción con faster-whisper, lanzada como trabajo (`run_esperar` para
  seguirla). Salidas `.txt`, `.tiempos.txt` (con palabras dudosas marcadas),
  `.srt` y `.lrc`. Lógica en `audio.py`; la transcripción en `transcribir.py`,
  un script suelto que en un lugar remoto se lleva a `~/.witral/` y corre con
  el `python3` de allá.
- Extra `audio` en el pyproject (`uv sync --extra audio --inexact`), con
  `av<16` por una incompatibilidad de faster-whisper 1.2.1 con av 19.
- Si el VAD descarta todo (canto sobre música), el script repite sin VAD.

### Ronda 18 — trabajos sin acarrear ids, esperas sin repetir, y el SQL por su camino

Feedback de una sesión conducida por un agente: las fricciones de un consumidor
que no puede mirar la pantalla ni recordar estado entre llamadas.

**Añadido**
- `id="ultimo"` en `run_status` y `run_esperar` (en esta, valor por defecto):
  el trabajo más reciente del lugar, de `run_async` o de `gradle_build`. La
  respuesta dice a cuál resolvió. La raíz del síntoma ("esperar un trabajo que
  no existía") no era que `run_async` no devolviera el id, sino que no había
  forma de decir "el último", así que el id había que acarrearlo y un agente que
  no lo acarreó lo inventaba.
- Delta de líneas: `desde_out`/`desde_err` en `run_status` y `run_esperar` traen
  solo lo nuevo de cada log. Toda respuesta cierra con un pie `[delta: ...]` con
  los valores para la próxima llamada. Nueve esperas ya no traen nueve veces el
  mismo tail. Una última línea a medio escribir se muestra pero no se cuenta.
- `run_async(..., al_terminar="<comando>")`: el aviso de fin que existe de
  verdad, porque lo emite la máquina que terminó (Witral no puede empujar nada
  al cliente MCP). Corre tras registrar el código, también si el trabajo falló o
  lo mató `run_matar`; recibe `WITRAL_JOB` y `WITRAL_CODIGO` (o `matado`); salida
  a `al_terminar.log`; no altera el código del trabajo; tope de 60s.
- `run` se niega ANTES de ejecutar —aunque venga `confirmado=True`— cuando el
  comando invoca psql/sqlcmd/sqlite3/mysql con SQL en la línea, y nombra la tool
  tipada (`sql`, `psql_aplicar`, `sqlite`). Para pasar igual: `sql_inline=True`.
  Tenía que ir antes de la confirmación: quien llama suele pasar
  `confirmado=True` de entrada, y un aviso que eso saltea no se ve.

**Cambiado**
- Un id inexistente en `run_status`/`run_esperar` responde con la lista de
  trabajos en la misma respuesta, en vez de mandar a hacer otra llamada.
- La regla BEGIN … ROLLBACK para fixtures de prueba queda en la descripción de
  `sql` y en el recetario: un error de comillas había dejado datos de prueba sin
  restaurar porque la restauración dependía de que un segundo comando corriera.

Pruebas: `server/pruebas_ronda18.py` (las de `al_terminar` lanzan procesos
reales en un temporal: código, `run_matar` y tope).

### Ronda 17 — sincronizar árboles, verificar en el servidor, y arreglar el incentivo

Feedback de una sesión de sitio web. Cinco puntos.

**Añadido**
- `sincronizar(origen, destino, excluir, borrar, seco, confirmado)` — rsync -a
  entre dos rutas del mismo lugar unix. Faltaba sincronizar un ÁRBOL:
  `desplegar` cubre un archivo, pero la operación repetida de un sitio es
  repo → webroot con varios excludes, y esa se escribía a mano por `run` cada
  vez. **El `--delete` no se ejecuta a ciegas**: sin `confirmado=True` se corre
  un ensayo y vuelve la lista exacta de lo que se borraría en el destino, para
  decidir mirando los archivos y no releyendo el comando — que es donde un
  exclude mal tipeado se lleva `images/uploads/`. `seco=True` fuerza el ensayo;
  `borrar=False` sincroniza sin borrar. Al origen se le fuerza la barra final.
- `verificar_tipos(proyecto, donde)` — `tsc --noEmit` sobre la carpeta con el
  tsconfig. Tapa un agujero concreto: un `npm run build` puede devolver 0 con
  errores de TypeScript adentro, así que "el build pasó" no significa "compila".
  Corre con el tsconfig del proyecto, así que no tiene los falsos positivos de
  verificar un `.ts` suelto.
- `leer_varios(archivos, ...)` y `listar` con varias rutas — el contenido de N
  archivos, o N directorios, en UNA ida y vuelta.
- `leer(..., esquema=True)` — el índice del archivo en vez de su contenido:
  encabezados de un `.md`, firmas (def/class/function/fun/interface/type) de un
  archivo de código, con número de línea. Es lo primero que se quiere ante un
  archivo de miles de líneas, y lo que dice qué rango pedir después.

**Cambiado**
- La capa NATIVA de `verificar_sintaxis` corre también en lugares REMOTOS, por
  SSH y sobre el archivo que ya vive allá. Antes en remoto quedaba solo la capa
  universal (balance de delimitadores), que es la menos útil de las dos, y
  justamente el servidor es donde suelen estar php, node y tsc. En unix se
  prueba `python3` antes que `python`, y `nodejs` como alternativa de `node`.
- `editar_literal` acepta `buscar`/`reemplazar` como alias de `viejo`/`nuevo`, y
  si falta el texto responde en castellano en vez de volcar la validación cruda
  de pydantic. Mismo criterio que `buscar_nombre` con `proyecto`/`objetivo`: los
  nombres que uno prueba primero no deberían costar una llamada.

**Nota de diseño (el punto 3 del feedback)**
El motivo por el que casi todo terminaba haciéndose con `run confirmado=true` no
era el gusto sino la mecánica: cada tool tipada hacía una cosa por llamada y
`run` encadena seis con `&&`. Con archivos remotos, donde cada ida y vuelta
cuesta, el incentivo quedaba al revés — lo barato era lo inseguro. `leer_varios`
y `listar` multi-ruta existen para invertirlo.

**Pruebas**
- `server/pruebas_ronda17.py`: el ensayo de `sincronizar` (que lleve --dry-run y
  --delete, que liste los borrados, que `seco` gane a `confirmado`, que
  `borrar=False` no pida confirmación, y los rechazos entre lugares distintos y
  en Windows), esquema de md/py/ts y el caso sin encabezados, `leer_varios` con
  archivo faltante, el separador de rutas con comillas, y la capa nativa remota
  con binario presente y ausente.

### Ronda 16 — esperar la línea, no la muerte del proceso

Feedback de un día entero de uso, ordenado por lo que costó tiempo.

**Añadido**
- `run_esperar(id, ..., hasta_patron)` — la espera puede terminar por PATRÓN
  (regex sobre out.log y err.log), no solo cuando muere el proceso. Devuelve la
  línea que hizo match. Era el punto más caro: nueve llamadas seguidas para una
  batería, ocho de ellas devolviendo "sigue CORRIENDO", cuando quien llama ya
  sabe qué línea espera. El tail de los logs ya se hacía para mostrar el estado,
  así que el grep sale casi gratis. Si el trabajo termina sin que el patrón
  aparezca, vuelve igual y lo dice: no puede quedarse esperando algo que ya no
  va a salir.
- `escribir(..., eol)` para forzar `lf` / `crlf` / `tal_cual`.

**Corregido**
- `escribir` crea la carpeta destino también en REMOTO. En local ya lo hacía;
  la asimetría entre los dos lados era el bug, y el `[Errno 2] No such file` de
  sftp ni siquiera decía que lo que faltaba era la carpeta.
- `escribir` CONSERVA el fin de línea del archivo que sobrescribe. Las tools de
  edición ya lo hacían; con `escribir` fuera de esa regla, un repo de archivos
  mezclados obligaba a detectar y restaurar el EOL a mano en cada parche.
- `sql`/`psql`: la sentencia se corta a los 40s del lado del SERVIDOR
  (`statement_timeout` en postgres, `-t` en sqlcmd) y la llamada a los 45s del
  lado de Witral, ambas por debajo del corte del cliente MCP. Que el que corte
  sea el servidor es lo que permite afirmar que la sentencia quedó deshecha.
  Ante un fallo la respuesta agrega un VEREDICTO explícito — no se envió / se
  envió y el servidor la canceló / se envió y el resultado es INDETERMINADO,
  con la acción concreta. En una herramienta de base de datos, un "Device did
  not respond within 60s" que deja sin saber si un UPDATE commiteó no es
  aceptable.
- El error de `editar_literal` ambiguo dice cuántas veces aparece el literal
  **y en qué líneas está cada una**, con la línea completa. Alcanza para ampliar
  el contexto (o saltar a `editar_linea`) en un intento y no en tres a ciegas.

**Documentado**
- Traer un archivo de MB desde el sandbox de Claude a un lugar: `subir_b64` no
  da para eso —decenas de llamadas— y ahora lo dice en su propia descripción. El
  camino es en dos tramos sin ese tope: puente de dispositivos hasta la máquina
  del usuario, y de ahí `copiar` por SFTP al lugar remoto.

**Pruebas**
- `server/pruebas_ronda16.py`: match de patrón inmediato sobre un job vivo,
  trabajo que termina sin el patrón, regex inválida, preservación de EOL en los
  dos sentidos y forzado explícito, creación de carpeta, ubicaciones del literal
  ambiguo (y que el archivo no se toque), y los cuatro veredictos de la capa de
  base de datos.

### Ronda 15 — el estado de un trabajo deja de contradecirse; ADB y sqlite

**Corregido**
- `run_esperar` reportaba a la vez "sin código y proceso no encontrado",
  `BUILD SUCCESSFUL` en el log y "sigue CORRIENDO". Tres afirmaciones
  incompatibles porque venían de tres lugares: el estado miraba solo si existía
  el archivo `codigo`, el log se volcaba crudo, y el pie de "volver a llamar" se
  decidía por reloj. Ahora `trabajos._diagnostico_local` es el ÚNICO que decide
  —entre `no_existe`, `corriendo`, `terminado` y `terminado_sin_codigo`— mirando
  archivo de código, proceso vivo y cierre del log; el resto del texto se deriva
  de ahí, así que un estado terminal no puede imprimir el pie de "volver a
  llamar". Cuando el proceso ya no está y el log cierra en `BUILD SUCCESSFUL` /
  `BUILD FAILED`, se informa el código inferido en vez de declarar "abortado".
- **Causa raíz de que faltara el código**: en batch, invocar otro `.bat`/`.cmd`
  sin `call` transfiere el control y el script que llama nunca retoma. Con el
  comando inline en el wrapper, un `gradlew.bat` terminaba el wrapper entero y
  la línea que escribe `codigo` no llegaba a ejecutarse: el build terminaba
  bien, el proceso desaparecía y el trabajo quedaba para siempre sin código. El
  comando ahora va en su propio `.cmd` invocado con `call`.
- El fix del sandbox de la JVM (`-Djdk.net.unixdomain.tmpdir`) se mudó de
  `gradle_build` a `transporte.entorno_jvm`, y lo aplican por igual `run`,
  `run_async` y los trabajos. Tenerlo en una sola tool era una trampa: el mismo
  `gradlew --stop` moría por `run` con *"Unable to establish loopback
  connection"* y funcionaba por `gradle_build`, sin forma de saberlo la primera
  vez.
- Los errores de compilación de Kotlin salen por **stderr**, o sea `err.log`, no
  `out.log`. El mensaje de `gradle_build` afirmaba lo contrario y mandaba a
  buscar donde no estaban.

**Añadido**
- `gradle_errores(job_id)` — las líneas `e:` del job, deduplicadas y en orden,
  mirando los dos logs. Si no hay ninguna, cae al bloque `FAILURE:` /
  "What went wrong", que explica los fallos que no son de compilación.
- `adb_install(..., permitir_downgrade=True)` (`-d`) y traducción de los fallos
  cuya causa real no se deduce del mensaje de adb:
  `INSTALL_FAILED_VERSION_DOWNGRADE` (hay una build con versionCode mayor, y la
  comparación es por versionCode, no por versionName), `UPDATE_INCOMPATIBLE`
  (firma distinta), falta de espacio, equipo sin autorizar.
- `adb_estado_app(serial, paquete)` — versionName, versionCode, minSdk/targetSdk,
  firstInstallTime, lastUpdateTime, instalador, ruta del APK y si es debuggable.
- `adb_pull` / `adb_push`. Con `paquete`, el pull usa `run-as` para alcanzar el
  sandbox privado de una app debuggable, y los bytes viajan crudos por
  `exec-out`: un `.db` llega intacto en vez de destrozado por la decodificación
  de texto del transporte.
- `sqlite(archivo, comando)` — cliente SQLite con el módulo `sqlite3` de la
  stdlib, sin dependencias ni cliente externo. Es el motor que aparece en el
  mundo Android. Las lecturas abren el archivo en modo solo-lectura (URI
  `mode=ro`); lo que escribe pide `confirmado=True`.

**Cambiado**
- `buscar_nombre` recibe `objetivo`, el mismo nombre que usa `buscar_contenido`
  para el mismo concepto, y acepta cualquier carpeta. `proyecto` sigue como
  alias.
- La descripción de `run` dice explícitamente que en Windows el shell es cmd y
  no bash: sin heredocs (`<<EOF` muere con *"no se esperaba << en este
  momento"*), y con la alternativa concreta (here-string de PowerShell, o
  escribir el archivo y ejecutarlo).
- **Idioma**: pasada de voseo rioplatense a español neutro sobre descripciones
  de tools y documentación, con construcciones impersonales en infinitivo. El
  script `server/neutralizar_idioma.py` es reejecutable e informa antes de
  aplicar. Las entradas previas de este CHANGELOG quedan como historia.

**Pruebas**
- `server/pruebas_ronda15.py`: los seis estados de un trabajo (incluido el caso
  exacto del reporte: proceso muerto, sin código, log en BUILD SUCCESSFUL),
  que un estado terminal no imprima el pie de "volver a llamar", deduplicación
  y fallback de `gradle_errores`, los diagnósticos de install, el parseo de
  `dumpsys`, sqlite (lectura protegida, escritura confirmada, base inexistente)
  y `entorno_jvm`.

### Ronda 14 — feedback de sesión Android/POS: el shell deja de pelear, los secretos dejan de andar sueltos

Feedback de una sesión larga (git + gradle + adb + datastore + edición). Tres
roces recurrentes, uno de ellos ajeno a Witral.

**Añadido**
- `secreto(nombre, filtro)` — credenciales del Credential Manager de Windows por
  NOMBRE, sin exponer el valor nunca: sin `nombre` lista las genéricas, con
  `nombre` dice si existe, con qué usuario, cuántos caracteres mide y cuándo se
  escribió. Módulo `secretos.py`, `CredReadW`/`CredEnumerateW` por ctypes (cero
  dependencias nuevas). Fallback a `WITRAL_SECRETO_<NOMBRE>` fuera de Windows.
- `http_request(..., auth=...)` — autorización por nombre de credencial:
  `bearer:<cred>`, `token:<cred>` (GitHub clásico), `basic:<cred>` (usa el
  usuario guardado en la credencial) y `header:<Nombre>:<cred>`. El secreto se
  enmascara (`····`) en cualquier salida, incluidos los errores.
  *Motivación:* el `http_request` tipado ya existía y aun así se terminaban
  escribiendo scripts de PowerShell descartables para leer un token del
  Credential Manager y probarlo. La tool existía; lo que faltaba era el puente
  entre "el secreto está guardado" y "la petición lo usa".
- `run(..., segundos=45)` — tope PROPIO, por debajo del corte del cliente MCP
  (~60s). Antes el timeout interno era de 120s: el cliente cortaba primero y la
  llamada moría sin salida ni diagnóstico. Ahora vuelve código 124 con el aviso
  concreto de pasar a `run_async`.

**Cambiado**
- `run`/`run_async` pasan a `shell="auto"` por defecto. En lugares Windows se
  desvía a PowerShell (`-EncodedCommand`) SOLO ante construcciones con las que
  cmd pelea: alternación `\|` de findstr, `%%` de los `for`, comillas dobles
  anidadas o escapadas, comillas simples como agrupador. La salida dice por qué
  se desvió. `"powershell"` sigue forzando; `"cmd"` desactiva el desvío.
- Red de atrás: si cmd igual falla por SU sintaxis o por comando no reconocido
  (mensajes en inglés y español) **y** el comando es de solo lectura, `run` lo
  reintenta una vez en PowerShell y lo dice. Se exige solo-lectura y salida
  vacía para no repetir nada con efectos.
- Dos no-desvíos deliberados: con `&&` o `||` nunca se pasa a PowerShell
  (Windows PowerShell 5.1 no los soporta, y romperlos sería peor que la pelea de
  comillas), y `%VAR%` no cuenta como pelea (ahí cmd es justamente lo que se
  quiso; en PowerShell no expandiría).

**Documentado (no es código)**
- El *"The device is not connected to the bridge"* y los cortes a mitad de
  operación son del puente Cowork↔Claude Desktop, no de Witral: cuando cae, la
  llamada ni siquiera llega al servidor, así que no hay reintento que Witral
  pueda hacer. Lo que sí es de Witral ya está cubierto — el estado de los
  trabajos vive en `.witral/jobs/<id>/` y sobrevive al corte y a los reinicios,
  y cada edición deja backup. La receta operativa (llamadas cortas, `run_async`
  para lo largo, verificar con una tool liviana antes de reintentar algo con
  efectos) quedó escrita en la sección 5 de WITRAL_PARA_CLAUDE.md.
- Archivos grandes con Claude corriendo en la nube: en vez de leer por rangos
  sobre un puente inestable, stagear el archivo al sandbox de Claude de una sola
  transferencia y trabajarlo ahí. Cada llamada de menos es una oportunidad de
  menos de que el puente se caiga en el medio.

**Pruebas**
- `server/pruebas_ronda14.py`: lógica pura de `_motivo_powershell` (hostiles y
  benignos, incluidos los dos no-desvíos), `_envolver_shell` (ida y vuelta del
  base64 UTF-16LE, forzados y rechazos), `_huele_a_fallo_de_cmd` (no reintentar
  con salida ya emitida ni ante errores reales del comando), parsing de `auth`
  con la lectura de credenciales mockeada, y enmascarado. Más una verificación
  en vivo de que la estructura ctypes del Credential Manager responde.

### Ronda 13 — el motor de base es un eje: SQL Server además de PostgreSQL

Hasta acá Witral solo hablaba PostgreSQL: `basedatos.py` estaba cableado a
`psql` y el campo `motor` de `DBConfig` era decorativo. Ahora el motor es un eje
de la config del lugar, igual que `donde` es el eje de máquina.

**Añadido**
- `sql(donde, comando, confirmado, base)` — misma tool para cualquier motor;
  corre el cliente nativo que declare el lugar. `psql` queda como alias con
  comportamiento idéntico (nada de lo existente se rompe).
- Motor **`sqlserver`** vía `sqlcmd`: `-S host[\instancia][,puerto]`,
  autenticación SQL (`-U` + password por entorno) o integrada de Windows
  (`-E`), TLS opcional (`cifrar` → `-N`, `confiar_cert` → `-C`).
- `DBConfig` gana `instancia`, `integrada`, `cifrar`, `confiar_cert`;
  `normalizar_motor()` acepta alias (`mssql`, `postgresql`, `pg`, …) y falla con
  mensaje claro ante un motor desconocido.
- Los defaults de `cliente` y `puerto` salen del MOTOR (psql/5432,
  sqlcmd/1433, sqlplus/1521), no de postgres siempre.

**Corregido / endurecido**
- La heurística `es_destructivo` cubre T-SQL: `MERGE`, `EXEC`/`EXECUTE`,
  `BACKUP`, `RESTORE`. Un `EXEC` inofensivo pide confirmación de más; el costo
  es mucho menor que el de escribir de menos.
- La detección de caída de CONEXIÓN (que habilita el reintento único de una
  lectura) es por motor: los mensajes del driver ODBC no se parecen en nada a
  los de psql.
- Un motor desconocido rompe SOLO ese lugar, no la carga entera de la config
  (`ConfigError` sumada al fail-soft por lugar de `cargar()`).
- La salida de `sqlcmd` (que emite CR CR LF) se normaliza antes de devolverla.

**Hallazgo de campo (por qué el SQL de SQL Server NO va por stdin)**
`sqlcmd` **ignora la codepage de entrada** (`-f i:65001`) cuando el SQL llega
por stdin: lo lee como OEM y destroza el no-ASCII — una `ñ` entra como dos
caracteres basura y termina así EN LA BASE. Probado contra SQL Server 2017 con
UTF-8 pelado, UTF-8 con BOM y UTF-16LE con BOM por stdin: los tres fallan (los
dos con BOM ni siquiera parsean). Con `-i archivo` sí respeta el `-f`. Por eso,
en un lugar local Windows con motor sqlserver, Witral deja el SQL en un archivo
temporal UTF-8 con BOM bajo `<raíz>\.witral\tmp\`, lo pasa con `-i` y lo borra
en un `finally`. En unix el `sqlcmd` lee UTF-8 de stdin sin problema y se
mantiene el camino de siempre.

### Ronda 10 — feedback Kotlin/merge: conflictos, PIN, aleatorios y COMPILAR

**El grande: `gradle_build` compila en local Windows.** El histórico
*"Unable to establish loopback connection"* nunca fue el loopback TCP: desde
JDK 16 los pipes NIO de Java crean un socket **AF_UNIX** en el TMP, y ahí el
sandbox del cliente MCP lo rompe con EINVAL (diagnóstico por descarte: TCP de
Java funciona, AF_UNIX en Proyectos funciona, AF_UNIX en TMP falla). Fixes:
`JAVA_TOOL_OPTIONS=-Djdk.net.unixdomain.tmpdir=<raíz>\.witral\tmpjava` (lo pone
`gradle_build` solo) y `-Pkotlin.compiler.execution.strategy=daemon` (proyectos
que fijan in-process mueren de OOM de metaspace; el daemon de Kotlin usa TCP y
funciona). El build corre como trabajo asíncrono: `gradle_build` devuelve el id
al toque y se sigue con `run_esperar(id)`; errores de Kotlin = líneas `e:` del
out.log del job. Verificado: APK completo de un proyecto multi-módulo (1258 tareas, 5m) dentro
del sandbox.

**Añadido**
- `git_conflictos(repo, archivo?)` — sin archivo lista los archivos en
  conflicto; con archivo muestra los hunks numerados con vista previa de
  ours/theirs (lados largos resumidos). Soporta diff3.
- `git_resolver(repo, archivo, lado, hunk)` — resuelve por hunk (o todos) con
  "ours"/"theirs"/"ambos", backup y EOL preservado.
- Ancla de BORDES en `editar_linea`: una línea `...` en el ancla valida
  comienzo Y final del rango — borrar bloques de 178 líneas validando 2.
  (El ancla parcial de comienzo ya existía; ahora está documentada.)
- Verbo `humano <mensaje>` en guiones: pausa y pide ese paso al usuario
  (tarjeta real, PIN físico); se retoma con `desde=`.
- Verbo `pin` + variables `$nombre` en guiones: PIN sin valor de seguridad que
  la máquina SÍ tipea, solo con `confirmado=True`; el valor viaja en
  `valores="clave=1234"` (vive solo en la llamada, jamás en el .txt ni en
  disco) y se enmascara (····) en traza y fallos.
- Aleatorios por corrida en guiones: `monto=rnd(10000,30000,500)` en `valores`
  (un valor compartido por corrida) o `$rnd(...)`/`$rnd_opcion(a,b,c)` inline
  (un valor por ocurrencia). Validación previa; lo elegido queda en la traza y
  en la línea final ("Aleatorios: ...").
- `run`/`run_async` con `shell="powershell"` (solo Windows): el comando viaja
  en base64 UTF-16LE vía `-EncodedCommand` — sin peleas de escapado con cmd.

**Cambiado**
- `verificar_sintaxis` honesto: cuando no hay verificador nativo (.kt), el
  mensaje enumera qué NO detecta (referencias sin resolver, imports, tipos,
  campos borrados, suspend) en vez de un "balance OK" tranquilizador de más.

### Ronda 9 — tiempos de los guiones

- `esperar_log` bloqueante del lado del device: barrido inmediato del buffer y
  después `logcat -e <regex> -m 1` (latencia de detección ~0, un round-trip),
  con fallback al poll clásico. FIX de un falso positivo descubierto en vivo:
  adbd loguea la línea de comando de cada `adb shell`, así que el patrón en
  claro se matcheaba a sí mismo — ahora viaja en base64 y se decodifica en el
  device, y toda línea de adbd se descarta del matcheo.
- Cadenas `+` en UN solo round-trip adb (todos los segmentos en un shell del
  device, `sleep 0.2` entre segmentos).
- Polls de UI 0.4s→0.2s; `inicio` sin doble espera (1.5s→0.5s).
- Guiones optimizados: `venta_dividir` colapsa esperar+escribir+tap en una
  cadena (gate y acción a la vez); `venta_calculadora` suma `Pagar` a la
  cadena. Verificado en vivo: los 4 guiones verdes con ventas aprobadas.

### Ronda 8 — robustez de guiones (hallado explorando división de cuentas)

- **Cadenas `+` sin ejecución parcial:** `_ejecutar_cadena` ahora valida que
  TODOS los tokens estén en un mismo volcado ANTES de ejecutar nada (antes
  tecleaba los primeros y recién ahí fallaba al no encontrar uno — dejó
  "15001500" tecleando en la pantalla equivocada). Si falta un token al agotar
  el timeout, no se ejecuta nada.
- **Waits acotados al presupuesto de la llamada:** un paso `esperar`/`esperar_log`
  largo cerca del final empujaba más allá del corte del cliente MCP (~45-60s) y el
  guión se cortaba con timeout en vez de pausar. Ahora cada wait se acota al
  presupuesto restante; si el presupuesto lo corta antes de su timeout real, el
  guión **PAUSA** limpio (`desde=K`) y reintenta el mismo paso al reanudar (así una
  pantalla impaciente sobrevive al gap de reanudación). Nuevo helper `_pausa`.
- Docstring de `adb_guion` actualizado (faltaban los verbos `limpiar_log` y
  `escribir`).

### Ronda 7 — guiones de UI del POS (economía de tokens de decisión)

Reorientación del feedback: la variable a optimizar son los TOKENS que cuesta
mirar una pantalla para decidir el siguiente paso. La lógica corre del lado del
dispositivo y devuelve un veredicto. Validado con py_compile (el sandbox estaba
caído para los tests de lógica pura; la lógica —parser, normalización, lista
negra, matching de nodos— replica patrones ya validados). PENDIENTE reinicio.

**Añadido**
- `adb_tap_texto(serial, texto, timeout, parcial, confirmado, donde)` — busca el
  texto/content-desc, saca el centro y tapea, en UNA llamada. Espera a que
  aparezca (no tapea al vacío) y sobrevive a que muevan el botón. Lista negra del
  POS (cierre de turno, anulación, borrar llaves, reversa, devolución): se niega
  salvo `confirmado=True`.
- `adb_esperar(serial, texto | patron_log, timeout, tags, donde)` — espera una
  condición en vez de un `sleep` adivinado. `texto`: aparición en la UI.
  `patron_log` (regex, filtra por `tags`): línea de logcat, con filtro por hora
  del device para ver solo lo nuevo — aserción determinista y barata.
- `adb_guion(serial, archivo, paquete, desde, origen, donde)` + módulo nuevo
  `guion.py` — corre un guión de UI del lado del dispositivo; devuelve UNA línea
  si pasó, y captura + textos de pantalla + logcat ante el primer fallo. Verbos:
  `inicio` (logcat 16M/limpio + force-stop + relanzar), `tap`, `permitir`,
  `esperar`, `esperar_log`, `verificar`, `no_debe`, `atras`, `captura`.
  Robustez del feedback: doble volcado contra pantallas en transición, match por
  texto/desc (IDs vacíos en Compose), estado inicial forzado, lista negra en los
  tap. Presupuesto de tiempo por llamada con reanudación (`desde=K`), porque el
  cliente MCP corta las llamadas largas.
- Refactor: `adb_ui` ahora usa el extractor de nodos común (`_ui_nodos`), que
  también alimenta tap/esperar/guion.
- Corregido (prueba en vivo): el error transitorio de uiautomator ('null root
  node' mientras la app carga/anima, típico tras `inicio`) se propagaba como
  excepción y crasheaba la tool. Ahora `_ui_nodos_estable` lo absorbe y el poll
  de esperar/tap reintenta hasta el timeout; `verificar`/`no_debe` reintentan
  ante volcado vacío; y la tool `adb_guion` nunca propaga (devuelve un error
  limpio).
- Timeout configurable por paso en el guión: `esperar 35 <texto>` /
  `esperar_log 40 <regex>` (entero al inicio del arg = timeout en s). Necesario
  para el cold-start del POS tras `inicio` (>15s) y para esperar el resultado.
- `esperar_log` ahora grepea el buffer reciente (`-t 2000`) SIN filtro por hora
  del device: es robusto a que el guión pause entre el disparo y el wait (el
  evento ya logueado no se pierde), y elimina la parte finicky del formato de
  hora. En un guión, `inicio` hizo `logcat -c`, así que no hay falso positivo.
- Rendimiento (feedback en vivo): `tap` y `esperar` ahora hacen UN solo volcado
  por intento (antes doble); el reintento del loop ya cubre las transiciones, así
  que cada paso baja a la mitad. El doble volcado queda solo en `verificar`/
  `no_debe`. Nuevo verbo/tool `escribir <dígitos>` (`adb_escribir`): teclea una
  cifra completa ubicando el teclado con UN volcado y tapeando todo de un saque,
  sin esperar entre teclas — reemplaza N taps por dígito (montos mucho más rápidos).
- Acciones ENCADENADAS con `+` (feedback en vivo): un segmento por acción sobre
  la MISMA pantalla, resueltas con UN solo volcado. `escribir 4730+Continuar`
  (teclea el monto y toca Continuar); `tap 10%+Continuar` (dos taps). Cada
  segmento se teclea si es solo dígitos, o se tapea si es texto. Colapsa varios
  pasos/volcados en uno. (No encadenar textos de la lista negra.)
- Más velocidad (feedback "esperar menos"): (a) el volcado usa UN round-trip adb
  (`uiautomator dump <ruta> && cat <ruta>`) en vez de dos — más rápido en cada
  paso; (b) los `esperar` intermedios son redundantes: `tap`/`escribir` ya
  esperan a que su target aparezca, así que se sacan del guión; (c) el resultado
  se detecta por LOGCAT (`APROBADO` se loguea apenas vuelve la autorización,
  antes de dibujar el voucher) — poll barato vs. volcar la UI cada 2s; (d) nuevo
  verbo `limpiar_log` (logcat `-G 16M` + `-c`, rápido, SIN force-stop) para poder
  asertar por log en el guión rápido sin cold-start.

### Ronda 6 — automatización de UI del POS

Dos tools nuevas para cerrar el loop de QA en el POS sin tapear por píxel.
Validado (py_compile + parseo de un dump uiautomator de ejemplo; firma de
`Image` confirmada contra el venv). PENDIENTE reinicio para cargar.

**Añadido**
- `adb_captura(serial, donde)` — captura la pantalla y devuelve la IMAGEN (PNG)
  directamente, en UNA llamada (sin el rodeo screencap → pull → stage). Usa
  `exec-out screencap -p`; en local a memoria, en remoto por temporal + SFTP.
  El server la devuelve como contenido de imagen (`FastMCP Image`).
- `adb_ui(serial, solo_clickeables, donde)` — `uiautomator dump` PARSEADO: por
  cada elemento con texto / content-desc / clickable, el CENTRO (x,y) para
  tapear POR TEXTO en vez de por píxel, si es clickeable, su clase y su
  resource-id. Si un botón se mueve, no se rompe la coordenada; y se pueden
  planear varios pasos por llamada. Tras el centro, `adb_shell "input tap x y"`.

### Ronda 5 — feedback de la sesión Kotlin/POS (varias decenas de llamadas)

Implementado y validado (py_compile de cada archivo + tests de lógica pura:
glob/regex, tope de resultados, allowlist read-only, pista de escape unicode,
alias `linea`, espejo de rutas de backup). PENDIENTE reinicio para cargar.

**Mejorado**
- `buscar_contenido`: `max_resultados` (tope 200 por defecto) — al alcanzarlo
  corta y avisa, en vez de devolver un muro de coincidencias. 0 = sin tope.
- `buscar_nombre`: si el patrón no compila como regex y parece un glob (`*.apk`,
  que daba "nothing to repeat"), se interpreta como glob. Si es regex inválida y
  no parece glob, mensaje claro en vez de traceback.
- `editar_linea`: parámetro `linea=N` (alias de desde=hasta=N) para editar una
  sola línea sin el error de schema al pasar `linea`.
- `run`: allowlist de SOLO LECTURA (git status/log/diff/show/branch, ls, dir,
  cat, findstr, grep, head, tail, ...) encadenables con `&&`/`;`, sin
  redirecciones/pipes/background: corre sin confirmación en lugares no sensibles.
- Backups ESPEJAN la ruta relativa del archivo en `.witral/bak`
  (`.witral/bak/<ruta>/<nombre>.<ts>.bak`): dos archivos con el mismo nombre en
  módulos distintos ya no comparten namespace de backup.
- `adb_install`: encabeza la respuesta con `Dispositivo: <modelo> (serial N)`
  — el POS puede cambiar de serial entre pruebas y eso explica params ausentes.

**Diagnóstico**
- Las tools de edición detectan el caso de escape `\uXXXX` desescapado por la
  capa JSON/MCP (ancla llega con el carácter, el archivo tiene el escape
  literal) y lo avisan en el error, sugiriendo anclar en ASCII adyacente.
- Documentada la limitación de verificación real de Kotlin (kotlinc de un solo
  archivo = falsos positivos sin classpath; gradle local Windows bloqueado por
  el sandbox) y la mitigación con `buscar_contenido` del símbolo.

### Ronda 4 — feedback de la sesión de dos días (25 commits / ~40 migraciones)

Fricciones ordenadas por dolor. Implementado y validado (py_compile de cada
archivo + tests de lógica pura del splitter SQL, el parser de rutas, el armado
de contexto de grep y la rotación de backups). PENDIENTE el reinicio para
cargar y la verificación en vivo.

**Añadido**
- `run_esperar(id, hasta_segundos, lineas, donde)` — el freno nº1: esperar
  escaneos largos obligaba a decenas de `sleep 44` + `run_status` a ciegas.
  Ahora Witral bloquea del lado servidor y vuelve AL INSTANTE cuando el trabajo
  termina (chequeo liviano cada 1-3s). Como el cliente MCP corta las llamadas
  largas, cada llamada se topa en ~40s y, si sigue, pide volver a llamar —
  igual colapsa el polling.
- `desplegar(origen, destino, servicio, prueba_url, espera, confirmado)` — el
  patrón más repetido de la sesión (copiar → restart → esperar → curl de humo)
  en UNA llamada. origen/destino en forma compacta `lugar:ruta`. Requiere
  confirmado=True (escribe en server + reinicia servicio).

**Mejorado**
- `buscar_contenido`: parámetros `antes`/`despues` (contexto -B/-A de grep). El
  match llega con su entorno, sin un `leer` posterior. Grupos separados con `--`
  y líneas de contexto con `-` (estilo grep). Sin contexto, formato clásico.
- `copiar`: forma compacta `origen="local:miapp/web/app.py"`,
  `destino="wedwed:/srv/…"` (además de los 4 parámetros explícitos). El prefijo
  se toma como lugar solo si es un lugar conocido, así `C:\…` y `/srv/…` no se
  confunden.
- `psql`: en lugar NO sensible con bloque MIXTO (SELECT + UPDATE), corre las
  LECTURAS al toque y pide confirmación solo por las ESCRITURAS — se acabó el
  doble viaje por un SELECT escondido entre escrituras.
- `editar_linea`: `hasta` es opcional (toma `desde`) — para una sola línea ya no
  hay que repetir el número.

**Corregido / robustez**
- Reintento ante caída de conexión (WinError 10054 / "server closed the
  connection"): en remoto, si el canal SSH cacheado está muerto y el comando NO
  llegó a correr, se reconecta y reintenta una vez (si cae DESPUÉS de lanzar, no
  se reintenta en silencio, para no duplicar escrituras); en psql local, un
  reintento único ante caída de conexión SOLO para lecturas.
- Rotación de backups: `.witral/bak` ya no crece sin límite. Se conservan los 12
  backups más nuevos de cada archivo y se podan los de más de 30 días (local y
  remoto).

**Mantenimiento / limpieza**
- Comillas de shell POSIX unificadas en `transporte.comillas` (origen único): se
  eliminaron 5 copias idénticas de `_q`/`_quote` en archivos/basedatos/sistema/
  trabajos/transporte (ahora aliasan `_q = T.comillas`).
- `buscar_nombre`/`buscar_contenido` ya no recorren `.venv`, `__pycache__`,
  `.mypy_cache`, `.pytest_cache`, `.ruff_cache`, `dist`, `.idea`, `.vscode` (antes
  la búsqueda se iba a decenas de miles de líneas en el entorno virtual).
- Removidos imports redundantes de `os`/`tempfile` en `transporte._ejecutar_local`.
- Eliminado `server/lugares.json` residual (config carga `server/witral/lugares.json`,
  junto al paquete). Movido a papelera.
- `references/acciones.md` y `references/flujos.md` actualizados al toolset actual
  (se quitaron `info`/`gradle_task`/`psql -f`; se agregaron run_async/run_esperar/
  desplegar/psql por stdin/psql_aplicar origen/git_publicar/contexto de búsqueda);
  apuntan a `WITRAL_PARA_CLAUDE.md` como referencia canónica.

### Corregido

- `run_async` en Windows local: el lanzamiento usaba `DETACHED_PROCESS` combinado con
  `CREATE_NO_WINDOW` (flags mutuamente excluyentes); sin consola, las console-apps
  (ping, timeout, el host de powershell) corrían mudas o morían al instante con salida
  vacía. Ahora solo `CREATE_NO_WINDOW` (consola oculta propia): verificado con A/B que
  powershell y ping capturan su salida completa. El resto del ciclo (echo/dir, estado,
  matar árbol, listar) ya había pasado la verificación en vivo.

### Añadido

- **Buzón asíncrono** (nuevo módulo `trabajos.py`) — el freno nº1 del feedback: el
  cliente MCP corta las llamadas largas (~60s), así que los trabajos de minutos no caben
  en `run`. Tres tools nuevas:
  - `run_async(comando, donde, confirmado)`: lanza detached y devuelve un id al
    instante. El detach usa el patrón probado en la práctica (`setsid sh -c … </dev/null`
    en unix/remoto; `.cmd` DETACHED con grupo propio en Windows local). cwd = raíz del
    lugar. El estado vive en disco (`.witral/jobs/<id>/`: cmd.txt, pid, out.log, err.log,
    codigo) y sobrevive a reinicios del servidor.
  - `run_status(id, donde, lineas)`: corriendo/terminado + código + últimas líneas de
    out/err. Sin id, lista los últimos trabajos del lugar. Lectura libre.
  - `run_matar(id, donde, confirmado)`: mata el ÁRBOL completo del trabajo
    (`taskkill /T` / kill del grupo) y lo marca como 'matado'.
- `subir_b64(archivo, contenido_b64, donde, anexar_trozo)`: escribe BYTES decodificados
  de base64 en el lugar — el puente para traer binarios o contenido grande desde afuera
  (p. ej. el sandbox de análisis de Claude) sin pelear con el escapado JSON. Con
  `anexar_trozo=True` sube archivos grandes por trozos.
- `leer`: parámetro `cola=N` (últimas N líneas, numeradas con su número real; en remoto
  usa tail sin bajar el archivo) y **autodefensa**: un archivo grande leído sin rango ya
  no se vuelca entero — devuelve el comienzo + totales + cómo seguir (rango, cola o
  buscar_contenido). Resuelve el tope de tokens con results.tsv y similares.
- `WITRAL_PARA_CLAUDE.md`: nueva sección "Recetario" con lo que NO se puede hacer y sus
  alternativas (trabajos largos, puente sandbox↔lugar, archivos grandes, etc.).
- `psql`: parámetro `base` — apunta a otra base del mismo lugar sin tocar config
  (override del `-d`). También en `psql_aplicar`.
- `psql_aplicar`: parámetro `origen` — el lugar donde vive el `.sql` (por defecto el
  mismo de la base). Witral LEE el archivo con sus tools de archivo y manda el contenido
  por stdin al psql del lugar de la BASE, desacoplando "dónde está el .sql" de "dónde
  corre psql". Resuelve el caso de bases detrás de túnel (el psql no ve el filesystem
  local) sin el boilerplate psycopg.
- `http_request`: parámetros `a_archivo` y `max_salida`. Con `a_archivo` el cuerpo de la
  respuesta se guarda en esa ruta del lugar (curl `-o` en remoto) y solo vuelven status +
  tamaño + ruta — respuestas grandes ya no atascan el transporte MCP (el timeout de 4 min
  con JSON grandes). `max_salida` acota el cuerpo inline con aviso explícito de truncado.
- `run`: parámetro `max_salida` (truncado con aviso) y directorio de trabajo fijado a la
  raíz del lugar — las rutas relativas ahora se resuelven de forma predecible.
- `git_publicar`: parámetro `excluir` (pathspec `:(exclude)`) para dejar archivos sueltos
  fuera del add. Además, al agregar todo, los NUEVOS (untracked) se listan explícitamente
  tanto en el mensaje de confirmación como en la salida — se acabaron los polizones.
- Truncado global de salidas en `_fmt` (40k chars) con aviso explícito de cuánto se
  muestra y cuánto había.
- Host keys SSH con TOFU: la primera conexión a un host guarda su clave en
  `~/.witral/known_hosts`; si después cambia, la conexión falla con aviso de posible
  MITM en vez de aceptarla en silencio (reemplaza `AutoAddPolicy`).

### Cambiado

- `_ejecutar_local` pasa de `subprocess.run` a `Popen` con **matanza del árbol de
  procesos** en el timeout (`taskkill /T /F` en Windows, `killpg` en unix con
  `start_new_session`). Con `shell=True` el comando real es un nieto: matar solo al hijo
  directo dejaba al nieto sujetando los pipes y el drenaje interno se colgaba para
  siempre — la tool no devolvía ni el 124 y el MCP cortaba a los 4 minutos. Ahora el
  timeout devuelve 124 al instante, con el árbol terminado. Un comando inejecutable
  devuelve 127 con mensaje en vez de excepción.
- `psql` ahora manda el SQL por **stdin** en vez de `-c`: con varias sentencias en una
  llamada se muestran TODOS los result sets, no solo el último. Resuelve el incidente de
  la consulta doble que ocultó un SELECT y llevó a duplicar tablas.
- Decodificación de salida de subprocesos locales: UTF-8 primero, con fallback al
  codepage OEM de la consola. Elimina el mojibake ("MigraciÃ³n") en la salida de commits
  y de psql (que además ahora fija `PGCLIENTENCODING=UTF8`).
- Blindaje anti-prompt en comandos locales: `GIT_TERMINAL_PROMPT=0` y
  `GCM_INTERACTIVE=never` en el entorno — git falla al instante con mensaje claro en vez
  de colgarse esperando credenciales.
- `_ejecutar_remoto`: **EOF de stdin garantizado** (`shutdown_write` siempre). Cualquier
  comando remoto que leyera stdin (python con `sys.stdin`, `cat`, psql) colgaba hasta el
  timeout MCP de 4 minutos; ya no.
- Timeout remoto con el mismo contrato que el local: devuelve código 124 con mensaje, en
  vez de dejar subir `socket.timeout` crudo.
- Carga de config **fail-soft por lugar**: un lugar/identidad mal formado ya no borra a
  los demás; se cargan los válidos y se reporta solo lo roto.
- Guard para Windows remoto: `_ejecutar_remoto` falla con mensaje claro (el quoting y
  `cd &&` asumen shell POSIX) en vez de mandar sintaxis rota.
- `look_for_keys` solo cuando no hay ni clave ni password configurados (evita intentos
  de autenticación de más en servidores estrictos).

### Añadido (sesión anterior)

- `http_request`: parámetros `params_json` y `donde`. `params_json` recibe los query
  params como JSON y Witral los percent-encodea en Python (urlencode, UTF-8) antes de
  armar la URL, así el texto no-ASCII (ü, ñ) llega intacto sin pelear con el locale del
  shell — resuelve la fricción de la ü rota en `curl` vía `run`. `donde` permite hacer la
  petición DESDE un lugar remoto (arma y ejecuta curl allí; el cuerpo viaja por stdin con
  `--data-binary @-`), útil para servicios que solo escuchan en localhost del server.

- `git_clone(url, destino, rama, donde)`: clona un repositorio en `destino`. El destino
  no debe existir todavía y en local se acota a la raíz autorizada (no se puede clonar
  fuera de ella); en remoto se interpreta en ese lugar. `rama` opcional clona solo esa
  rama (`--branch`). No pide confirmación (es solo descarga, no publica ni destruye),
  igual que `git_pull`/`git_fetch`. Timeout amplio (300s) por si el repo es grande.
- `editar_literal`: parámetro `verificar` (igual que `editar_linea`), corre
  verificar_sintaxis tras editar y agrega el resultado en la misma respuesta.

### Cambiado

- Backup remoto de edición: los `.bak` en lugares remotos ahora van a `~/.witral/bak/`
  del lugar (igual que la papelera remota), NUNCA al lado del archivo editado. Antes
  quedaban en el árbol de trabajo y ensuciaban el `git status` de repos remotos.
- `editar_linea` con `ancla`: el ancla ahora puede ser **solo las primeras líneas del
  rango**, no hace falta copiar todo el rango. Verifica que el inicio coincide (que ya
  protege del desfase) y el mensaje de error es más claro sobre qué se esperaba. Resuelve
  la fricción de tener que pasar el ancla completa.
- `git_show`: si `ref` es `rama:ruta` o `commit:ruta` (contiene `:`), vuelca el CONTENIDO
  de ese archivo en esa rama/commit en vez de `--stat`. Permite comparar la versión de un
  archivo entre ramas en un merge sin ir a otro clon.
- `git_commit`: parámetro `merge` — con `merge=True` y sin mensaje, sella un merge en curso
  usando el mensaje automático de git (`--no-edit`).

- `git_publicar(repo, mensaje, donde, rutas, empujar, forzar, confirmado)`: ciclo de
  commit completo en una pasada (status -> add -> diff --stat -> commit -> push),
  mostrando el diff antes del commit y parando si un paso falla. Ahorra encadenar las
  cinco tools a mano. Con `empujar=False` commitea solo local. Requiere `confirmado=True`
  cuando empuja.
- `editar_linea`: parámetro `verificar` — si es True, tras editar corre verificar_sintaxis
  sobre el archivo y agrega el resultado en la misma respuesta (ahorra una llamada al
  editar código).

- `convertir_eol(archivo, a, donde)`: convierte el fin de línea de un archivo entero a
  LF o CRLF. Para pasar archivos clonados en Windows a LF, o limpiar saltos mezclados.
- `adb_logcat(serial, tags, nivel, lineas, limpiar_antes, donde)`: captura logcat del
  dispositivo en modo dump (vuelca y sale, no streaming), con filtro por tag y nivel,
  tail de líneas y opción de limpiar el buffer antes. Cierra el ciclo de logs del POS
  sin copiar/pegar a mano.
- `datastore_get(serial, paquete, archivo, donde)`: lista las claves de un Jetpack
  DataStore (Preferences) de una app Android, con su tipo y valor decodificado. Solo
  lectura, vía run-as (app debuggable). Útil para inspeccionar parámetros del POS.
- `datastore_set(serial, paquete, archivo, clave, valor, tipo, donde, confirmado)`:
  cambia el valor de UNA clave en un Jetpack DataStore (Preferences) dejando el resto
  intacto, decodificando/recodificando el protobuf correctamente (respeta los length
  prefixes). `tipo="auto"` detecta y respeta el tipo actual de la clave. Pensado para
  alternar parámetros en QA sin UI (ej. operativa REST/RETAIL). Hace backup en /sdcard
  y `force-stop` antes de escribir (DataStore cachea en memoria); requiere
  `confirmado=True` y relanzar la app después. Nueva sección "Android DataStore" en
  `movil.py`.
- `verificar_sintaxis`: agrega perfiles JSON/YAML/TOML con validación nativa por librería
  Python (json/pyyaml/tomllib), que da línea y columna del error y funciona local y remoto.

### Cambiado

- **Fusiones de tools** (menos superficie, mejor descubrimiento):
  - `leer` absorbe a `leer_rango`: `leer(archivo, desde, hasta)` con rango opcional
    (sin rango = archivo completo).
  - `editar_linea` absorbe a `editar_anclado`: parámetro `ancla` opcional; con ancla
    verifica el contenido antes de editar, sin ancla edita directo.
  - `buscar_contenido` absorbe a `buscar_en_archivo`: el parámetro `objetivo` acepta un
    archivo o una carpeta; siempre devuelve `ruta:linea: texto`.
  - `git_remote` absorbe a `git_remote_add`: sin `nombre`/`url` lista, con ellos agrega.
- `editar_literal`: ahora normaliza saltos de línea (solo si el archivo es CRLF) antes de
  comparar, así no falla con bloques multilínea cuando el archivo tiene CRLF y el `viejo`
  viene en LF. Era la fricción nº1 de uso.

- `verificar_sintaxis(archivo, donde)`: red rápida antes de mover o compilar, en dos
  capas. **Universal** (siempre, todos los lenguajes): balance de `()[]{}`, comillas y
  comentarios sin cerrar, ignorando strings y comentarios; funciona local y remoto.
  **Nativa** (si el binario está y el lugar es local): chequeo real con `node`/`python`/
  `php`/`gcc`/`perl`/`ruby`. Reconoce kt, kts, java, c, h, cpp, js, jsx, ts, php, py,
  sql, html, xml, css, sh, rb, pl. Nuevo módulo `sintaxis.py`.
- `editar_anclado(archivo, desde, hasta, ancla, nuevo, donde)`: edición por rango que
  **verifica** que el contenido actual coincida con un ancla esperada antes de tocar el
  archivo; si no coincide, aborta y muestra esperado vs encontrado. Une la inmunidad a
  CRLF de `editar_linea` con una red contra perder la cuenta de líneas. Es el modo de
  edición más seguro.
- `editar_linea` y `editar_anclado` ahora devuelven el fragmento resultante (líneas
  editadas ± 2 de contexto), para verificar el cambio sin un `leer_rango` aparte.
- `INSTALL.md`: guía de instalación paso a paso (requisitos, config, conexión a
  Claude Desktop, problemas frecuentes), enlazada desde el README.
- `gradle_build`: compila con el `gradlew` del proyecto. En unix/remoto compila
  y devuelve la salida; en local Windows avisa que el build debe correrse en una
  terminal propia (ver más abajo).

### Corregido

- **Modos de falla: fallar rápido y claro en vez de colgarse o engañar.**
  - `psql`: agrega `-w` (nunca pedir password interactivo), `PGCONNECT_TIMEOUT=10`
    y baja el timeout total a 60s. Si la base pide password y no hay credencial,
    falla al instante en vez de colgarse minutos esperando un prompt.
  - SSH: el fallo de conexión se traduce a un mensaje según su causa (host no
    resuelve / conexión rechazada / autenticación rechazada / timeout) en vez de
    un seco "timed out". Agrega `banner_timeout` y `auth_timeout`.
  - `editar_literal`: si el bloque `viejo` no aparece pero el `nuevo` ya está
    presente, avisa que la edición probablemente ya se aplicó, en vez de un seco
    "no aparece" que induce a dudar.
- Consistencia de rutas: `adb_install` (APK) y `psql_aplicar` (`.sql`) ahora
  normalizan la ruta en local igual que las tools de archivo (acepta relativa
  contra la raíz o absoluta, acotada a la raíz). Antes fallaban con rutas
  relativas porque adb/psql las interpretaban desde su propio directorio.

### Cambiado

- Subprocesos locales: el `stdin` pasa de `DEVNULL` a un pipe vacío (`input=""`),
  para no romper el selector NIO de la JVM y mantener a git sin colgarse.
- `gradle_task` → `gradle_build`.

### Eliminado

- `run_no_sandbox` y `gradle_task`.

### Notas

- Se investigó a fondo ejecutar el build dentro del MCP en local Windows (el
  sandbox del cliente bloquea los sockets loopback que Gradle/Java necesitan).
  Se probaron flags de proceso, capas de shell y tareas programadas (`schtasks`),
  sin un resultado fiable: las tareas creables quedan "Solo interactivo" y no
  ejecutan, y las no interactivas dan *Acceso denegado*. Conclusión: en local
  Windows el build se corre en una terminal propia y witral despliega el APK.
  Detalle en las Notas técnicas del README.

## [0.2.0] - 2026-06-17

### Añadido

- **`run`**: ejecuta un comando arbitrario en cualquier lugar (local o remoto)
  con el eje `donde`. Siempre requiere `confirmado=True` y empuja hacia las tools
  tipadas. Generaliza y reemplaza a `ssh_run`.
- **Tools de sistema** que ramifican por el SO del lugar (Windows vs unix):
  - `procesos` — lista procesos (`tasklist` / `ps aux`). Solo lectura.
  - `matar_proceso` — mata por nombre/patrón (`taskkill` / `pkill`). Requiere confirmación.
  - `servicio` — status/start/stop/restart (`sc` / `systemctl`). `status` es lectura.
- **Campo `so` por lugar** (`windows` | `unix`) en la config: autodetectado para
  el lugar local, `unix` por defecto en remotos, declarable. Permite, por ejemplo,
  manejar un Windows remoto accesible por SSH con `"so": "windows"`.

### Cambiado

- `ssh_run` eliminado; su funcionalidad la cubre `run` (que además funciona en local).

## [0.1.0] - 2026-06-17

Primera versión pública. Servidor MCP con el modelo **lugares × acciones**:
cada acción opera sobre un *lugar* (local o remoto) según el parámetro `donde`.

### Añadido

**Núcleo**
- Modelo de *lugares* configurables vía `lugares.json` (local + remotos por SSH),
  con resolución por nombre y conexiones SSH cacheadas por lugar.
- Lugar `local` siempre garantizado, con raíz autorizada para operaciones de archivo.
- Política de seguridad: destinos desconocidos no se conectan a ciegas; acciones
  destructivas requieren `confirmado=True`; lugares `sensible` refuerzan la confirmación.
- Acotamiento de rutas a la raíz autorizada (`normalizar`), inmune a escapes con `..`.

**Archivos** (eje `donde`, local o remoto vía SFTP)
- Leer (`leer`, `leer_rango`), escribir (`escribir`, `anexar`), editar
  (`editar_literal`, `editar_linea`) con backup automático y preservación de fin de línea.
- Listar, crear carpetas, mover, buscar en archivo.
- Borrado a papelera recuperable (`borrar`) y vaciado definitivo (`vaciar_papelera`).
- Copia de archivos entre lugares (`copiar`) por SFTP.

**SSH y base de datos**
- `ssh_run` para comandos puntuales en lugares remotos.
- `psql` (lectura libre; sentencias destructivas requieren confirmación) y
  `psql_aplicar` para migraciones.

**Git**
- Lectura: `git_status`, `git_log`, `git_diff`, `git_branch`, `git_show`.
- Transporte: `git_pull`, `git_fetch`, `git_add`, `git_commit`, `git_push`.
- Inicialización y remotos: `git_init`, `git_remote`, `git_remote_add`.
- `git_push` configura el upstream automáticamente en el primer push y admite
  `forzar=True` (usa `--force-with-lease`).
- `git_reset_hard` (destructivo, requiere confirmación).

**Identidades git**
- Sección `identidades` en la config (nombre, email y `usuario_git` reservado).
- Campo `identidad` por lugar para fijar la identidad por defecto de sus repos.
- Tool `git_identidad` que aplica el autor del commit (`user.name`/`user.email`)
  a un repo, por defecto del lugar o forzando una identidad concreta.

**Red, móvil y búsqueda**
- Red: `ping`, `http_request`, `tcp_socket`.
- Android/ADB: `adb_devices`, `adb_shell`, `adb_install`, `adb_forcestop`, `adb_relanzar`.
- Build: `gradle_task`.
- Búsqueda: `buscar_nombre` (por nombre) y `buscar_contenido` (grep).

### Robustez

- **Subprocesos sobre transporte stdio**: los comandos locales se ejecutan con
  el `stdin` cerrado (`DEVNULL`) y `GIT_TERMINAL_PROMPT=0`, evitando cuelgues por
  competir con el canal del protocolo MCP o por prompts invisibles de git.
- **Rutas de git** resueltas con `-C <repo>` y normalizadas contra la raíz; timeout
  de 20s en operaciones git.
- **Config tolerante a fallos**: un `lugares.json` inválido ya no tumba el servidor.
  Witral arranca con el lugar `local` y reporta el error (con línea y columna) en
  las herramientas que dependen de la config.

[No publicado]: https://github.com/rapiman/Witral/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/rapiman/Witral/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/rapiman/Witral/releases/tag/v0.1.0
