# Witral — historial de sesiones

Notas de cada ronda de trabajo sobre Witral, tal como quedaron en la guía
hasta la ronda 18. Se movieron acá en la ronda 21 para que
`WITRAL_PARA_CLAUDE.md` quede con lo que se usa día a día (catálogo, tabla,
limitaciones, recetario). Lo nuevo de cada ronda va en `CHANGELOG.md`.

Incluye también la nota de autenticación de git con varias cuentas de GitHub
(una llave SSH por cuenta y por máquina) y las verificaciones en vivo.

---


### Ultima sesion (2026-10-04, ronda 18: sesion conducida por un agente)

Fricciones de un consumidor que no puede mirar la pantalla ni recordar estado entre
llamadas. Detalle en el CHANGELOG. Resumen:

1. `id="ultimo"` en `run_status`/`run_esperar` y lista de trabajos ante un id inexistente.
2. Delta `desde_out`/`desde_err` con pie `[delta]`; `run_async(..., al_terminar=...)`
   (corre tambien al fallar o con `run_matar`, `WITRAL_CODIGO`, log aparte, tope 60s).
3. `run` se niega ante SQL inline aunque venga `confirmado=True` (escape `sql_inline=True`);
   regla BEGIN/ROLLBACK en `sql` y en el recetario.

Validado con `server/pruebas_ronda18.py` (incluye procesos reales para `al_terminar` en
Windows) y las rondas 14-17 en verde. Hecha en finoli, que estaba dos rondas atras: se trajo
`origin/main` (20fac87) antes de empezar.

PENDIENTE: reinicio completo de Claude Desktop + conversacion nueva (firmas nuevas de
`run`, `run_async`, `run_status`, `run_esperar`) y verificacion en vivo: un `run_async` con
`al_terminar` en wedwed (el camino unix remoto solo tiene prueba de texto, no de ejecucion).

### Sesion anterior (2026-09-10, ronda 17: sesion de sitio web)

Cinco puntos. Validado con `server/pruebas_ronda17.py` (35 aserciones) y las rondas 14-16 en
verde.

1. **`sincronizar(origen, destino, excluir, borrar, seco, confirmado)`** — faltaba sincronizar
   un ARBOL, no un archivo. El `--delete` no corre a ciegas: sin `confirmado` se hace un ensayo
   y vuelve la lista exacta de lo que se borraria. El riesgo real no era el rsync sino decidir
   mirando el COMANDO en vez de mirar los ARCHIVOS.
2. **Capa nativa de `verificar_sintaxis` en lugares REMOTOS.** Corre el verificador por SSH
   sobre el archivo que ya esta alla. Antes se degradaba a la capa universal justo donde estan
   instalados php, node y tsc. Ademas `verificar_tipos(proyecto)` = `tsc --noEmit`, que es lo
   que atrapa el `npm run build` que devuelve 0 con errores de TypeScript adentro.
3. **`leer_varios` y `listar` con varias rutas.** El problema era de INCENTIVOS: una tool por
   llamada empujaba a encadenar seis comandos con `&&` por `run`, o sea que lo barato era lo
   inseguro. En remoto ambas resuelven con una sola ida y vuelta.
4. **`editar_literal` acepta `buscar`/`reemplazar`** como alias de `viejo`/`nuevo`, y si falta
   el texto lo dice en castellano en vez de volcar la validacion cruda.
5. **`leer(esquema=True)`** — el indice del archivo (encabezados de .md, firmas de codigo) con
   numeros de linea. Es el primer paso natural ante un archivo largo, y el que dice que rango
   pedir despues.

Lo que el feedback confirma que NO hay que tocar: `escribir` conservando el fin de linea y
diciendolo; el backup de `editar_literal` con la ruta a la vista; el corte a 45s con codigo 124
y el consejo de pasar a `run_async`; y `psql` con `base=` (por `run`, psql pide autenticacion
y falla).

### Sesion anterior (2026-08-28, ronda 16: feedback de un dia entero de uso)

Seis puntos, ordenados por lo que costo tiempo. Validado con
`server/pruebas_ronda16.py` (27 aserciones) mas las rondas 14 y 15 en verde.

1. **`run_esperar(id, hasta_patron=...)`** — el que mas rendia. Nueve llamadas seguidas para
   una bateria, ocho devolviendo "sigue CORRIENDO", cuando quien llama YA SABE que linea
   espera. Ahora la espera puede terminar por PATRON (regex sobre out.log + err.log) y no solo
   por muerte del proceso: vuelve con la linea que matcheo. Como el tail de los logs ya se
   hacia para mostrar el estado, el costo del grep es despreciable. Si el trabajo termina sin
   que el patron aparezca, vuelve igual y lo dice.
2. **`escribir` crea la carpeta destino** tambien en REMOTO. En local ya lo hacia: la
   asimetria entre los dos lados era el bug, y el `[Errno 2] No such file` de sftp ni siquiera
   decia que faltaba la carpeta.
3. **`sql`/`psql`: topes propios y VEREDICTO.** La sentencia se corta a los 40s del lado del
   servidor y la llamada a los 45s del lado de Witral. Que corte el servidor es lo que permite
   afirmar que la sentencia quedo deshecha. Ante un fallo, la respuesta dice cual de los tres
   casos fue: no se envio / se envio y se cancelo / se envio e INDETERMINADO.
4. **Archivos de MB desde el sandbox**: no es codigo, es receta (seccion 5). `subir_b64` no da
   para eso y ahora lo dice; el camino es puente de dispositivos -> maquina -> `copiar` (SFTP).
5. **`editar_literal` ambiguo dice DONDE**: cuantas veces aparece y en que lineas, con la
   linea completa. Se ajusta el contexto en un intento y no en tres.
