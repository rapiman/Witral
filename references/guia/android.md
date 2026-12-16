# Guia de Witral — Android: ADB, DataStore, build y descompilar

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

### Android / ADB
- `adb_devices(donde)` — lista dispositivos.
- `adb_shell(serial, comando, donde)` — comando en el dispositivo. Si falla SIN NINGUNA salida
  (ronda 21), agrega un AVISO con las causas probables: `run-as` sobre una app no debuggable o
  una carpeta que no existe, o comillas anidadas de `sh -c '...'` que se pierden entre cmd, adb
  y el sh del equipo. Regla: una accion por llamada, o un script subido con `adb_push`.
- `adb_install(apk, serial, donde, permitir_downgrade)` — instala un APK (acepta ruta relativa
  o absoluta). Encabeza la respuesta con `Dispositivo: <modelo> (serial <serial>)` — util cuando
  el POS cambia de serial entre pruebas y eso explica params/estado inesperados.
  `permitir_downgrade=True` (ronda 15) agrega `-d` para instalar sobre una build con
  versionCode MAYOR sin desinstalar ni perder datos. Los fallos vuelven TRADUCIDOS:
  `INSTALL_FAILED_VERSION_DOWNGRADE` explica que la comparacion es por versionCode y no por
  versionName, `UPDATE_INCOMPATIBLE` que la firma es otra, mas falta de espacio y equipo sin
  autorizar. El mensaje crudo de adb no dice ninguna de esas causas.
- `adb_estado_app(serial, paquete, donde)` (ronda 15) — que build esta instalada: versionName,
  versionCode, minSdk/targetSdk, firstInstallTime, lastUpdateTime, instalador, ruta del APK y
  si es debuggable. Es la pregunta natural DESPUES de cada install; a mano son varios
  `dumpsys package | grep` seguidos.
- `adb_pull(serial, remoto, destino, paquete, donde)` · `adb_push(serial, origen, remoto, donde)`
  (ronda 15) — traer y llevar archivos. Con `paquete`, el pull usa `run-as` para alcanzar el
  sandbox privado de una app DEBUGGABLE (donde `adb pull` directo no llega) y los bytes viajan
  CRUDOS por `exec-out`: un `.db` llega intacto en vez de destrozado por la decodificacion de
  texto. Despues se mira con `sqlite`.
- `adb_forcestop(serial, paquete, donde)` · `adb_relanzar(serial, paquete, donde)`.
- `adb_logcat(serial, tags, nivel, lineas, limpiar_antes, donde)` — captura logcat en modo dump
  (vuelca y sale, no streaming). `tags` filtra por tag separado por comas (ej.
  `NavMenuOperacion,Anulacion`); `nivel` minimo V/D/I/W/E; `lineas` para tail. `limpiar_antes`
  limpia el buffer para capturar solo lo nuevo (flujo: limpiar -> reproducir en el POS -> capturar).
  **`filtro`** (ronda 21): consulta con la sintaxis del Logcat de Android Studio, ej.
  `package:com.ejemplo.app -tag:chatty level:W message:venta`. Claves `package` (por PID,
  resuelto con `pidof` al momento: un proceso reiniciado cambia de PID), `pid`, `tag`,
  `message`, `level`; `~` tras la clave = regex (`tag~:^Red`); `-` adelante = excluir;
  palabra suelta = `message`. Misma clave = O, claves distintas = Y. Comillas dobles para
  espacios (`message:"no se pudo"`). Se combina con `tags`/`nivel`.
- `adb_captura(serial, donde)` — captura la pantalla y devuelve la IMAGEN (PNG) directamente,
  en UNA llamada (sin screencap -> pull -> stage). Usa `exec-out screencap -p`.
- `adb_ui(serial, solo_clickeables, donde)` — `uiautomator dump` PARSEADO: por cada elemento
  con texto/content-desc/clickable, da el CENTRO (x,y) para tapear POR TEXTO en vez de por
  pixel, si es clickeable, su clase y resource-id. Si un boton se mueve, no te equivocas de
  coordenada. `solo_clickeables=True` filtra a los tapeables. Despues del centro, tapear con
  `adb_shell "input tap x y"`. (Para tapear en una sola llamada, ver `adb_tap_texto`.)
