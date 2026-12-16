# Guia de Witral — Ejecucion, trabajos, sincronizar y desplegar

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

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
