# WITRAL PARA CLAUDE

Punto de entrada para trabajar con **Witral**, el servidor MCP propio que
opera sobre la raiz de proyectos del lugar `local` (ver `lugares.json`) y sobre los
servidores remotos configurados.

> COMO LEER ESTA GUIA (ronda 24). Este archivo es el NUCLEO: se lee entero al empezar y es
> corto a proposito. El detalle de cada tool esta en anexos, en `references/guia/`. No se leen
> todos: se lee el del area que toca la tarea, antes de usar sus tools por primera vez en la
> conversacion (seccion 2). Antes de improvisar algo que no sale, el recetario (seccion 5).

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

## 2. CATALOGO DE TOOLS: donde esta cada cosa

La descripcion que trae cada tool alcanza para el caso simple. El anexo trae lo que la
descripcion no dice: los porques, los limites y las trampas ya pisadas. Rutas relativas a la
raiz del repo (`witral\`); se leen con `leer`.

| Area | Tools | Anexo |
|------|-------|-------|
| Archivos y edicion | `leer`, `leer_varios`, `escribir`, `anexar`, `subir_b64`, `listar`, `mover`, `borrar`, `editar_literal`, `editar_linea`, `convertir_eol`, `verificar_sintaxis`, `verificar_tipos`, `buscar_nombre`, `buscar_contenido` | `references/guia/archivos-y-edicion.md` |
| Git | `git_status`, `git_diff`, `git_publicar`, `git_commit`, `git_push`, `git_pull`, `git_fetch`, `git_identidad`, `git_conflictos`... | `references/guia/git.md` |
| Ejecucion y trabajos | `run`, `run_async`, `run_status`, `run_esperar`, `run_matar`, `procesos`, `matar_proceso`, `servicio`, `sincronizar`, `copiar`, `desplegar` | `references/guia/ejecucion-y-trabajos.md` |
| Bases de datos | `sql`, `psql`, `psql_aplicar`, `sqlite` | `references/guia/bases-de-datos.md` |
| Red, serie, secretos | `http_request`, `ping`, `tcp_socket`, `serial_puertos`, `serial_enviar`, `secreto` | `references/guia/red-serie-secretos.md` |
| Audio y descargas | `transcribir`, `bajar_youtube` | `references/guia/audio-y-descargas.md` |
| Android | `adb_*`, `datastore_*`, `gradle_build`, `gradle_errores`, `descompilar` | `references/guia/android.md` |
| Limitaciones conocidas (seccion 4) | lo que no anda y por que | `references/guia/limitaciones.md` |
| Recetario (seccion 5) | que NO se puede, alternativas y uso correcto | `references/guia/recetario.md` |

Cuando otro documento o un mensaje de error dice "seccion 4" o "seccion 5", son esos dos
ultimos anexos. Las tools que no aparecen en la tabla (`lugares`, `limpiar_witral`,
`vaciar_papelera`, `sonar_archivo`) estan explicadas en este nucleo o en el recetario.

**Lo minimo, sin abrir ningun anexo:**
- Preferir la tool tipada a `run`. `run` es la escotilla: pide `confirmado=True` salvo
  comando de solo lectura en un lugar no sensible.
- Lo que tarda mas de ~45 s va por `run_async` y se sigue con `run_esperar` (con
  `hasta_patron` si se sabe que linea se espera) o `run_status`. `id="ultimo"` evita acarrear
  el id.
- Editar con `editar_literal` o `editar_linea` + `ancla`, con `verificar=True` si es codigo.
  Cada edicion deja respaldo en `.witral/bak/`.
- Antes de editar un repo que se trabaja desde mas de una maquina: `git_fetch` + `git_status`.
- Commit: `git_publicar`. Exige identidad LOCAL en el repo y muestra con cual firmo.
- Archivo grande: `leer(esquema=True)` primero, despues el rango. Nunca entero.
- Despues de un corte o de una llamada colgada: mirar el estado con una tool liviana ANTES de
  reintentar algo con efectos.
- En un lugar `[sensible]` todo lo que escribe pide confirmacion: proponer y esperar.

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
| Bajar solo un tramo de un video              | `bajar_youtube(url, desde=, hasta=)`  |
| Probar una tool sin reiniciar Witral         | `python -m witral.probar <tool> ...`  |
| Liberar espacio de `.witral` (jobs, tmp)     | `limpiar_witral` (ensayo primero)     |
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

En `references/guia/limitaciones.md`. Leerlo cuando algo falla de una forma que no se explica
sola (un build, `ssh`, un comando multilinea, una app con ventana): varias de esas ya estan
diagnosticadas ahi.

---

## 5. RECETARIO: que NO se puede, alternativas y uso correcto

En `references/guia/recetario.md`. Leerlo antes de improvisar: trabajos largos, mover archivos
entre el sandbox y un lugar, archivos y respuestas grandes, SQL y migraciones, crear un repo
en GitHub, Sonar, y que hacer cuando el puente se cae.

---

## 6. NOTAS DE OPERACION

- **Cambios de codigo de Witral requieren reinicio completo** de Claude Desktop para cargarse.
- **Probar una tool sin reiniciar** (ronda 24): desde `server/`,
  `.venv\Scripts\python.exe -m witral.probar <tool> clave=valor ...` llama a la tool en un
  proceso aparte, con el codigo que hay en disco. Sirve para una tool nueva (que el cliente
  todavia no ve) y para comprobar un cambio antes de pedir el reinicio. Sin argumentos lista
  las tools con su firma. Corre la tool DE VERDAD y no pasa por las confirmaciones del
  cliente: lo que pida `confirmado=True` hay que pasarselo a mano.
- **PATH al dia en Windows** (ronda 24): `run`, `run_async` y los trabajos releen el PATH del
  registro en cada llamada y agregan lo que falte. Un programa instalado con Witral corriendo
  (winget, un instalador) se ve sin reiniciar el servidor. Antes daba "no se reconoce como
  comando" sin explicar por que.
- **Lineas que van a un `.cmd`** (ronda 24): una tool que lanza un trabajo arma su linea con
  `transporte.linea_de_comando(partes, windows)` a partir de la LISTA de argumentos; no se
  concatena a mano. Pone comillas siempre (un `&` en una URL cortaba la linea), duplica el `%`
  y rechaza la comilla doble.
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
- **`limpiar_witral(dias, donde, confirmado)`** (ronda 24): lo que NO se podaba solo —
  `.witral/jobs/` (los logs de cada trabajo) y `.witral/tmp/`. Sin `confirmado` es un ENSAYO:
  dice cuantos elementos y cuanto espacio, con los mas pesados, y no toca nada. Con
  `confirmado=True` borra definitivamente lo que lleva mas de `dias` (defecto 30) sin
  modificarse. No borra un trabajo que sigue corriendo, ni `bak`, ni la papelera. Solo lugares
  locales. OJO con `tmp`: ahi tambien hay archivos que dejo el usuario; mirar el ensayo.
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