6. **EOL**: `escribir` conserva el fin de linea del archivo que sobrescribe (las tools de
   edicion ya lo hacian). Se acabo detectar y restaurar CRLF/LF a mano en cada parche.

Lo que el feedback confirma que NO hay que tocar: el eje `donde`, los mensajes de error que
explican el porque y no solo el que, y que los jobs de `run_async` sobrevivan a reinicios y al
puente (con `.witral/jobs/<id>/` se recuperaron salidas despues de una caida).

### Sesion anterior (2026-08-18, ronda 15: bugs y fricciones de dos jornadas Android/POS)

Tres bugs, cuatro fricciones y una pasada de idioma. Validado con
`server/pruebas_ronda15.py` (45 aserciones, todas OK) y con `import witral.server` limpio.

1. **`run_esperar` ya no puede afirmar tres cosas incompatibles.** Reportaba a la vez "sin
   codigo y proceso no encontrado", `BUILD SUCCESSFUL` y "sigue CORRIENDO". Eran tres
   fuentes separadas: el estado miraba solo si existia el archivo `codigo`, el log se
   volcaba crudo, y el pie de "volver a llamar" se decidia por reloj. Ahora hay UNA funcion
   (`trabajos._diagnostico_local`) que decide entre `no_existe | corriendo | terminado |
   terminado_sin_codigo` mirando las tres entradas —archivo `codigo`, proceso vivo, cierre
   del log— y todo el texto se deriva de ella: si el estado es terminal, el pie de "volver a
   llamar" es inalcanzable. Cuando el proceso ya no esta y el log cierra en `BUILD
   SUCCESSFUL`/`BUILD FAILED`, se informa el codigo INFERIDO en vez de declarar "abortado".
   **Causa raiz encontrada**: en batch, invocar otro `.bat`/`.cmd` sin `call` TRANSFIERE el
   control y el script que llama nunca retoma — con el comando inline, `gradlew.bat`
   terminaba el wrapper y la linea que escribe `codigo` no llegaba a correr. El comando
   ahora va en su propio `.cmd` invocado con `call`.
2. **El fix del sandbox de la JVM se mudo al transporte** (ver seccion 4).
3. **Los errores de Kotlin estan en `err.log`, no en `out.log`** (Gradle los emite por
   stderr). Corregido el mensaje y, mejor, agregada `gradle_errores(job_id)` para no
   depender de recordarlo.
4. `adb_install(..., permitir_downgrade=True)` y traduccion de los fallos de install;
   `adb_estado_app`; `adb_pull`/`adb_push` (con `run-as` y bytes crudos); tool `sqlite`.
5. `buscar_nombre` recibe `objetivo`, igual que `buscar_contenido` (`proyecto` sigue como
   alias), y la descripcion de `run` dice explicitamente que en Windows el shell es cmd y no
   bash: no hay heredocs (`<<EOF` muere con "no se esperaba << en este momento"), y la
   alternativa es `shell="powershell"` con here-string o escribir el archivo aparte.
6. **Idioma**: pasada de voseo a español neutro sobre las descripciones de tools y la
   documentacion (96 reemplazos, script `server/neutralizar_idioma.py`, reejecutable). Las
   entradas viejas del CHANGELOG quedan como historia.

PENDIENTE: reinicio completo de Claude Desktop + conversacion nueva (hay tools NUEVAS:
`gradle_errores`, `adb_estado_app`, `adb_pull`, `adb_push`, `sqlite`, y `secreto` de la
ronda 14). Despues, verificacion en vivo y commit.

### Sesion anterior (2026-08-18, ronda 14: feedback de una sesion Android/POS)

Feedback de una sesion larga (git + gradle + adb + datastore + edicion). Lo que brillo
quedo como esta: `datastore_get/set`, `adb_captura` devolviendo la imagen, `adb_ui` con
coordenadas parseadas, `run_esperar`, `git_publicar`, el backup de cada `editar_literal` y
el eje `donde`. Lo que rozo, atendido asi:

1. **`run` con tope propio (`segundos`, por defecto y tope 45).** Antes `run` esperaba 120s
   internos mientras el cliente MCP cortaba a los ~60: el resultado era una llamada muerta.
   Ahora Witral corta primero y devuelve codigo 124 con el aviso de saltar a `run_async`.
2. **`shell="auto"` por defecto.** Detecta las construcciones con las que cmd pelea
   (alternacion `\|` de findstr, `%%`, comillas anidadas/escapadas, comillas simples como
   agrupador) y envuelve en PowerShell avisandolo; ademas reintenta en PowerShell si cmd
   fallo por SU sintaxis o por comando no reconocido y el comando era de solo lectura. Con
   `&&`/`||` nunca desvia (PowerShell 5.1 no los soporta) y `%VAR%` tampoco cuenta como
   pelea (ahi cmd es lo que se quiso). Ya no hace falta pasar `shell="powershell"` a mano.
3. **Tool `secreto` + `http_request(auth=...)`.** Lee el Credential Manager de Windows por
   ctypes (`CredReadW`/`CredEnumerateW`, sin dependencias) y NUNCA devuelve el valor: solo
   metadatos. El valor se usa por nombre en `auth="bearer:<cred>"` / `token:` / `basic:` /
   `header:<Nombre>:<cred>`, y se enmascara en toda salida. Cierra el hueco que llevaba a
   escribir scripts de PowerShell descartables para leer un token y probarlo.
4. **Puente inestable y archivos grandes**: no es codigo, es receta (seccion 5). El corte
   es del puente Cowork↔Desktop, no de Witral; lo que Witral aporta ya esta (estado de
   trabajos en disco, backups). La receta nueva es stagear el archivo grande al sandbox en
   vez de leerlo por rangos sobre un puente que se cae.

Validacion: `witral/server/pruebas_ronda14.py` (logica pura de `_motivo_powershell`,
`_envolver_shell`, `_huele_a_fallo_de_cmd`, parsing de `auth` y enmascarado, mas una
verificacion en vivo de que la estructura ctypes del Credential Manager responde).
PENDIENTE reinicio completo de Claude Desktop + conversacion nueva (hay una tool NUEVA,
`secreto`, y firmas cambiadas en `run`/`run_async`/`http_request`).

ATENCION: la copia `Proyectos\WITRAL_PARA_CLAUDE.md` (fuera del repo) quedo congelada en la
ronda 11. La version vigente es esta, la del repo.

### Sesion anterior (2026-08-11, ronda 13: motor sqlserver)

Witral pasa de "solo postgres" a "el motor es un eje". Detalle completo en el
CHANGELOG (ronda 13). Resumen operativo:

- Tool nueva `sql(donde, comando, confirmado, base)`; `psql` sigue como alias.
- Motor `sqlserver` via `sqlcmd` (ya venia instalado en finoli con las ODBC 170
  Tools). No hay cliente Oracle en la maquina y `oracle` NO esta implementado.
- Lugares nuevos, todos locales (el cliente corre aca, la base esta detras de la
  VPN): desarrollo, QA y replica sobre un mismo SQL Server 2017; los dos ultimos
  marcados `sensible` para que toda escritura pida confirmacion.
- VERIFICADO contra una base real corriendo `basedatos.py` con el venv: lectura
  multi-sentencia, acentos intactos, error de SQL que corta el lote con codigo 1,
  heuristica de destructivo, override de `base`, y limpieza del temporal.
- PENDIENTE: reinicio completo de Claude Desktop + conversacion nueva para que
  aparezca la tool `sql`.

### Sesion anterior (2026-08-07, ronda 12: instalacion en la maquina finoli)

Witral instalado y andando en una SEGUNDA maquina (`finoli`, usuario Windows
`insan`), con el repo en `D:\Proyectos\witral` y la raiz del lugar local en
`D:\Proyectos`. Nada del codigo de Witral cambio; lo que se hizo fue instalacion,
y de ahi salieron varios hallazgos que ya quedaron en la seccion 4.

ESTADO: MCP cargando en Claude Desktop (67 tools), `lugares` responde los 8
lugares, git sincronizado con `origin/main` y push por SSH funcionando.

1. **`instalar_witral.ps1`** (nuevo, commit `305c6fb`, en la raiz del repo) —
   instalador idempotente de punta a punta: instala Python y uv si faltan (tres
   planes de respaldo, refresca el PATH desde el registro), reconstruye el `.git`
   si la carpeta vino de un ZIP, arma el venv, prueba que el servidor importe y
   cargue la config, y registra el MCP en `claude_desktop_config.json` con
   respaldo previo. Parametros `-Repo -Raiz -Url -Nombre -Email` con defaults
   derivados de `$PSScriptRoot`. `INSTALL.md` gana la seccion "0. Atajo".
2. **NO CORRER EL INSTALADOR ELEVADO.** La leccion mas cara. Corrido como
   administrador (por winget), todo lo que crea —`.git`, `.venv`— queda del grupo
   Administradores, y Claude Desktop corre SIN elevar: `git config` falla con
   "could not write config file .git/config: Permission denied" y el indice de git
   queda corrupto (los 29 archivos como modificados, con `git diff` VACIO y el SHA
   del working tree identico al del indice). Arreglo:
   `icacls "<repo>" /grant "<usuario>:(OI)(CI)F" /T /C /Q` elevado una vez, y
   despues reconstruir el indice —ni `update-index --refresh` ni `--really-refresh`
   alcanzan—: borrar `.git\index` y `git reset --mixed HEAD`.
   Recomendacion: winget aparte y elevado; el instalador, sin elevar.
3. **Convenciones para cualquier `.ps1`**: ASCII puro, CRLF y SIN here-strings.
   PowerShell 5.1 NO reconoce `@'...'@` en archivos con fin de linea LF y tira un
   error de parseo que senala lineas sin relacion con el problema real.
4. **`python -c "..."` por `run` llega destrozado**: PowerShell 5.1 se come las
   comillas dobles al pasar argumentos a un ejecutable nativo. Escribir un `.py`
   temporal con `WriteAllText` y ejecutar el archivo.
5. **El `python.exe` del PATH suele ser el alias del Microsoft Store**: un stub en
   `WindowsApps` que no es Python y escupe "no se encontro Python" por stderr (con
   `$ErrorActionPreference='Stop'` eso aborta el script). Filtrar por ruta y validar
   que la salida diga `Python 3`. Igual no es bloqueante: `uv` se baja su propio
   interprete con `uv python install 3.12`.
6. **`core.autocrlf` global en `true`** en esta maquina; el repo esta en LF, asi que
   necesita `core.autocrlf false` LOCAL en cada repo.
7. **Reconstruir un `.git` perdido sin mover nada**: NO clonar a `%TEMP%` y mover el
   `.git` (entre volumenes C: -> D: es copiar+borrar, y los objetos de git son de
   solo lectura => Access Denied). En su lugar, en la carpeta misma:
   `git init` -> `remote add origin` -> `fetch origin main` ->
   `reset --mixed origin/main` (no toca el working tree) -> `git branch -M main`
   (git init deja la rama en `master` y el `--set-upstream-to` falla en silencio).

PENDIENTE en finoli: copiar a la maquina las llaves .pem que referencia lugares.json;
traer los proyectos (`D:\Proyectos` solo tiene `Arduino`, `Videos` y `witral` — faltan
`guiones\`, `herramientas\` y el resto); verificar que `adb` este en el PATH.

### Ultima sesion (2026-08-05 pm, ronda 11: tool sonar_archivo)

1. **`sonar_archivo(ruta, proyecto, nuevos)`** — consulta SonarCloud por archivo (o resumen
   del proyecto sin ruta) en UNA llamada, salida compacta ya formateada. Logica en
   `red.py` (sonar_issues + _token_sonar), tool en `server.py`. Token desde el
   gradle.properties del usuario (nunca en el repo). Motivacion: ahorrarse el ciclo
   http_request -> a_archivo -> parseo por run (con confirmacion) cada vez que se quiere
   saber que tiene un archivo antes de tocarlo. Validado en vivo ejecutando red.sonar_issues
   con el python del venv (archivo real: 6 issues; proyecto: 615, 0 criticos).
   PENDIENTE reinicio de Claude Desktop + conversacion nueva para que la tool aparezca.
2. Contexto del dia: quedo `systemProp.sonar.token` en el
   gradle.properties del usuario, el permiso Execute Analysis otorgado en SonarCloud, y
   la rama de trabajo con 0 criticos/0 blockers (el detalle, en el canal del
   proyecto). Script gemelo para el usuario: `herramientas\sonar_archivo.ps1`.

### Sesion anterior (2026-08-05, ronda 10: feedback de la sesion Kotlin/merge)

A partir del feedback de una sesion de ~40 ediciones + 11 conflictos de merge.
Implementado y validado (verificar_sintaxis nativa OK en cada archivo + 21
tests de logica pura en sandbox: parser de conflictos con LF/CRLF/diff3/sin
cierre/marcadores anidados, ancla de bordes, roundtrip PowerShell). PENDIENTE
reinicio + conversacion nueva (hay tools NUEVAS). Cambios:

1. **`git_conflictos(repo, archivo?)`** — sin archivo lista los archivos en
   conflicto (diff-filter=U); con archivo muestra los hunks numerados con
   vista previa de ours/theirs (lados largos resumidos: primeras 4 + conteo +
   ultimas 2). Soporta diff3 (bloque base descartado).
2. **`git_resolver(repo, archivo, lado, hunk)`** — elige "ours"/"theirs"/
   "ambos" por hunk (o hunk=0: todos), con backup y EOL preservado. Cierra el
   pedido nº2 del feedback (los 11 conflictos a mano).
3. **Ancla de bordes en `editar_linea`**: una linea "..." en el ancla valida
   COMIENZO y FINAL del rango (ej. ancla="<<<<<<< HEAD\n...\n=======") — el
   pedido nº3 (borrar 178 lineas validando 2). HALLAZGO: el ancla PARCIAL de
   comienzo (menos lineas que el rango) YA EXISTIA pero no estaba documentado
   ni en la tool ni aca; ahora si.
4. **`verificar_sintaxis` honesto**: cuando no hay verificador nativo (.kt),
   el mensaje ahora enumera que NO detecta (referencias sin resolver, imports,
   tipos, campos borrados, suspend) y recuerda la mitigacion buscar_contenido.
   Era el punto de "confianza falsa" del feedback.
5. **`run`/`run_async` con `shell="powershell"`** (solo Windows): el comando
   viaja en base64 UTF-16LE via -EncodedCommand — cero peleas de escapado con
   cmd (findstr sin alternacion, %%, comillas, head/tr). Se escribe PowerShell
   normal y llega intacto.
6. **Verbo `humano <mensaje>` en `adb_guion`**: pausa el guion y pide ese paso
   al humano (tarjeta real, PIN fisico); se retoma con desde=siguiente. Era
   "idea casi gratis" de la ronda 8; el feedback lo daba por existente.
7. **Verbo `pin` + variables `$nombre`** (pedido del usuario): hay PIN sin
   valor de seguridad (menu/config del POS) que la maquina SI puede tipear,
   con una confirmacion explicita. `pin $clave` en el guion + `adb_guion(..., confirmado=True,
   valores="clave=1234")`: un confirmado habilita los pin de la corrida; sin
   el, el guion PAUSA en ese paso (reintentar con confirmado, o tipear a mano
   y desde=N+1). El valor vive SOLO en la llamada de la conversacion — ni en
   el .txt, ni en disco, ni en el repo — y se enmascara (····) en traza y
   fallos. Las variables tambien sirven para parametrizar guiones (`escribir
   $monto+Continuar`): si falta una, no se ejecuta nada y el error dice cual.
   Validado con 9 tests de logica pura (expansion, regex con $ intacta,
   deteccion de faltantes, enmascaramiento). El PIN de TARJETA en teclado
   seguro sigue siendo `humano`, siempre.
8. **Aleatorios por corrida** (pedido del usuario, QA con variedad): en
   'valores', `monto=rnd(10000,30000,500)` resuelve UN valor por corrida que
   todos los `$monto` comparten (consistencia entre pasos); inline en el
   guion, `$rnd(min,max,paso)` y `$rnd_opcion(10%,20%,30%)` ruedan un valor
   por ocurrencia (comillas opcionales, acepta espacios). Validacion previa:
   una expresion mal formada aborta ANTES de tocar el device. Lo elegido
   queda registrado en la traza y en la linea final del GUION OK
   ("Aleatorios: ..."); si una corrida con rnd se pausa, conviene reanudar
   fijando en 'valores' los ya resueltos. 18 tests de logica pura (rango,
   alineacion al paso, extremos alcanzables, invalidos, integracion con
   cadenas `+` y con `pin`).

RESUELTO (pedido nº1, compilar) — verificacion en vivo post-reinicio:
- git_conflictos/git_resolver probados contra un archivo real de 2 hunks (uno
  de 12 lineas resumido en la vista): listar, resolver hunk 2 theirs, resto
  "ambos", contenido final correcto, backups hechos.
- pin: sin confirmado PAUSA (valor ya enmascarado ····); con confirmado tipeo
  $1.500 en el teclado del POS, lo verifico en pantalla y lo borro — 4/4, el
  valor jamas aparecio en ninguna salida.
- rnd: montos y propinas aleatorios tipeados correctamente en ventas reales
  (las ventas no cerraron por WiFi caida del POS — "Network is not Available"
  en Nebula/MQTT —, no por Witral; la deteccion de variable faltante y el
  registro de aleatorios funcionaron).
- COMPILAR: el bloqueo historico de Gradle era el socket AF_UNIX de los pipes
  NIO de Java (JDK 16+) en el TMP (EINVAL bajo el sandbox; TCP y AF_UNIX en
  Proyectos funcionan — diagnostico con T.java minimo). Fix verificado:
  `-Djdk.net.unixdomain.tmpdir` via JAVA_TOOL_OPTIONS => `gradlew help`
  BUILD SUCCESSFUL dentro del sandbox, y despues el APK COMPLETO:
  assembleDevDebug de un proyecto multi-modulo en 5m (1258 tareas). Obstaculo 2: el
  proyecto fija kotlin in-process (OOM de metaspace con 512m); fix:
  `-Pkotlin.compiler.execution.strategy=daemon` (TCP loopback, funciona).
  `gradle_build` local Windows quedo cableado como job asincrono con ambos
  fixes (carga con el proximo reinicio).

### Ultima sesion (2026-08-04, ronda 9: tiempos de los guiones)

Revision de donde se va el tiempo en los guiones del POS. Implementado y
validado con verificar_sintaxis (nativa OK); PENDIENTE reinicio para cargar
(los .txt de guiones NO necesitan reinicio, se leen del disco en cada corrida):

1. **`esperar_log` bloqueante** (la mejora grande): primero un barrido inmediato
   del buffer (no pierde eventos ya logueados) y despues `logcat -e <regex> -m 1`
   BLOQUEANTE del lado del device — devuelve la linea en cuanto aparece
   (latencia de deteccion ~0, un round-trip), en vez del poll de 0.6s volcando
   2000 lineas por vuelta. La linea candidata se re-verifica con la regex de
   Python; fallback al poll clasico si el logcat no soporta -e/-m.
2. **Cadenas `+` en UN round-trip adb**: todos los segmentos del plan (taps y
   tecleos) encadenados en un solo shell del device, con `sleep 0.2` entre
   segmentos. Antes: un viaje adb por segmento.
3. **Polls de UI mas frecuentes**: sleep entre volcados 0.4s -> 0.2s en
   tap/cadena/esperar (el volcado de uiautomator ~1s sigue dominando).
4. **`inicio` sin doble espera**: sleep post-relanzar 1.5s -> 0.5s (el `esperar`
   del guion ya pollea la carga).
5. **Guiones**: `venta_dividir` colapsa esperar+escribir+tap en
   `escribir 4730+Dividir Cuentas` (la cadena exige todos los tokens en un
   volcado: es gate y accion a la vez, ~2 pasos menos); `venta_calculadora`
   suma `Pagar` a la cadena de la calculadora (un volcado menos).

Estimado por guion: 2-5s menos (lo irreducible sigue siendo el host bancario
~5-8s y el volcado de uiautomator ~1s). Nota: el fix atomico de
`_ejecutar_cadena` que la ronda 8 daba como "NO commiteado" ya estaba
commiteado y en main.

HALLAZGO EN VIVO (primer reinicio, commit `3e1f16f`): el esperar_log
bloqueante daba FALSO POSITIVO — adbd LOGUEA la linea de comando de cada
`adb shell` (tag ADB_SERVICES/adbd), asi que el `logcat -e <patron>` se
matcheaba A SI MISMO al instante (el guion dio por APROBADA una venta que
seguia en el PIN; los guiones igual pasaban porque el tap final tiene su
propia espera). Fix: el patron viaja en base64 y se decodifica en el shell
del device (`logcat -e \"$(echo B64 | base64 -d)\" -m 1`), y toda linea de
adbd se descarta (`_es_eco_adb`) en TODOS los matcheos de Python (barrido,
bloqueante y fallback) — tambien blinda contra ecos viejos de greps
manuales. Verificado contra el POS real: base64/$()/-e/-m funcionan.
MORALEJA generalizable: cualquier matcheo de logcat cuyo patron viaje en la
linea de comando de adb shell se auto-matchea via el eco de adbd.

