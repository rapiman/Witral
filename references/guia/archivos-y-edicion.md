# Guia de Witral — Archivos, edicion, sintaxis y busqueda

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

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
