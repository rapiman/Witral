# Guia de Witral — SQLite y bases de datos

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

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
