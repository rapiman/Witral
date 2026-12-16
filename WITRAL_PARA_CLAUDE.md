# WITRAL PARA CLAUDE

Documento unico de referencia para trabajar con **Witral**, el servidor MCP propio que
opera sobre la raiz de proyectos del lugar `local` (ver `lugares.json`) y sobre los
servidores remotos configurados.

> ESTE ARCHIVO VIVE EN UN REPO PUBLICO. No poner aca credenciales, IPs internas,
> hostnames privados ni detalles de defectos de apps de clientes. Lo especifico de
> una maquina o de un cliente va en `lugares.json` (gitignoreado) o en el canal del
> proyecto que corresponda.

Witral reemplaza al viejo puente `ejecutar.ps1`: ya no hace falta escribir `orden.json` ni
pedirle al usuario que corra un script. Claude llama las tools de Witral directamente.

> NOTA DE VIGENCIA: si en algun momento Witral deja de estar disponible o el entorno cambia,
> Claude debe AVISAR al usuario antes de asumir que estas tools existen. Mientras Witral
> responda, este archivo se considera vigente.

---

## 1. LA IDEA CENTRAL: lugares x acciones

Witral se organiza en **lugares** y **acciones**. Un *lugar* es una maquina con su propio
acceso, sus rutas y (opcional) su base de datos. Una *accion* se aplica a cualquier lugar
pasando el parametro `donde`.

- `donde="local"` -> la maquina del usuario (Windows). Es el valor por defecto.
- `donde="wedwed"` (u otro nombre configurado) -> un servidor remoto, vía SSH.

La gracia: la misma accion funciona igual en local y en remoto. `leer(archivo, donde="local")`
y `leer(archivo, donde="wedwed")` hacen lo mismo en distinta maquina. SSH es solo el transporte;
no hay que pensar en el. Para ver los lugares configurados, usar `lugares`.