- `adb_tap_texto(serial, texto, timeout, parcial, confirmado, donde)` — busca el texto/desc,
  saca el centro y TAPEA, en UNA llamada (reemplaza volcado -> leer -> elegir -> tapear).
  ESPERA a que aparezca (no tapea al vacío) y sobrevive a que muevan el botón. Los textos de
  la LISTA NEGRA del POS (cierre de turno, anulación, borrar llaves, reversa, devolución) se
   niegan salvo `confirmado=True`. Acepta cadenas `+` (ver `adb_escribir`).
- `adb_escribir(serial, texto, donde)` — teclea una cifra en el teclado en pantalla con UN
  volcado (mucho más rápido que un tap por dígito). Tanto `adb_escribir` como `adb_tap_texto`
  aceptan SECUENCIAS con `+` sobre la MISMA pantalla: `escribir 4730+Continuar` (teclea y
  continúa), `tap 10%+Continuar` (dos taps). Cada segmento se teclea si es dígitos, o se tapea
  si es texto — un solo volcado para toda la cadena.
- `adb_esperar(serial, texto | patron_log, timeout, tags, donde)` — espera una CONDICIÓN en
  vez de un `sleep` adivinado. `texto`: hasta que aparezca en la UI. `patron_log` (regex):
  hasta que una línea de logcat matchee — determinista y barato para aserciones de tags
  estables (ej. `Scan C2C: code=00`). Tope 40s por llamada.
- `adb_guion(serial, archivo, paquete, desde, origen, donde)` — corre un GUIÓN de UI del lado
  del dispositivo y devuelve UNA línea si pasó; ante el primer fallo junta captura + textos de
  pantalla + logcat (barato cuando pasa, caro solo cuando falla). Verbos: `inicio` (estado
   conocido: logcat 16M/limpio + force-stop + relanzar), `limpiar_log` (igual pero SIN
   force-stop, rápido), `tap`, `escribir`, `permitir`, `esperar`,
  `esperar_log`, `verificar`, `no_debe`, `atras`, `captura`, `humano <mensaje>` (pausa y
  pide ese paso al usuario: tarjeta real, PIN fisico) y `pin` (teclea un PIN SIN valor de
  seguridad — clave de menu/config — SOLO con confirmado=True en la llamada). Guiones
  largos se pausan y devuelven `seguir con desde=K` (el cliente MCP corta las llamadas
  largas). VARIABLES `$nombre` resueltas con `valores="nombre=valor;..."`: el valor vive
  solo en la llamada (nunca en el .txt; en los `pin` se enmascara ···· en toda salida) y
  parametriza guiones (`escribir $monto+Continuar`). ALEATORIOS por corrida:
  `monto=rnd(10000,30000,500)` en valores (un valor compartido) o `$rnd(min,max,paso)` /
  `$rnd_opcion(10%,20%,30%)` inline (uno por ocurrencia); lo elegido queda en la traza y
  en la linea final. Ejemplo real: `guiones/menu_integraciones.txt` (menu -> Integraciones
  -> `pin $clave+Continuar`). Robustez: doble volcado contra pantallas en transición,
  match por texto/desc (los IDs en Compose vienen vacíos), y lista negra activa en los `tap`.

### DataStore (Jetpack Preferences de una app del dispositivo)
Las prefs de una app viven en `files/datastore/<nombre>.preferences_pb` (formato protobuf).
Estas tools lo decodifican/recodifican respetando los length prefixes. Vía `run-as`: requieren
app **debuggable** (en release no hay acceso).
- `datastore_get(serial, paquete, archivo, donde)` — lista las claves con su tipo y valor.
  Solo lectura. `archivo` con o sin `.preferences_pb` (ej. `indicators_data`). Util para
  inspeccionar parametros del POS.
- `datastore_set(serial, paquete, archivo, clave, valor, tipo, donde, confirmado)` — cambia UNA
  clave dejando el resto intacto. `tipo="auto"` detecta y respeta el tipo actual de la clave
  (string/int/long/bool/float/double); para crear una clave nueva hay que indicar tipo explicito.
  Pensado para alternar parametros en QA sin UI (ej. `operativa` REST/RETAIL). Hace backup en
  `/sdcard` y `force-stop` antes de escribir (DataStore cachea en memoria); requiere
  `confirmado=True` y **relanzar la app** (`adb_relanzar`) despues para que cargue el cambio.
