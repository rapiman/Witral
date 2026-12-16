# Guia de Witral — Seccion 5: recetario

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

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