VERIFICADO EN VIVO (segundo reinicio, los 4 guiones verdes): la captura
final de venta_dividir ahora muestra APROBADA (00) — el esperar_log espera
de verdad. Tiempos de pared (incluyen puente MCP; el host banco vario entre
5 y 25s entre corridas, asi que comparar con cuidado): venta_rapida 27s y
venta_calculadora 38s en UNA llamada; venta_dividir ~69s con una pausa
(host de la cuenta 1: 14s); venta_propina10 ~93s con dos pausas (cold start
~30s + host lento ~25s esa corrida). Sin pendientes de esta ronda.

### Ultima sesion (2026-08-04, ronda 8: guiones de venta en vivo + velocidad)

Se manejo un POS Android real de punta a punta. Guiones que
FUNCIONAN, guardados en `Proyectos\guiones\`:
- `venta_rapida.txt` — sin inicio, resultado por logcat. El mas rapido (5 pasos,
  una llamada). Para el dia a dia con la app abierta.
- `venta_propina10.txt` — con `inicio` (reset + resultado por logcat). Para
  despues de un build.
- `venta_calculadora.txt` — flujo desde la calculadora: computa el monto
  (`1500+Botón sumar+3230+Botón igual`), Pagar, propina, resultado.

Velocidad (todo implementado y en vivo): `adb_escribir`, cadenas `+`, UN volcado
por tap/esperar (antes doble), volcado de 1 round-trip adb, verbo `limpiar_log`,
`esperar_log` robusto (grep del buffer reciente), y sacar los `esperar`
redundantes. Lo unico irreducible es la latencia del host bancario (~5-8s).

PENDIENTE:
- ~~Bug `_ejecutar_cadena` (ejecucion parcial)~~ RESUELTO: el codigo en main ya
  valida que TODOS los tokens esten en el volcado antes de ejecutar nada (el
  "NO commiteado" de esta nota quedo viejo; verificado en ronda 9).
- **Guion de division de cuentas:** a medias. La calculadora tiene "Dividir
  Cuentas" (ademas de "Pagar"); falta explorar ese sub-flujo desde estado limpio.
- Ideas casi gratis: verbo `humano "<msg>"` (handoff de tarjeta+PIN en build
  real), guion de humo de los 5 menus (Menu principal: Operaciones/Comercio/
  Soporte/Integracion/Preferencias).

HALLAZGOS DE LA APP BAJO PRUEBA (no de Witral): la corrida dejo dos defectos de
la app cliente — un boton que queda inerte tras cierto camino de navegacion, y
crashes nativos al arrancar detectados por el monkey. El detalle va al dev por
el canal del proyecto, NO en este archivo: esto es un repo publico. Lo que
importa aca es la leccion de Witral: los guiones de UI sirven tambien como
deteccion de defectos de la app, no solo como regresion propia.

### Ultima sesion (2026-08-03, ronda 7: guiones de UI del POS)

Reorientacion del feedback: la variable a optimizar son TOKENS DE DECISION (lo
que cuesta mirar una pantalla para decidir el paso), no llamadas. La logica debe
correr del lado del dispositivo y devolver un veredicto. Tres tools + un modulo
nuevo (`guion.py`), validado con py_compile (el sandbox estaba caido para los
tests de logica pura; la logica replica patrones ya validados). PENDIENTE
reinicio y prueba en vivo. Cambios:

1. **`adb_tap_texto(serial, texto, ...)`** — tap por texto/desc en una llamada,
   con espera y lista negra del POS (confirmado=True para lo peligroso).
2. **`adb_esperar(serial, texto | patron_log, ...)`** — espera una condicion UI
   o una linea de logcat (regex, tags); mata el `sleep` adivinado.
3. **`adb_guion(serial, archivo, ...)`** — runner de guiones del lado del
   dispositivo; barato cuando pasa (una linea), captura+textos+logcat cuando
   falla. Verbos: inicio/tap/permitir/esperar/esperar_log/verificar/no_debe/
   atras/captura. Presupuesto por llamada con reanudacion (`desde=K`).
   Robustez incorporada: doble volcado (transiciones), match por texto/desc
   (IDs vacios en Compose), estado inicial forzado, logcat 16M/limpio en
   `inicio`, lista negra en los tap.

PENDIENTE / ideas del feedback aun no hechas: (a) snapshot del set de textos por
pantalla y diff entre corridas (barato, detecta rotulos que desaparecen; NO
cachea lo visual como el dibujo de la tarjeta); (b) verbo `captura` ya existe
como check visual opt-in. Tarjeta y PIN: siempre humano. El usuario ofrece
escribir el primer guion de humo (recorrer los cinco menus) cuando esto cargue.

### Ultima sesion (2026-08-03, ronda 6: automatizacion de UI del POS)

Dos tools nuevas pedidas para cerrar el loop de QA en el POS sin tapear por pixel.
Implementado y validado (py_compile + parseo de un dump uiautomator de ejemplo;
firma de `Image` confirmada contra el venv). PENDIENTE reinicio para cargar.

1. **`adb_captura(serial, donde)`** — screenshot directo como IMAGEN (PNG) en una
   llamada (exec-out screencap -p; local a memoria, remoto por temporal + SFTP).
2. **`adb_ui(serial, solo_clickeables, donde)`** — `uiautomator dump` parseado a
   texto/desc/clickable + CENTRO (x,y) para tapear por texto; luego
   `adb_shell "input tap x y"`.

### Ultima sesion (2026-07-30, ronda 5: fricciones de la sesion Kotlin/POS)

Feedback de una sesion de varias decenas de llamadas. Implementado y validado
(py_compile de cada archivo + tests de logica pura: glob/regex, tope de
resultados, allowlist read-only, pista de escape unicode, alias `linea`, espejo
de rutas de backup). PENDIENTE reinicio para cargar. Cambios:

1. **`buscar_contenido`**: `max_resultados` (tope 200 por defecto) con corte y
   aviso — se acabo el muro de matches.
2. **`buscar_nombre`**: si el patron no compila como regex y parece glob
   (`*.apk`), se interpreta como glob (antes: "nothing to repeat").
3. **`editar_linea`**: parametro `linea=N` (alias de desde=hasta=N) — no mas
   error de schema al llamar con `linea`.
4. **`run`**: allowlist de solo-lectura (git status/log/diff/show, ls, dir,
   findstr...) sin confirmacion, en lugares no sensibles, sin redirecciones/
   pipes/background.
5. **Backups espejan la ruta relativa** en `.witral/bak` (no mas colision por
   nombre entre modulos).
6. **`adb_install`** encabeza con modelo + serial del dispositivo.
7. **Pista de desescape `\uXXXX`**: las tools de edicion detectan cuando el
   ancla llega con el caracter y el archivo tiene el escape literal, y lo avisan.

NO implementado (con fundamento): verificacion real de Kotlin. Un `kotlinc` de
un solo archivo da falsos positivos sin el classpath del proyecto; el gradle
local Windows sigue bloqueado por el sandbox. Camino real: build en la terminal
del usuario o `gradle_build` remoto; mitigacion: `buscar_contenido` del simbolo
para enumerar usos antes/despues de un cambio transversal (ver seccion 4).

### Ultima sesion (2026-07-13, ronda 4: fricciones de la sesion de dos dias)

A partir del feedback de la sesion de dos dias (25 commits / ~40 migraciones,
sin perdida de datos). Implementado y validado (py_compile de cada archivo
tocado + tests de logica pura del splitter SQL, el parser `lugar:ruta`, el
armado de contexto de grep, la rotacion de backups y el lazo de `run_esperar`).
PENDIENTE reinicio para cargar y verificacion en vivo. Cambios:

1. **`run_esperar(id, hasta_segundos, lineas, donde)`** — bloqueo del lado
   servidor, adios al polling con `sleep 44`. Se topa en ~40s por llamada
   (limite del cliente) y pide re-llamar si sigue.
2. **`desplegar(origen, destino, servicio, prueba_url, espera, confirmado)`** —
   copiar -> restart -> esperar -> curl de humo en una pasada.
3. **`buscar_contenido`**: `antes`/`despues` (contexto -B/-A).
4. **`copiar`**: forma compacta `origen="local:ruta"`, `destino="wedwed:/ruta"`.
5. **`psql`**: bloque mixto en lugar no sensible corre lecturas y confirma solo
   escrituras; reintento de conexion solo para lecturas.
6. **Transporte remoto**: reintento ante conexion SSH cacheada muerta (WinError
   10054) SOLO si el comando no llego a correr (no duplica escrituras).
7. **`editar_linea`**: `hasta` opcional (una sola linea). **Rotacion de
   backups** en `.witral/bak` (12 por archivo / 30 dias).

PENDIENTE de la sesion (idea de futuro no implementada, esperar propuesta
concreta): "comandos guardados por proyecto" (`witral suite` que ya sepa cwd,
venv y timeout de un proyecto) — encaja con la seccion "Idea en carpeta".

### Ultima sesion (2026-07-09, ronda 3: buzon asincrono y puentes)

A partir del feedback de la sesion de las 873 requests. Implementado y probado en
contenedor (16/16 nuevas + 32/32 de regresion); PENDIENTE reinicio para cargar:

1. **Buzon asincrono** (`trabajos.py` nuevo): `run_async` -> id, `run_status(id)`,
   `run_matar(id)`. Estado en disco (`.witral/jobs/<id>/`), sobrevive reinicios. Era el
   freno nº1 (timeout del cliente ~60s con trabajos de 10 min).
2. **`subir_b64`**: puente sandbox->lugar para binarios/contenido grande, con
   `anexar_trozo` para subir por partes.
3. **`leer`**: `cola=N` y autodefensa con archivos grandes (freno nº4).
4. Nueva seccion 5 "RECETARIO" en este documento: que NO se puede y alternativas.

VERIFICACION EN VIVO (post-reinicio, Windows local): ciclo completo OK — lanzar,
CORRIENDO con pid, TERMINADO con codigo, salida UTF-8 capturada (echo/dir), matar con
arbol completo, y listado. HALLAZGO corregido en el acto: DETACHED_PROCESS dejaba mudas
a las console-apps (ping sin salida, powershell sin Write-Output); A/B confirmo que
solo CREATE_NO_WINDOW captura todo. El fix esta commiteado y carga en el PROXIMO
reinicio; hasta entonces, en jobs locales los comandos de cmd capturan bien pero
ping/powershell pueden salir vacios. Ademas: el remoto de witral paso a SSH con la
llave id_ed25519_rapiman (el HTTPS quedo sin token y el blindaje anti-prompt fallo
al instante con mensaje claro, como debia).

### Ultima sesion (julio 2026, ronda 2)

Gran ronda de fixes a partir de los dos feedbacks de uso intensivo. Implementado,
probado en contenedor (32/32 unit tests + prueba real con Postgres del incidente
libro/book) y PUBLICADO (commit `9f3c3f4`). Falta solo el reinicio completo de
Claude Desktop para que cargue, y la verificacion en vivo:

1. **psql por stdin**: multi-sentencia muestra TODOS los result sets (era la friccion
   nº1: la consulta doble oculto un SELECT y se duplicaron tablas). Nuevo parametro
   `base` en `psql` y `psql_aplicar`.
2. **psql_aplicar desacoplado**: nuevo parametro `origen` — Witral lee el .sql (de
   cualquier lugar) y lo manda por stdin al psql del lugar de la base. Sirve para el
   caso dev_porafuera (tunel sin filesystem) sin boilerplate psycopg.
3. **stdin remoto con EOF garantizado** (`shutdown_write` siempre): elimina los cuelgues
   de 4 minutos con comandos remotos que leen stdin. Timeout remoto ahora devuelve 124.
4. **Respuestas grandes**: `http_request` gano `a_archivo` (guarda el cuerpo en el lugar,
   devuelve status+tamano+ruta) y `max_salida`; `run` gano `max_salida`; truncado global
   en `_fmt` (40k) con aviso explicito.
5. **Mojibake resuelto**: salida de subprocesos locales decodificada UTF-8 primero (con
   fallback OEM); psql con `PGCLIENTENCODING=UTF8`. Adios "MigraciÃ³n".
6. **Blindaje git**: `GIT_TERMINAL_PROMPT=0` + `GCM_INTERACTIVE=never` — falla al
   instante en vez de colgarse esperando credenciales.
7. **git_publicar sin polizones**: lista los NUEVOS (untracked) en la confirmacion y en
   la salida; nuevo parametro `excluir` (pathspec `:(exclude)`).
8. **run con cwd fijo** en la raiz del lugar (rutas relativas predecibles).
9. **Host keys TOFU** en `~/.witral/known_hosts` (reemplaza AutoAddPolicy; cambio de
   clave => error con aviso de posible MITM). `look_for_keys` solo sin clave/password.
10. **Config fail-soft por lugar**: un lugar roto ya no borra a los demas.
11. **Guard Windows remoto**: falla con mensaje claro (shell POSIX asumido).

NOTA: durante esa sesion el cliente Desktop colgaba llamadas pesadas (run local con
python, Filesystem copy) 4 min sin devolver; las tools livianas de Witral respondian
bien. Por eso la verificacion se hizo en el contenedor de Claude, no con run local.

### Pendientes

1. **Menor**: `lugares.json` duplicado en `server/` y `server/witral/` (ambos
   gitignoreados; el de `server/` parece residuo — confirmar con el usuario y borrar
   uno para evitar divergencia).
2. **Verificado en vivo tras reinicio** (esta parte YA ESTA HECHA): psql multi-sentencia
   muestra todos los result sets contra wedwed y dev_porafuera; UTF-8 intacto en psql
   remoto ("Migración ñü") y en salida de git local (tildes del CHANGELOG bien); el SQL
   por stdin remoto no cuelga (EOF ok); TOFU activo (claves guardadas en la primera
   conexion post-reinicio); firmas nuevas (base/origen/excluir/a_archivo/max_salida)
   registradas. Falta probar en uso real: una migracion con
   `psql_aplicar(donde="dev_porafuera", origen="local")` y ver un commit con tildes
   en GitHub.
3. Cuelgues de 4 min del cliente con `run` local + python: CAUSA ENCONTRADA Y CORREGIDA
   (commit `9c12e1a`, carga en el PROXIMO reinicio). subprocess.run tras el timeout mataba
   solo al hijo directo (cmd.exe con shell=True); el nieto vivo sujetaba los pipes y el
   drenaje interno colgaba para siempre sin devolver ni el 124. Ahora Popen + matanza del
   arbol (taskkill /T /F en Windows, killpg en unix). Reproducido y verificado en
   contenedor: el escenario del nieto huerfano devuelve 124 en ~timeout. El mojibake del
   mensaje de commit quedo ademas verificado en vivo: git_publicar mostro "árbol" y
   "código" perfectos en la salida del commit `9c12e1a`.

### Idea en carpeta

- **Ejecucion asincrona ("buzon")**: comandos largos estilo lanzar/consultar/matar.
  El intento con `schtasks` se revirtio (el sandbox del cliente MCP bloquea loopback y
  no ejecuta tareas de forma fiable). Camino prometedor: proceso watcher que el usuario
  lanza desde SU terminal (fuera del sandbox) y que ejecuta comandos que Witral deja
  en un archivo. Retomar solo con propuesta concreta del usuario.

## Git local: autenticación GitHub (arreglado 2026-07-07)

El push local a otro repo propio murió con 401: el remoto HTTPS estaba anclado
a rapiman@github.com pero el credential manager de Windows solo tenía
tokens de otra cuenta, y la llave SSH histórica de la máquina
(~/.ssh/id_ed25519) está asociada a esa otra cuenta (GitHub responde
"Repository not found" al repo de rapiman con ella).

Arreglo definitivo (mismo esquema que wedwed):
- Llave dedicada ~/.ssh/id_ed25519_rapiman, registrada en la cuenta
  rapiman de GitHub (título "local").
- El repo afectado quedó: remoto git@github.com:rapiman/<repo>.git y
  core.sshCommand "ssh -i C:/Users/<usuario>/.ssh/id_ed25519_rapiman
  -o IdentitiesOnly=yes" (IdentitiesOnly evita que ofrezca primero la
  llave de la otra cuenta).
- La llave vieja id_ed25519 sigue intacta para la otra cuenta.
- Si se clona OTRO repo de la misma cuenta en local, repetir el core.sshCommand
  en ese repo (la config es por-repo, a propósito).

En la máquina finoli (2026-08-07) se repitió el esquema con llave PROPIA de
esa máquina, no copiando la privada:
- `~/.ssh/id_ed25519_rapiman` sin passphrase, generada ahí y registrada en la
  cuenta rapiman con título "finoli". Una llave por máquina: si se pierde el
  equipo se revoca esa sola.
- El repo witral quedó: remoto git@github.com:rapiman/Witral.git y
  core.sshCommand "C:/PROGRA~1/Git/usr/bin/ssh.exe
  -i C:/Users/insan/.ssh/id_ed25519_rapiman -o IdentitiesOnly=yes".
- ATENCION: ahí el binario NO es el ssh de Windows sino el que trae Git, porque el
  de System32 no funciona bajo el sandbox del cliente MCP (ver sección 4). La
  ruta corta 8.3 PROGRA~1 evita las comillas anidadas del espacio en
  "Program Files", que se pierden al pasar por cmd/PowerShell.

Diagnóstico útil si vuelve a fallar: `ssh -T git@github.com` dice con qué
cuenta autentica la llave por defecto; `cmdkey /list | findstr github`
muestra los tokens HTTPS. ATENCION Witral: ssh-keygen y otros comandos que
piden input interactivo NO funcionan vía run local (cmd sin TTY) — esos
se le piden al usuario en PowerShell.

## Verificación en vivo ronda 2 (2026-07-07)

Tras el reinicio de Claude Desktop quedaron VERIFICADOS: stdin remoto con
EOF (test: `timeout 3 cat` en wedwed vuelve al tiro con código 0 — antes
colgaba 4 min), psql multi-sentencia (3 SELECT -> 3 result sets; el fallo
visto en la madrugada del 07 fue ANTERIOR al reinicio), mojibake de
commits resuelto, psql pide confirmación en UPDATE/DDL, psql_aplicar con
origen='local' usado en las migraciones 028-036 sin boilerplate, y
git_publicar lista los untracked NUEVOS. Sin probar aún: max_salida y
a_archivo de http_request. Sigue abierto: el misterio de cuelgues de 4 min
del run LOCAL con redirecciones/pipes complejos (ssh-keygen interactivo,
captura de stderr de ssh) — regla práctica: lo interactivo se pide al
usuario en PowerShell; capturas complejas, mejor a archivo y leer.