- `datastore_poblar(serial, paquete, archivo, claves, modo, donde, confirmado)` (ronda 16) —
  MUCHAS claves en UNA pasada: un solo force-stop, un solo backup, un solo archivo escrito.
  Es `datastore_set` en bloque. Poblar un datastore entero con `datastore_set` son N llamadas
  con N force-stops; con esto es una. Si el archivo (o `files/datastore/`) no existe, lo crea:
  sirve para datastores que la app todavia no escribio.
  `claves` es JSON `{clave: valor}`. Con un escalar, el tipo se resuelve asi: si la clave YA
  existe se respeta su tipo actual, si no se infiere del tipo JSON (entero -> `int` o `long`
  segun quepa en int32). Con `{"tipo": "long", "valor": 0}` se fuerza — **hacerlo siempre que
  la app use `longPreferencesKey`**: en Kotlin `intPreferencesKey("x")` y
  `longPreferencesKey("x")` son claves DISTINTAS, asi que el tipo equivocado deja la pref
  invisible para la app y el sintoma es un valor por defecto sin explicacion, no un error.
  `null` como valor BORRA la clave.
  `modo="fusionar"` (por defecto) conserva lo que no se menciona — **obligatorio cuando el
  propio equipo ya escribio ahi** (un TID de registro, contadores de operacion);
  `modo="reemplazar"` deja el archivo con exactamente las claves entregadas. Verifica
  releyendo y avisa si alguna no quedo escrita.
  Caso que lo origino (2026-08-20): dejar un POS operativo sin descargar parametros desde el
  TMS. La app convierte los `.json` de parametros en cinco DataStore (~60 claves) dentro de su
  flujo de carga; ese flujo no corre en el arranque, asi que copiar los `.json` al equipo no
  alcanza — hay que escribir los DataStore.

### Build
- `gradle_build(proyecto, tarea, donde)` — compila con el `gradlew` del proyecto. En unix/remoto
  compila sincrono y devuelve la salida. **En local Windows compila como TRABAJO asincrono**:
  devuelve el id de inmediato; por mientras se puede seguir con otras tareas y mirar con
  `run_status(id)`, o `run_esperar(id)` si no hay nada mas; codigo 0 = BUILD SUCCESSFUL.
  (El fix del sandbox de la JVM ya NO vive aca sino en el transporte — ronda 15 — asi que
  `run` y `run_async` lo tienen igual: ver seccion 4.)
- `gradle_errores(job_id, donde, maximo)` (ronda 15) — los errores de compilacion del build en
  UNA llamada: las lineas `e:` de los logs del job, deduplicadas y en orden. Mira err.log Y
  out.log, porque **Gradle emite los errores de Kotlin por stderr**: estan en `err.log`, no en
  `out.log` (el mensaje anterior mandaba al log equivocado). Si no hay lineas `e:`, cae al
  bloque `FAILURE:` / "What went wrong" de Gradle, que es lo que explica los fallos que no son
  de compilacion.

### Descompilar (ronda 21)
- `descompilar(archivo, destino, recursos, rehacer, donde)` — jadx sobre un APK / JAR / AAR /
  DEX; el codigo Java queda en `<destino>/sources` (por defecto `_qa_out/<nombre>-src`). Corre
  como TRABAJO: devuelve el id y se sigue con `run_esperar(id)` (~1-2 min por APK de 10 MB).
  Despues: `buscar_contenido(objetivo="<destino>\sources", incluir="*.java")` y `leer`.
- Para cuando no hay documentacion: firmas, endpoints, topicos, formatos de mensaje de una app
  o SDK de terceros con el que hay que interoperar.
- **jadx termina con codigo 1** si alguna clase no se pudo reconstruir (`finished with errors,
  count: N` al final del log): es normal, el resto queda bien. Va con `--show-bad-code`.
- Si el destino ya tiene contenido NO se repite (salvo `rehacer=True`). `recursos=True`
  decodifica tambien los recursos (mas lento). Solo lugar local.
- jadx vive fuera del repo: `<raiz>/.witral/herramientas/jadx` (o la variable `WITRAL_JADX`).
  Si falta, el error trae el comando para instalarlo. Requiere Java en el PATH.
