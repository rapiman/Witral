# Guia de Witral — Red, puerto serie y secretos

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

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