**Rutas:** relativas se resuelven contra la raiz del lugar (en local, `Proyectos\`); absolutas
se aceptan si caen dentro de la raiz. Esto aplica de forma consistente a las tools de archivo,
a `adb_install` y a `psql_aplicar`.

**El SO del lugar** (`windows`/`unix`) decide la sintaxis de las tools de sistema, no si es
local o remoto. Un Windows remoto por SSH usaria `taskkill`; un Linux local usaria `pkill`.

---

## 2. CATALOGO DE TOOLS

### Archivos (eje `donde`)
- `leer(archivo, donde, desde, hasta, cola)` — sin parametros de rango: archivo completo
  (chicos; con AUTODEFENSA: si es grande devuelve el comienzo + totales + como seguir, no
  lo vuelca entero). Con `desde`/`hasta`: solo ese rango de lineas, numerado (forma
  correcta de mirar archivos grandes, y de ubicar numeros antes de editar por linea).
  Con `cola=N`: las ultimas N lineas (logs, resultados; en remoto usa tail).
  **Con `esquema=True` (ronda 17): el INDICE, no el contenido** — encabezados de un `.md`, o
  firmas (def/class/function/fun/interface/type) de un archivo de codigo, con su numero de
  linea. Frente a un archivo de miles de lineas lo primero que se quiere no es un rango sino
  el indice, y es el indice el que dice que rango pedir despues. Reemplaza el
  `grep -n '^#'` por `run`.
- `escribir(archivo, contenido, donde, eol)` — crea o SOBRESCRIBE el archivo entero. Para
  nuevos o chicos, SOLO TEXTO. Desde la ronda 16: **la carpeta destino se crea sola** en local
  Y en remoto (antes en remoto fallaba con `[Errno 2] No such file`, mensaje que ni siquiera
  decia que faltaba la CARPETA), y **conserva el fin de linea del archivo que sobrescribe**,
  asi un repo con archivos mezclados (uno CRLF, otro LF) no obliga a detectar y restaurar el
  EOL a mano en cada parche. Un archivo NUEVO se escribe tal cual; `eol="lf"`/`"crlf"` fuerza
  uno y `"tal_cual"` desactiva la normalizacion.
- `subir_b64(archivo, contenido_b64, donde, anexar_trozo)` — escribe BYTES decodificados
  de base64: el puente para traer binarios o contenido grande desde afuera (p. ej. el
  sandbox de analisis de Claude). Con `anexar_trozo=True` se sube por trozos.
  **ALCANCE REAL: cientos de KB.** Varios MB son decenas de llamadas y NO es el camino: ver
  "Mover un archivo entre el sandbox de Claude y un lugar" en la seccion 5.
- `anexar(archivo, contenido, donde)` — agrega texto al final sin reescribir todo.
- `convertir_eol(archivo, a, donde)` — convierte el fin de linea del archivo entero a `lf` o
  `crlf`. Para pasar archivos clonados en Windows (CRLF) a LF, o limpiar saltos mezclados.
  Reescribe todo el archivo (en git aparece como muchas lineas cambiadas). Para editar contenido
  NO se usa: las tools de edicion ya preservan el EOL.
- `listar(ruta, donde)` — contenido de un directorio. Acepta VARIAS rutas separadas por
  espacios o comas: en remoto se resuelven con UNA ida y vuelta (ronda 17).
- `leer_varios(archivos, donde, max_chars)` (ronda 17) — el contenido de VARIOS archivos en UNA
  llamada, cada uno con su delimitador `===== ruta =====`. Existe por un problema de
  INCENTIVOS: con archivos remotos cada ida y vuelta cuesta, y una tool que hace exactamente
  una cosa por llamada empuja a encadenar seis comandos con `&&` por `run` —la escotilla sin
  tipar, la que pide confirmacion— solo para ahorrar viajes. Lo barato terminaba siendo lo
  inseguro; con esto la opcion barata vuelve a ser la segura.
- `crear_carpeta(ruta, donde)`.
- `mover(origen, destino, donde)` — mover/renombrar DENTRO de un mismo lugar.
- `borrar(ruta, donde, confirmado)` — NO elimina: mueve a `.witral/papelera/` con timestamp
  (recuperable). Requiere `confirmado=True`.
- `vaciar_papelera(donde, confirmado)` — eliminacion DEFINITIVA de la papelera.

### Edicion: dos modos
- `editar_literal(archivo, viejo, nuevo, donde)` — reemplaza una ocurrencia EXACTA y unica.
  Falla si no aparece o aparece mas de una vez. Inmune a CRLF (normaliza antes de comparar) y
  PRESERVA el EOL del archivo. Para texto corto que Claude ya tiene a la vista. Ubica por
  CONTENIDO (que texto). Desde la ronda 16, cuando el literal es AMBIGUO el error dice cuantas
  veces aparece **y en que lineas esta cada una**, con la linea completa: alcanza para ampliar
  el contexto (o saltar a `editar_linea`) en un intento y no en tres a ciegas.
  ALIAS (ronda 17): `buscar`/`reemplazar` valen como sinonimos de `viejo`/`nuevo`. Son los
  nombres que uno prueba primero, y antes devolvian un volcado crudo de validacion en vez de
  una edicion — una llamada perdida por adivinar mal un nombre.
- `editar_linea(archivo, desde, hasta, nuevo, ancla, linea, donde)` — reemplaza ese rango de
  lineas. Inmune a CRLF/whitespace. Ubica por POSICION (que lineas). Para UNA sola linea:
  pasar `linea=N` (alias comodo de desde=hasta=N) u omitir `hasta`. El parametro `ancla` (muy
  recomendado) es la red de seguridad: si lo pasas con el contenido que ESPERAS en esas lineas,
  edita solo si coincide; si no, ABORTA sin tocar el archivo y muestra esperado vs encontrado.
  Sin `ancla`, edita directo confiando en los numeros. **Pasa `ancla` siempre que puedas** —
  evita editar el lugar equivocado si se perdio la cuenta de lineas. El parametro `verificar=True`
  corre verificar_sintaxis tras editar y agrega el resultado en la misma respuesta (util al editar
  codigo: ahorra una llamada aparte).

Elegir: texto corto y unico a la vista -> `editar_literal`. Bloque por rango -> `editar_linea`
con `ancla` (y `verificar=True` si es codigo).

Garantias de edicion: validacion en dos fases (si algo falla, no escribe nada), **backup
automatico** con timestamp antes de tocar cada archivo — en local a `<raiz>/.witral/bak/`,
en remoto a `~/.witral/bak/` del lugar (nunca al lado del archivo: no ensucia repos), preserva el fin de
linea original (CRLF se mantiene). `editar_linea` devuelve el fragmento resultante (lineas
editadas +-2) para verificar en el acto sin un `leer` con rango aparte.

### Verificar sintaxis
- `verificar_sintaxis(archivo, donde)` — red rapida antes de mover o compilar. Dos capas:
  - **Universal** (siempre, todos los lenguajes): balance de `()[]{}`, comillas y comentarios
    sin cerrar, ignorando strings y comentarios. Atrapa el error de edicion mas comun. Local y remoto.
  - **Nativa**: para JSON/YAML/TOML valida con la libreria de Python (json, pyyaml, tomllib) y
    da linea/col del error. Para los demas lenguajes, chequeo real con el binario
    (`node --check`, `py_compile`, `php -l`, `gcc -fsyntax-only`, `perl -c`, `ruby -c`) —
    **desde la ronda 17 tambien EN LUGARES REMOTOS**, corriendo el verificador por SSH sobre el
    archivo que ya vive alla. Antes en remoto quedaba solo la capa universal, que es la menos
    util de las dos, y justamente el servidor es donde suelen estar instalados php, node y tsc.
    En unix se prueba `python3` antes que `python` y `nodejs` como alternativa de `node`.
- `verificar_tipos(proyecto, donde)` (ronda 17) — `tsc --noEmit` sobre la carpeta con el
  tsconfig.json. Tapa un agujero concreto: **un `npm run build` puede devolver 0 con errores de
  TypeScript adentro** (segun el bundler, los tipos ni se miran), asi que "el build paso" no
  significa "compila". `tsc --noEmit` si falla, y como corre con el tsconfig del proyecto no
  tiene los falsos positivos de verificar un `.ts` suelto (donde cada import propio sale como
  modulo no encontrado). Puede tardar: si el proyecto es grande, lanzarlo con `run_async`.
  - Reconoce: kt, kts, java, c, h, cpp, js, jsx, ts, php, py, sql, html, xml, css, sh, rb, pl,
    json, yaml, yml, toml.
  - No reemplaza al compilador. Para Kotlin (sin verificador nativo posible) da solo la universal,
    que igual detecta el error de balance tipico.

### Busqueda
- `buscar_nombre(objetivo, patron, donde)` — busca por NOMBRE de archivo bajo `objetivo`: un
  proyecto o cualquier carpeta del lugar. Es REGEX (ej. `\.apk$`), pero si el patron no compila
  como regex y parece un glob (ej. `*.apk`) se interpreta como glob automaticamente, sin dar
  error. **El parametro se llama `objetivo`, igual que en `buscar_contenido`** (ronda 15): antes
  esta tool lo llamaba `proyecto` y la de al lado `objetivo`, dos nombres para el mismo
  concepto. `proyecto` se sigue aceptando como alias.
- `buscar_contenido(objetivo, patron, incluir, antes, despues, max_resultados, donde)` — grep
  de contenido (regex) en un ARCHIVO o una CARPETA/proyecto. Si `objetivo` es archivo, busca
  solo ahi (reemplaza al viejo `buscar_en_archivo`); si es carpeta, recorre recursivo con
  `incluir` (globs, ej. `*.kt`, excluye `build`/`.gradle`/`.git`/entornos). `antes`/`despues`:
  lineas de CONTEXTO antes/despues de cada match (como -B/-A de grep) — el match llega con su
  entorno sin un `leer` posterior; grupos separados con `--`, contexto con `-`. `max_resultados`
  (por defecto 200): tope de coincidencias; al alcanzarlo corta y avisa, para no devolver un
  muro (0 = sin tope). Salida sin contexto: `ruta:linea: texto`.
- **`excluir`** (ronda 21, en `buscar_contenido` y `buscar_nombre`): globs separados por espacio
  de carpetas o archivos que NO se recorren, ademas de los de siempre (`build`, `.git`, `.gradle`,
  `node_modules`, `.next`, `.venv`, `dist`, `*.min.js`, `*.map`, `*.lock`...). **`.*` descarta
  todo lo oculto.** Ej.: `excluir=".* _qa_out *_bak"`.
- Cada linea encontrada se recorta a 300 chars (el JS minificado llenaba la respuesta) y en
  local el recorrido se corta a los 40 s devolviendo lo hallado, con aviso.

### Git (sobre repos dentro de un lugar; soporta `donde`)
Lectura: `git_status` (estado actual — primer paso antes de commitear, no inferir desde log),
`git_log`, `git_diff` (que cambio, la verificacion antes de sellar), `git_branch`, `git_show`.
Transporte: `git_pull` (traer), `git_add` -> `git_commit` -> `git_push` (publicar). `push` hace
`--set-upstream` solo si falta y acepta `forzar` (`--force-with-lease`).
**Atajo (recomendado):** `git_publicar(repo, mensaje, donde, ...)` hace status -> add -> diff
-> commit -> push EN UNA PASADA, mostrando el diff antes del commit. Reemplaza encadenar las
cinco a mano (ahorra llamadas). `empujar=False` para commit solo local; requiere `confirmado=True`
al empujar. Al agregar todo, los NUEVOS (untracked) se listan en la confirmacion y en la
salida; `excluir` (pathspec `:(exclude)`, separado por espacios) deja archivos sueltos
fuera del add — evita polizones del working tree.
Setup/identidad: `git_clone(url, destino, rama, donde)` (clona un repo; 'destino' no debe existir
aun y en local se acota a la raiz; 'rama' opcional con --branch; no pide confirmacion, es solo
descarga), `git_init`, `git_remote(repo, nombre, url)` (sin nombre/url lista los remotos;
con ellos agrega uno), `git_identidad(repo, identidad)` (fija el autor de los commits segun la
identidad nombrada en config; no toca remoto ni credenciales).
Destructivo: `git_reset_hard` (confirmacion reforzada).

**Reglas que impone la tool (ronda 22), no la memoria del modelo:**
- IDENTIDAD: `git_commit` y `git_publicar` exigen identidad LOCAL en el repo (`user.name` y
  `user.email` en su `.git/config`). Si falta, NO commitean (publicar corta antes del add)
  y piden `git_identidad`: asi nunca se firma con la identidad global de la maquina sin
  darse cuenta. La salida del commit dice `Firma: Nombre <email>`.
- ATRIBUCION: las dos quitan del mensaje las lineas de atribucion a Claude y avisan cuales.
  Un `git commit` lanzado por `run` NO pasa por ahi: eso solo lo cubre el hook
  `hooks/commit-msg` del repo, si esta instalado en la maquina (INSTALL.md, seccion 10).
  Preferir siempre `git_commit`/`git_publicar` a `git commit` por `run`.

**Flujo de commit:** lo normal es `git_publicar(repo, mensaje, confirmado=True)` en una sola
llamada. Si se quiere a mano: `git_status` -> `git_add` -> `git_diff` -> `git_commit` -> `git_push`.

### Ejecucion y sistema (segun el SO del lugar)
- `run(comando, donde, confirmado, max_salida, shell, segundos)` — comando arbitrario en un
  lugar. Escotilla general; pide `confirmado=True` SALVO que sea claramente de SOLO LECTURA
  en un lugar no sensible (allowlist: `git status/log/diff/show`, `ls`, `dir`, `cat`,
  `findstr`, `grep`, `head`, `tail`, `wc`, `md5sum`, `sha256sum`, etc., encadenados con
  `&&`/`;` o en TUBERIA `|` si todos los tramos son de lectura; sin redirecciones, `$( )`
  ni background) — ahi corre sin confirmacion, asi que NO hay que pasar `confirmado=True`
  de entrada: se manda sin el, y si Witral lo pide es porque no pudo garantizar lectura.
  Ronda 22: `git branch` pasa solo en sus formas que listan (sin argumentos, `-a`, `-r`,
  `-v`, `-vv`, `--show-current`, `--list`); `env` solo sin argumentos; `git ... --output=`
  pide confirmacion (escribe un archivo). Un `|` o `>` entre comillas ya no descalifica
  (`grep 'a\|b'`); las comillas se leen como el shell del lugar (en cmd la simple NO
  agrupa). El cwd es la RAIZ del lugar (rutas
  relativas predecibles). `max_salida` trunca la salida con aviso. Preferir las tools
  tipadas cuando existan.
  **`segundos`** (por defecto y tope 45, ronda 14): TOPE PROPIO de Witral, puesto por debajo
  del corte del cliente MCP (~60s). Al pasarse devuelve codigo 124 con el aviso de saltar a
  `run_async`, en vez de que la llamada muera sin salida ni diagnostico. Para trabajos
  largos, `run_async` desde el principio.
  **`shell`** (ronda 14): ahora **`"auto"` por defecto** — corre en cmd salvo que detecte una
  construccion con la que cmd pelea (alternacion `\|` de findstr, `%%` de los for, comillas
  dobles anidadas o escapadas, comillas simples como agrupador), y ahi envuelve en PowerShell
  avisandolo en la salida. Ademas, si cmd falla por SU sintaxis o por comando no reconocido
  Y el comando es de solo lectura, reintenta solo en PowerShell (repetir una lectura es
  inocuo). Con `&&` o `||` NUNCA desvia: PowerShell 5.1 no los soporta. `"powershell"`
  fuerza, `"cmd"` desactiva el desvio. Ya no hace falta caer a mano al PowerShell.
  **`progreso`** (ronda 21, tambien en `run_async`): cuando el comando corre en PowerShell, las
  barras de progreso van SILENCIADAS por defecto (`$ProgressPreference='SilentlyContinue'`).
  Con la salida redirigida se vuelven registros CLIXML en stderr: un `Expand-Archive` dejo 4 MB
  de eso en `err.log`. `progreso=True` las deja. (Solo aplica a lo que Witral envuelve en
  PowerShell; un `powershell -Command ...` escrito a mano dentro de cmd no se toca.)
- `run_async(comando, donde, confirmado, shell, al_terminar, progreso)` — lanza un comando LARGO en segundo plano
  (detached) y devuelve un id al instante. `run_status(id, donde, lineas)` — estado +
  codigo + ultimas lineas de out/err (sin id: lista los trabajos del lugar; lectura
  libre). `run_matar(id, donde, confirmado)` — mata el arbol completo del trabajo.
  Estado en disco en `.witral/jobs/<id>/` del lugar; sobrevive a reinicios.
- **`id="ultimo"` (ronda 18)** en `run_status` y `run_esperar` (en esta ultima es el valor por
  defecto): resuelve al trabajo mas reciente del lugar —de `run_async` o de `gradle_build`,
  termino o no— y la respuesta dice a cual (`[id="ultimo" -> <jid>]`). El id deja de tener que
  acarrearse de memoria; un agente que no lo acarreo ya no lo inventa. Con dos trabajos en
  vuelo, "ultimo" es el ultimo LANZADO: ahi conviene el id concreto. Un id inexistente ahora
  responde con la lista de trabajos en la misma respuesta.
- **Delta de lineas (ronda 18)**: `run_status`/`run_esperar` aceptan `desde_out` y
  `desde_err` y entonces traen solo las lineas NUEVAS de cada log, no el mismo tail en cada
  vuelta. Toda respuesta termina con un pie `[delta: ... desde_out=N, desde_err=M]` con los
  valores para la proxima llamada. Una ultima linea a medio escribir se muestra pero no se
  cuenta, asi la proxima llamada la trae entera.
- **`run_async(..., al_terminar="<comando>")` (ronda 18)**: el aviso de fin que existe de
  verdad. Witral NO puede empujar nada al cliente MCP (el tope de ~45s por llamada es del
  cliente); lo que si se puede es que la MAQUINA que termino emita el aviso: escribir un
  centinela, pegarle a un webhook, mandar un mensaje. Corre despues de registrar el codigo,
  tambien si el trabajo fallo o lo mato `run_matar`; recibe `WITRAL_JOB` y `WITRAL_CODIGO`
  (numero o `matado`) en el entorno (`%WITRAL_CODIGO%` en cmd, `$WITRAL_CODIGO` en sh); su
  salida va a `al_terminar.log` del job, NO cambia el codigo del trabajo y tiene tope de 60s
  (un webhook colgado no deja el trabajo como "corriendo": el codigo ya esta escrito). Mismo
  cwd que el comando: la raiz del lugar.
- **`run_esperar(id, ..., hasta_patron)` (ronda 16): esperar la LINEA, no la muerte del
  proceso.** `hasta_patron` es una regex; la espera vuelve en cuanto una linea de out.log o
  err.log matchea, y devuelve esa linea. Es lo que convierte una bateria larga en dos llamadas
  en vez de diez: si ya se sabe que linea se espera, no hay razon para esperar a que el proceso
  muera. Si el trabajo TERMINA sin que el patron aparezca, vuelve igual y lo dice — no se queda
  esperando algo que ya no va a salir. Ejemplo:
  `run_esperar(id, hasta_patron="SONDA IDENTICA|SONDA DIFIERE")`.
- `run_esperar(id, hasta_segundos, lineas, donde)` — BLOQUEA del lado de Witral hasta que
  el trabajo termine y devuelve su estado final: reemplaza el polling manual con `sleep` +
  `run_status`. Vuelve al instante cuando el trabajo termina; como el cliente MCP corta las
  llamadas largas, cada llamada se topa en ~40s y, si sigue corriendo, pide volver a llamar
  `run_esperar(id)`. Lectura libre. **NO es el paso por defecto tras lanzar un trabajo**:
  lo natural es DEVOLVER EL CONTROL — seguir con otras tareas de la conversacion (editar,
  revisar, responder al usuario) y consultar despues con `run_status(id)`, que vuelve al
  instante sin bloquear. Encadenar `run_esperar` tras `run_esperar` solo cuando ya no queda
  nada util que hacer y solo falta el resultado.
- `procesos(donde, filtro)` — lista procesos (`tasklist`/`ps`). Solo lectura.
- `matar_proceso(patron, donde, confirmado)` — `taskkill`/`pkill`.
- `servicio(accion, nombre, donde, confirmado)` — status/start/stop/restart (`sc`/`systemctl`).
  `status` es lectura; el resto pide confirmacion.

### Sincronizar un ARBOL (ronda 17)
- `sincronizar(origen, destino, excluir, borrar, seco, confirmado)` — rsync -a entre dos rutas
  del MISMO lugar unix. `desplegar` cubre UN archivo; esto cubre el arbol, que es el patron
  real de un despliegue web (repo -> webroot con varios excludes) y venia escribiendose a mano
  por `run` en cada sesion.
- **El `--delete` NO corre a ciegas**: con `borrar=True` (por defecto) y sin `confirmado=True`
  se corre un ENSAYO y vuelve la lista EXACTA de lo que se borraria en el destino. La decision
  se toma mirando los archivos, no releyendo el comando — que es donde un exclude mal tipeado
  se lleva `images/uploads/` sin preguntar. `seco=True` fuerza el ensayo aunque haya
  confirmacion; `borrar=False` sincroniza sin borrar.
- Al origen se le FUERZA la barra final: siempre se sincroniza el CONTENIDO del directorio.
  La variante sin barra (que mete el directorio adentro del destino) casi nunca es la buscada.
- `excluir`: patrones separados por espacios. Entre lugares distintos no aplica (ahi va
  `copiar`, por SFTP); en Windows tampoco hay rsync y la respuesta lo dice.

### Copiar y desplegar entre lugares
- `copiar(origen, destino, ...)` — copia un archivo entre lugares (SFTP). Forma COMPACTA
  (recomendada): `origen="local:miapp/web/app.py"`, `destino="wedwed:/srv/app/app.py"` (el
  prefijo antes del `:` es el lugar, solo si es un lugar conocido; asi `C:\...` y `/srv/...`
  no se confunden). Tambien acepta la forma explicita (origen_ruta / origen_lugar /
  destino_lugar / destino_ruta). Hacia un lugar sensible pide `confirmado=True`.
- `desplegar(origen, destino, servicio, prueba_url, espera, confirmado)` — el patron mas
  repetido (copiar -> restart -> esperar -> curl de humo) en UNA llamada. origen/destino en
  forma compacta `lugar:ruta`; el servicio y la prueba de humo corren en el lugar de DESTINO.
  Requiere `confirmado=True` (escribe en server + reinicia servicio); corta y reporta si un
  paso falla.

### SQLite (un archivo, no un servidor)
- `sqlite(archivo, comando, donde, confirmado, maximo)` (ronda 15) — consulta un `.db`. Witral
  ya corre en Python, asi que usa el modulo `sqlite3` de la stdlib: no hace falta el cliente
  externo ni escribir `python -c "import sqlite3..."` a mano. Es el motor que aparece en el
  mundo Android: la base de una app, o un `.db` traido con `adb_pull(..., paquete=...)`.
  Sin `comando`, lista las tablas. Las LECTURAS abren el archivo en modo **solo-lectura**
  (URI `mode=ro`), asi una consulta no puede modificarlo ni por error; lo que escribe pide
  `confirmado=True`.

### Base de datos (cliente nativo del motor, en un lugar)
El MOTOR es un eje mas, igual que `donde`: sale de la config del lugar (`db.motor`) y
decide que cliente nativo se invoca. Soportados: **postgres** (`psql`) y **sqlserver**
(`sqlcmd`). `oracle` esta reservado (`sqlplus`) pero aun NO implementado: da error claro.
- `sql(donde, comando, base)` — consulta/sentencia sobre la base del lugar, con el
  cliente que corresponda al motor. Con varias sentencias en una llamada se muestran
  TODOS los result sets. `base` apunta a otra base del mismo lugar (override del -d).
  **Topes y veredicto (ronda 16)**: la sentencia se corta a los 40s del lado del SERVIDOR
  (`statement_timeout` en postgres, `-t` en sqlcmd) y la llamada a los 45s del lado de Witral,
  las dos por debajo del corte del cliente MCP. Que el que corte sea el servidor es lo que
  permite AFIRMAR que la sentencia se deshizo. Cuando algo falla, la respuesta agrega un
  VEREDICTO explicito: no se envio / se envio y el servidor la cancelo (deshecha) / se envio y
  el resultado es INDETERMINADO (verificar con un SELECT antes de reintentar). Antes, un
  "Device did not respond within 60s" dejaba sin saber si un UPDATE habia commiteado.
  En lugar NO sensible con bloque MIXTO (SELECT + UPDATE), sin `confirmado` corre las
  LECTURAS de inmediato y pide confirmacion solo por las ESCRITURAS (se acabo el doble viaje
  por un SELECT escondido). Ante caida de conexion (WinError 10054, communication link
  failure), reintenta una vez SOLO las lecturas.
- `psql(...)` — alias historico de `sql`, comportamiento identico. Para codigo nuevo,
  preferir `sql`.
- Destructivo = UPDATE/DELETE/DROP/TRUNCATE/ALTER/INSERT/CREATE/GRANT/REVOKE y, para
  T-SQL, tambien MERGE/EXEC/EXECUTE/BACKUP/RESTORE. Un `EXEC` inofensivo pide
  confirmacion de mas: sale mas barato que escribir de menos.
- Una base SQL Server alcanzable por RED (VPN/LAN) se modela como un lugar **local** con
  bloque `db` apuntando al host: el cliente corre en esta maquina. No hace falta SSH.
- ATENCION sqlcmd: **ignora la codepage de entrada cuando el SQL va por stdin** y destroza el
  no-ASCII (una `ñ` entra rota y queda rota EN LA BASE). Por eso en local Windows Witral
  deja el SQL en un temporal UTF-8 con BOM bajo `<raiz>\.witral\tmp\`, lo pasa con `-i` y
  lo borra despues. No "arreglar" esto volviendo a stdin.
- `psql_aplicar(donde, ruta_sql, origen, base, confirmado)` — aplica un `.sql`
  (migraciones). Witral LEE el archivo (desde `origen`, por defecto el mismo `donde`) y
  manda el contenido por stdin al psql del lugar de la BASE: sirve para bases detras de
  tunel cuyo psql no ve el filesystem local (ej. `origen="local"`, `donde="dev_porafuera"`).
  Requiere que el lugar tenga config `db`.

### Puerto serie (generico)
- `serial_puertos(donde)` — lista los COM/tty visibles con su descripcion. Solo lectura.
- `serial_enviar(puerto, texto, baud, bits, paridad, stop, framing, ack, timeout, reintentos, hexa, donde)`
  — envia por el puerto y espera respuesta. **El encuadre es un PARAMETRO, no algo cableado:**
  `framing="crudo"` habla con cualquier equipo por serial (balanza, impresora, placa);
  `framing="stx_etx_crc16arc"` habla el encuadre tipico de los POS integrados de varios adquirentes y la
  herramienta **calcula el CRC al enviar y lo valida al recibir** — el que llama nunca ve un CRC.
  Se llama `arc` porque "CRC-16" a secas es ambiguo (ARC, MODBUS, CCITT y XMODEM diferen).
  Con `ack=True` acusa recibo con ACK y manda NAK si el CRC vino mal; **el POS espera ese ACK**,
  sin el reenvia la respuesta. Reenvia ante NAK hasta `reintentos` y corta ante EOT.
  `hexa=True` agrega el volcado hex de la trama. Tope 40s por llamada. Requiere `pyserial`.
  Pruebas del framing sin hardware: `witral/server/pruebas_puerto_serial.py`.

### Red
- `ping(host, donde)` · `tcp_socket(host, puerto, donde)`.
- `http_request(url, metodo, cuerpo, headers_json, params_json, donde, a_archivo,
  max_salida)` — peticion HTTP desde un lugar. `params_json`: query params como JSON;
  Witral los percent-encodea en Python (UTF-8), asi el no-ASCII (u con dieresis, enie)
  llega intacto sin pelear con el shell — **usar SIEMPRE esto para no-ASCII en la URL,
  nunca curl via `run`**. `donde`: la peticion sale de ese lugar (curl remoto); sirve
  para servicios que solo escuchan en localhost del server. `a_archivo`: guarda el cuerpo
  de la respuesta en esa ruta del lugar y devuelve solo status + tamano + ruta — **usar
  para respuestas grandes** (JSON de APIs, dumps): inline atascan el transporte MCP.
  Despues procesar el archivo con `leer`/`buscar_contenido`/`run`. `max_salida` acota el
  cuerpo inline (trunca con aviso). **`auth`** (ronda 14): autorizacion por NOMBRE de
  credencial, sin que el token pase por la conversacion — `"bearer:<cred>"`,
  `"token:<cred>"` (GitHub clasico), `"basic:<cred>"` (usa el usuario guardado en la
  credencial) o `"header:<Nombre>:<cred>"`. El valor se enmascara (····) en toda salida.

### Secretos (Credential Manager de Windows)
- `secreto(nombre, filtro)` — credenciales guardadas, POR NOMBRE y **sin exponer el valor
  nunca**. Sin `nombre`: lista las genericas disponibles. Con `nombre`: si existe, con que
  usuario, cuantos caracteres mide y cuando se escribio. Solo lectura, sin confirmacion.
- El valor se usa pasandolo por nombre a otra tool: hoy `http_request(..., auth="bearer:X")`.
  Eso reemplaza el patron de escribir un script de PowerShell descartable para leer un token
  del Credential Manager y probarlo (scripts que despues hay que acordarse de borrar).
- Guardar una credencial es cosa del usuario, una vez, en su terminal:
  `cmdkey /generic:<nombre> /user:<usuario> /pass`. Alternativa sin Windows: variable de
  entorno `WITRAL_SECRETO_<NOMBRE>`.

### Audio (ronda 19)
- `transcribir(archivo, donde, modelo, idioma, salida, vad, prompt, umbral)` — transcribe un
  audio (o el audio de un video) con faster-whisper. Se lanza como TRABAJO y devuelve el id
  al instante: seguirlo con `run_esperar(id, donde, hasta_patron="listo en|error")`; el
  progreso sale segmento a segmento. Salidas con el nombre base del audio, junto a el o en
  `salida`: `.txt` (texto limpio), `.tiempos.txt` (`[mm:ss.ss]` por segmento, palabras de
  baja confianza como `[palabra?]`, segmentos dudosos con `(?)`), `.srt` y `.lrc`.
- `modelo`: tiny/base/small/medium (defecto)/large-v3. La primera vez con cada uno se
  descarga de Hugging Face a la cache del usuario (medium ~1,5 GB). En CPU, `small` hace
  40 s de audio en ~15 s; `medium` y `large-v3` son bastante mas lentos y mas precisos.
- `idioma`: `es` por defecto, `auto` para detectar. Whisper no conoce el mapudungun: esas
  partes salen aproximadas y marcadas. `prompt` orienta vocabulario (nombres, palabras en
  otra lengua); en Windows no admite `%` ni comillas dobles (el comando va a un `.cmd`).
- `vad`: salta silencios. Sobre canto con musica el VAD puede descartar TODO; si no deja
  nada, el script repite solo sin VAD y lo dice en el log.
- Instalacion: extra `audio` del pyproject, desde `server/`: `uv sync --extra audio --inexact`
  (`--inexact` para no tocar lo demas del venv). Fija `av<16`: faster-whisper 1.2.1 usa un
  argumento de `av.open` que av 19 elimino. En remoto el script se lleva a
  `~/.witral/transcribir.py` y corre con `python3` del lugar, que debe tener faster-whisper.

### Descargas (ronda 23)
- `bajar_youtube(url, formato, salida, calidad, resolucion, donde)` — baja el audio o el video
  de UN enlace de YouTube con yt-dlp. Se lanza como TRABAJO y devuelve el id al instante:
  seguirlo con `run_esperar(id, donde, hasta_patron="^LISTO |ERROR")`; la linea
  `LISTO <ruta>` trae el archivo final.
- `formato`: `original` (defecto: el audio tal como lo entrega YouTube, opus o m4a, SIN
  recomprimir — la mejor calidad disponible), `mp3` (`calidad` en kbps, defecto 320), `wav`
  (no mejora la calidad, queda comodo para editar) o `mp4` (video con audio; `resolucion` es
  el alto MAXIMO en pixeles, sin ella la mejor disponible — sobre 1080p el video viene en
  VP9/AV1, no en h264).
- `salida`: carpeta de destino; por defecto `referencias` en la raiz del lugar (con otro
  `donde` local, en la raiz de ese lugar). El archivo se llama `<titulo> [<id>].<ext>`.
- Si el enlace trae una lista, baja SOLO ese video. Solo lugares locales. Solo YouTube.
- Cada trabajo usa una carpeta propia de intermedios (`.witral/tmp/bajar-<x>`): se puede
  pedir el mismo video en dos formatos a la vez sin que se pisen.
- Instalacion: extra `descargas` del pyproject, desde `server/`:
  `uv sync --extra descargas --inexact`. Para mp3/wav/mp4 hace falta ademas **ffmpeg** en la
  maquina (Windows: `winget install Gyan.FFmpeg`); sin el solo funciona `original`. Witral lo
  busca en el PATH y en las carpetas de winget.
- **deno** (Windows: `winget install DenoLand.Deno`): el runtime de JavaScript con que yt-dlp
  resuelve los desafios de YouTube. Sin el todavia baja, pero yt-dlp avisa que ese camino esta
  en retirada y que pueden faltar formatos. Witral lo busca igual que a ffmpeg y, si esta, lo
  pasa con `--js-runtimes`. Los scripts que deno ejecuta vienen en el paquete `yt-dlp-ejs`,
  que entra con el extra (`yt-dlp[default]`): no se bajan de GitHub en cada corrida.
- **Cuando deja de funcionar**: YouTube cambia seguido. Lo primero es actualizar yt-dlp y sus
  scripts (`uv lock --upgrade-package yt-dlp --upgrade-package yt-dlp-ejs` y repetir el sync).
  Los avisos de yt-dlp quedan en `err.log` del trabajo: mirarlos aunque la descarga termine.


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

---

## 3. QUE TOOL USAR PARA CADA COSA (resumen)

| Necesidad                                    | Tool                                  |
|----------------------------------------------|---------------------------------------|
| Crear archivo nuevo / reescribir chico       | `escribir`                            |
| Leer un rango de un archivo grande           | `leer` con `desde`/`hasta`            |
| Editar por texto exacto y unico              | `editar_literal`                      |
| Editar por rango (con red de seguridad)      | `editar_linea` con `ancla`            |
| Convertir saltos de linea LF/CRLF            | `convertir_eol`                       |
| Revisar sintaxis antes de mover/compilar     | `verificar_sintaxis`                  |
| Buscar contenido (archivo o proyecto)        | `buscar_contenido`                    |
| Buscar contenido con contexto (-B/-A)        | `buscar_contenido` con `antes`/`despues` |
| Buscar por nombre de archivo                 | `buscar_nombre`                       |
| Ver estado del repo                          | `git_status` (no `git_log`)           |
| Revisar cambios antes del commit             | `git_diff`                            |
| Cerrar el ciclo git (en una pasada)          | `git_publicar` (confirmado=True)      |
| Editar codigo y verificar de una             | `editar_linea` con `verificar=True`   |
| Instalar/relanzar app en el POS              | `adb_install` / `adb_relanzar`        |
| Capturar logs del POS filtrados             | `adb_logcat`                          |
| Ver la pantalla del POS (imagen)            | `adb_captura`                         |
| Tapear por texto (una llamada)              | `adb_tap_texto`                       |
| Esperar una condicion (UI o logcat)         | `adb_esperar`                         |
| Correr un guion de humo del POS             | `adb_guion`                           |
| Ver el arbol de vistas crudo                | `adb_ui`                              |
| Ver parametros (DataStore) del POS           | `datastore_get`                       |
| Cambiar un parametro del POS en QA           | `datastore_set` (confirmado=True)     |
| Poblar un datastore entero (muchas claves)   | `datastore_poblar` (confirmado=True)  |
| Ver si un trabajo termino (sin bloquear)     | `run_status(id)`                      |
| Esperar un trabajo cuando no queda mas nada  | `run_esperar(id)`                     |
| Desplegar (copiar+restart+humo) en una pasada| `desplegar` (confirmado=True)         |
| Copiar entre lugares (forma compacta)        | `copiar(origen="l:ruta", destino=…)`  |
| Ver/resolver conflictos de merge             | `git_conflictos` / `git_resolver`     |
| Compilar Android en local Windows            | `gradle_build` -> `run_esperar(id)`   |
| Consultar una base (cualquier motor)         | `sql(donde, comando)`                 |
| Comando arbitrario (ultimo recurso)          | `run` (confirmado salvo solo lectura) |
| Ver por que fallo un build                   | `gradle_errores(job_id)`              |
| Bajar audio o video de YouTube (referencias) | `bajar_youtube(url, formato)`         |
| Leer el codigo de un APK/JAR ajeno           | `descompilar` -> `run_esperar(id)`    |
| Logcat de una sola app / filtrado fino       | `adb_logcat(filtro="package:… -tag:…")` |
| Buscar sin entrar en carpetas ocultas        | `buscar_contenido(excluir=".*")`      |
| Esperar una LINEA concreta de un trabajo     | `run_esperar(id, hasta_patron="...")` |
| Estado del ultimo trabajo, sin acarrear el id| `run_status(id="ultimo")`             |
| Seguir un log sin repetir lo ya visto        | `run_esperar(desde_out=N, desde_err=M)` |
| Aviso real cuando termina un trabajo         | `run_async(..., al_terminar="...")`   |
| Datos de prueba que se deshacen solos        | `sql("BEGIN; ...; ROLLBACK;")`        |
| Sincronizar repo -> webroot (con --delete)   | `sincronizar` (ensayo primero)        |
| Ver el indice de un archivo largo            | `leer(archivo, esquema=True)`         |
| Leer varios archivos remotos de una          | `leer_varios("a.php b.php")`          |
| Saber si el build tiene errores de tipos     | `verificar_tipos(proyecto, donde)`    |
| Llevar un archivo del sandbox al lugar remoto| puente -> maquina -> `copiar` (seccion 5) |
| Traer un archivo entero del remoto al sandbox| `copiar` -> maquina -> puente (seccion 5) |
| Editar un archivo en un lugar remoto         | `editar_literal`/`editar_linea` con `donde` |
| Saber que build esta instalada en el POS     | `adb_estado_app(serial, paquete)`     |
| Instalar sobre una version mas nueva         | `adb_install(..., permitir_downgrade=True)` |
| Traer la base de una app del dispositivo     | `adb_pull(..., paquete=...)` -> `sqlite` |
| Mirar un archivo .db                         | `sqlite(archivo, "SELECT ...")`       |
| Comando que pelea con cmd (comillas, findstr)| `run` tal cual (`shell="auto"` ya desvia) |
| Usar un token sin exponerlo                  | `http_request(auth="bearer:<cred>")`  |
| Ver que credenciales hay guardadas           | `secreto()` (nunca muestra el valor)  |
| Leer un archivo grande sin pelear con el puente | stagearlo al sandbox (ver receta)  |

---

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

---

## 5. RECETARIO: que NO se puede, alternativas y uso correcto

Reglas practicas destiladas del uso real. Leer antes de improvisar.

**Trabajos largos (mas de ~45-60s).**
- NO SE PUEDE: correrlos con `run` — el cliente MCP corta la llamada (~60s) aunque el
  timeout interno sea mayor. Tampoco improvisar detach con `nohup … &` via run: a veces
  vuelve con -1 sin arrancar.
- ALTERNATIVA: `run_async` -> id -> polling con `run_status(id)` cada 20-60s ->
  `run_matar(id)` si hay que abortar. La salida queda en `.witral/jobs/<id>/` del lugar
  y sobrevive a reinicios: un trabajo lanzado en una conversacion se puede consultar
  desde otra.
- REGLA (pedido del usuario, 2026-08-05): tras lanzar un trabajo largo, lo NATURAL es
  devolver el control y hacer otras cosas por mientras (mas ediciones, revisar logs,
  responder); recien al necesitar el resultado, `run_status(id)` (no bloquea). Reservar
  `run_esperar(id)` para cuando no queda otra tarea util y solo falta que termine.
- Ronda 18: el id NO se inventa ni hace falta acarrearlo — `id="ultimo"`. Si hay que
  encadenar esperas: primero `hasta_patron` (si se sabe que linea se espera), y si no,
  `desde_out`/`desde_err` del pie `[delta]` para no recibir de nuevo lo ya visto.
- NO SE PUEDE: que Witral avise solo al terminar (el tope es del cliente MCP y Witral no
  puede empujar). ALTERNATIVA: `run_async(..., al_terminar="<comando>")` — el aviso lo
  emite la maquina que termino (centinela, webhook, mensaje).
- ATENCION en Windows: `timeout /t` NO sirve dentro de un job (no soporta stdin redirigido);
  para esperas usar `powershell -NoProfile -Command "Start-Sleep N"`.

**Mover un archivo entre el sandbox de Claude y un lugar (desde unas decenas de KB).**
- NO SIRVE: `subir_b64` por trozos. Todo el base64 pasa por la respuesta del modelo: en la
  practica (2026-11) hubo que partir en trozos de ~14 KB, una respuesta se corto y un
  archivo de 40 KB fue inviable. Con MB directamente no llega nunca. El limite es del
  transporte, no de Witral. `subir_b64` queda para lo chico (pocos KB) o binarios minimos.
- NO HACE FALTA: usar GitHub de intermediario ni abrir nada en el servidor. El punto de
  intercambio que ambos lados leen ya existe: la maquina del usuario. Sirve igual con
  repos privados.
- CAMINO CORRECTO, en dos tramos, ninguno de los cuales tiene ese tope:
  1. **Sandbox -> maquina del usuario**: el puente de dispositivos escribe el archivo en una
     carpeta conectada (`device_commit_files` con el uuid que devuelve el envio del archivo).
     Requiere que la carpeta este conectada (`device_request_folder_access`, una vez).
  2. **Maquina del usuario -> lugar remoto**: `copiar(origen="local:ruta",
     destino="wedwed:/ruta")`, que va por SFTP y mueve MB sin problema.
- Si el destino final era la maquina local, el tramo 1 ya es todo el camino.
- CAMINO INVERSO (lugar remoto -> sandbox, p. ej. comparar un `.js` entero del servidor con
  la copia del sandbox): `copiar(origen="wedwed:/ruta", destino="local:ruta")` y despues
  `device_stage_files` sobre esa ruta local. `leer` es para mirar tramos, no para traer
  el archivo entero. Si solo hay que saber SI difieren: `md5sum` en cada lado.
- POR QUE Witral no lee el sandbox directo: el sandbox corre en la nube de Claude y Witral
  en la maquina del usuario; el sandbox no acepta conexiones entrantes. Lo unico que los
  une es el puente de dispositivos, y ese solo mueve archivos de carpetas conectadas.
- Texto chico (un parche, un archivo de pocos KB) -> `escribir`, sin base64.

**Editar un archivo en un lugar REMOTO.**
- NO CONVIENE: `sed -i` por `run`. Es fragil con espacios dobles y caracteres especiales,
  no avisa si no encontro nada, y no deja respaldo.
- ALTERNATIVA: `editar_literal(..., donde="wedwed")` o `editar_linea(..., donde="wedwed")`.
  Funcionan igual que en local: falla si el texto no esta o esta repetido, y el respaldo
  queda en `~/.witral/bak/` del lugar. Con `verificar=True`, chequeo de sintaxis EN el
  servidor en el mismo viaje.

**Antes de editar un repo que se trabaja desde mas de una maquina.**
- `git_fetch` + `git_status` ANTES de la primera edicion. Si dice `behind`, `git_pull`
  primero. Editar sobre una copia atrasada termina en un push rechazado y en rehacer el
  trabajo sobre la version nueva (paso en la ronda 22, con la guia misma).

**Archivos grandes (logs, TSV de resultados, dumps).**
- NO CONVIENE: `leer` sin rango (la autodefensa lo corta igual, pero gasta contexto).
- ALTERNATIVA: `leer cola=N` para el final; `leer desde/hasta` por tramos;
  `buscar_contenido` (regex, acepta archivo o carpeta) como grep; o procesar EN el lugar
  (`run` con awk/python) y traer solo el resumen.
- MEJOR TODAVIA cuando Claude corre EN LA NUBE (Cowork) y el archivo esta en local: no
  leerlo por rangos sobre el puente, sino **stagearlo de una** al sandbox de Claude
  (`device_stage_files` del puente de dispositivos) y ahi leerlo/grepearlo con las tools
  del sandbox, que no dependen del puente. Requiere que la carpeta este conectada
  (`device_request_folder_access` sobre la raiz de Proyectos, una vez por sesion). Un
  archivo de miles de lineas pasa a ser UNA transferencia en vez de N llamadas, y cada
  llamada de menos es una oportunidad de menos de que el puente se caiga en el medio.

**Respuestas HTTP grandes (APIs con JSON de cientos de KB).**
- NO SE PUEDE: traerlas inline — atascan el transporte MCP (timeout de 4 min).
- ALTERNATIVA: `http_request … a_archivo="ruta"` (guarda en el lugar, devuelve status +
  tamano + ruta) y despues `leer`/`buscar_contenido`/`run` sobre el archivo.

**No-ASCII (n con tilde, u con dieresis) en URLs o comandos.**
- NO SE PUEDE: armar la URL a mano o usar curl via `run` — el locale del shell la rompe.
- ALTERNATIVA: `http_request` con `params_json` (Witral percent-encodea en Python).

**SQL y migraciones.**
- Multi-sentencia en `psql` funciona (stdin, muestra todos los result sets).
- Migracion con el .sql local contra base detras de tunel:
  `psql_aplicar(donde="dev_porafuera", origen="local", ruta_sql=..., confirmado=True)`.
- Otra base del mismo lugar: parametro `base` (no tocar lugares.json).
- NO usar psycopg boilerplate: `psql_aplicar` ya lee el archivo y lo manda por stdin.
- NO SE PUEDE (ronda 18): SQL inline por `run` (`psql -c "..."`, `sqlcmd -Q "..."`,
  `sqlite3 x.db "..."`). `run` se niega antes de ejecutar, aunque venga `confirmado=True`,
  y nombra la tool tipada. Las comillas anidadas con SQL o JSON adentro son justo lo que el
  stdin de `sql` evita. Escape para un cliente sin tool (mysql): `sql_inline=True`.
- REGLA (ronda 18): datos de prueba van envueltos en `BEGIN` ... `ROLLBACK` (en sqlserver
  `BEGIN TRANSACTION`) en UNA sola llamada a `sql`: cargar, consultar y deshacer juntos. Asi
  se deshacen pase lo que pase. Motivo: un error de comillas dejo un fixture sin restaurar
  porque la restauracion dependia de que un segundo comando llegara a correr.

**Git.**
- Ciclo normal: `git_publicar` (pipeline con diff visible; lista los untracked NUEVOS y
  acepta `excluir` para dejar polizones afuera).
- Si el cliente cuelga el pipeline (paso intermedio largo o cliente inestable): cadena
  manual `git_add` -> `git_diff --cached --stat` -> `git_commit` -> `git_push`, que son
  llamadas cortas y confiables. SIEMPRE verificar con `git_status` antes de reintentar:
  la operacion pudo completarse aunque la respuesta se perdiera.

**Crear un repo en GitHub (no solo empujar a uno que ya existe).**
- NO SE PUEDE con las tools de git: `git_push` empuja a un repo existente, crearlo es API.
  Tampoco con SSH: `git@github.com` autentica pero no expone creacion de repos.
- ALTERNATIVA (desde ronda 14): `http_request` con `auth` por nombre de credencial, sin que
  el token pase por la conversacion.

      http_request(
        url="https://api.github.com/orgs/<ORG>/repos",
        metodo="POST",
        auth="bearer:<cred>",
        headers_json='{"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}',
        cuerpo='{"name":"<repo>","private":true,"auto_init":false}')

  El usuario guarda el token una vez: `cmdkey /generic:<cred> /user:<usuario> /pass`.
  Token fine-grained sobre la ORG con Administration + Contents + Metadata (`Administration:
  write` es lo que habilita crear repos). Si la org bloquea los fine-grained, token clasico
  con scope `repo` y `auth="token:<cred>"`.
- **Reparto:** el `push` va por SSH con la llave del usuario y NO necesita el token; el token
  es solo para crear y administrar por API. Si el push falla por permisos, el problema es la
  llave o la membresia en la org, no el token.
- NO escribir un `.ps1` descartable que lea el token de un archivo: es justo el patron que
  ronda 14 vino a reemplazar (y despues hay que acordarse de borrar el archivo y el script).
- Convencion acordada con el usuario (2026-08-19): cualquier accion DESTRUCTIVA por API
  —borrar un repo, cambiar visibilidad, tocar permisos— se pregunta antes.

**Compilar Android en local Windows.**
- SE PUEDE (desde ronda 10): `gradle_build(proyecto, tarea)` lanza el build como
  trabajo asincrono con el fix del sandbox puesto (JAVA_TOOL_OPTIONS redirige el
  socket AF_UNIX de los pipes NIO fuera del TMP). Seguirlo con `run_esperar(id)`;
  codigo 0 = BUILD SUCCESSFUL; errores de Kotlin = lineas `e:` del out.log del job
  (`buscar_contenido` sobre `.witral/jobs/<id>/out.log` con patron `^e:`).
- Despues del build: `adb_install` + logcat/datastore/relanzar, como siempre.

**Consultar Sonar por archivo (SonarCloud).**
- Tool nativa (desde ronda 11): `sonar_archivo(ruta)` — issues abiertos de ESE archivo,
  formateados (L<linea> [SEVERIDAD] regla: mensaje), ordenados por severidad. Sin `ruta`:
  resumen del proyecto por severidad. `nuevos=True`: solo codigo nuevo. `proyecto` por
  `proyecto` sale de WITRAL_SONAR_PROYECTO o de systemProp.sonar.projectKey (nunca
  cableado en el codigo). Solo lectura, sin confirmacion, UNA llamada. El token
  se lee de ~/.gradle/gradle.properties (systemProp.sonar.token, el mismo de gradlew sonar).
- **`rama` (desde 2026-08-11): la rama de SonarCloud a consultar.** SIN ESE PARAMETRO SE
  RESPONDE POR LA RAMA POR DEFECTO del proyecto, que casi nunca es la que uno acaba de
  analizar. Si el analisis se subio con `gradle_build(proyecto, "sonar
  -Dsonar.branch.name=<rama>")`, hay que pasar la MISMA rama aca. La salida ahora SIEMPRE
  dice a que rama corresponden los numeros, incluso cuando no se pidio ninguna: no alcanza
  con poder pedir la rama correcta, hay que poder darse cuenta de que se leyo la equivocada.
  Motivo: paso en vivo — se analizo una rama de release dos veces, se consulto la tool, y las
  dos veces devolvio los mismos numeros de la rama principal. Lo unico que delato el
  problema fue que el total no se moviera despues de corregir dos issues.
- USO NATURAL: consultar el archivo ANTES de tocarlo (foto de sus issues) y re-consultar
  despues del proximo analisis. Para el usuario en terminal existe el equivalente
  `herramientas\sonar_archivo.ps1 <ruta>` (mismo comportamiento, -Nuevos, -Proyecto).
- ATENCION: SonarCloud refleja el ULTIMO analisis subido, no el working tree. Tras editar, los
  hallazgos nuevos y las lineas corridas recien aparecen al correr
  `gradle_build(proyecto, "sonar")` de nuevo (~5 min). Flujo: consultar antes de tocar ->
  editar -> compilar -> sonar -> re-consultar.

**Windows REMOTO por SSH.**
- NO SOPORTADO: la ejecucion remota asume shell POSIX (falla con mensaje claro).

**Si una llamada MCP cuelga 4 minutos sin respuesta.**
- Primero verificar con una tool LIVIANA de lectura (`lugares`, `git_status`) si el
  servidor sigue vivo y si la operacion en realidad se completo. NUNCA reintentar a
  ciegas una accion con efectos (commit, push, migracion) sin mirar el estado antes.
- Preferir llamadas cortas y de un solo paso cuando el cliente ande inestable.

**"The device is not connected to the bridge" (Claude en la nube, Cowork).**
- QUE ES: el puente entre el sandbox de Claude y el Claude Desktop del usuario, NO Witral.
  Witral esta corriendo del otro lado sin enterarse; el corte esta en el transporte. Por eso
  no hay reintento que Witral pueda hacer: cuando el puente se cae, la llamada ni siquiera
  llega. Reconecta solo, en general en segundos.
- QUE SI ES DE WITRAL, y esta cubierto: el estado de los trabajos vive en disco
  (`.witral/jobs/<id>/`), asi que un `run_async` lanzado antes del corte sigue corriendo y se
  consulta despues con `run_status(id)`, incluso desde otra conversacion. Los backups de
  cada edicion tambien estan en disco. Nada de lo que estaba en vuelo se pierde por el corte.
- COMO OPERAR: llamadas CORTAS y de un solo paso (cada llamada es una exposicion); despues de
  un corte, verificar con una tool liviana ANTES de reintentar algo con efectos; para lo
  largo, `run_async` en vez de `run` (el trabajo sobrevive al corte, la llamada no); para
  leer mucho, stagear al sandbox (ver "Archivos grandes") en vez de N lecturas por rango.
- El tope de 45s de `run` (ronda 14) juega para el mismo lado: un comando que se pasa vuelve
  como timeout limpio y accionable, no como una llamada que se muere sin decir nada.

**Siempre.**
- `run` pide `confirmado=True` salvo comando de solo lectura en lugar no sensible (ver
  seccion 2); `run_async` lo pide siempre. Cuando lo piden: proponer el comando y esperar
  la confirmacion explicita.
- El cwd de `run`/`run_async` es la raiz del lugar: usar rutas relativas a ella.
- Editar codigo con `editar_literal`/`editar_linea` + `verificar=True` (chequeo de
  sintaxis en el mismo viaje); los backups quedan en `.witral/bak/`.

---

## 6. NOTAS DE OPERACION

- **Cambios de codigo de Witral requieren reinicio completo** de Claude Desktop para cargarse.
- **Llamadas en paralelo** (ronda 21): cada tool corre en su propio hilo (hasta 8 a la vez), asi
  una llamada lenta ya no congela a las demas. El cache de conexiones SSH y la bitacora tienen
  su propio candado. El cliente MCP sigue cortando cada llamada a los ~60 s: lo largo va igual
  por `run_async`.
- **Backups con rotacion automatica**: `.witral/bak/` ya se poda solo (se conservan los 12
  mas nuevos de cada archivo y se borran los de mas de 30 dias, local y remoto). Los backups
  ESPEJAN la ruta relativa del archivo (`.witral/bak/<ruta>/<nombre>.<ts>.bak`), asi dos
  archivos con el mismo nombre en modulos distintos no colisionan. La
  **papelera** (`.witral/papelera/`) sigue creciendo con el uso: vaciarla de vez en cuando
  con `vaciar_papelera`.
- **Confirmaciones**: las acciones destructivas o de proposito general (`borrar`, `vaciar_papelera`,
  `run` que no sea de solo lectura, `matar_proceso`, `servicio` no-status, `git_push`,
  `psql_aplicar`) piden `confirmado=True`.
- **Filesystem como respaldo**: mientras Witral siga en desarrollo y autoeditandose, conviene
  mantener el conector Filesystem disponible como red de seguridad, por si un bug impide que
  Witral arranque y haya que editar su codigo desde afuera.
- **Repo**: el codigo de Witral vive en `Proyectos\witral\` y se publica en
  `https://github.com/rapiman/Witral`.

---

## 7. HISTORIAL Y PENDIENTES

- Lo nuevo de cada ronda: `CHANGELOG.md`.
- Las notas de sesion de las rondas 2 a 18 (contexto de por que cada tool es como es),
  la autenticacion de git con varias cuentas de GitHub y las verificaciones en vivo:
  `references/historial.md`.
- Pendiente menor: `lugares.json` duplicado en `server/` y `server/witral/` (ambos
  gitignoreados); confirmar con el usuario cual sobra.

