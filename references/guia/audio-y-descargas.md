# Guia de Witral — Audio y descargas

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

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

### Descargas (rondas 23 y 24)
- `bajar_youtube(url, formato, salida, calidad, resolucion, desde, hasta, max_minutos, lista,
  max_videos, indice, donde)` — baja el audio o el video de un enlace con yt-dlp. Pese al
  nombre acepta **YouTube, Bandcamp, SoundCloud y Vimeo** (solo YouTube esta probado en vivo).
  Se lanza como TRABAJO y devuelve el id al instante: seguirlo con
  `run_esperar(id, donde, hasta_patron="^LISTO |ERROR|does not pass filter")`; la linea
  `LISTO <ruta>` trae el archivo final.
- `formato`: `original` (defecto: el audio tal como lo entrega el sitio, opus o m4a, SIN
  recomprimir — la mejor calidad disponible), `mp3` (`calidad` en kbps, defecto 320), `wav`
  (no mejora la calidad, queda comodo para editar) o `mp4` (video con audio; `resolucion` es
  el alto MAXIMO en pixeles, sin ella la mejor disponible — sobre 1080p el video viene en
  VP9/AV1, no en h264).
- **Tramo** (`desde` / `hasta`): en segundos (`80`) o como `1:20` / `1:02:03`. Sirve uno solo.
  El archivo lleva el tramo en el nombre (`... (1m20s-2m05s).mp3`) y no pisa al video entero.
  El corte es exacto. En audio se baja el audio ENTERO y se corta al convertir (un solo paso
  de conversion); en `mp4` se baja solo el tramo y se recodifica. Un tramo en `original` sale
  en `.opus`: copia exacta si el sitio entrega opus (YouTube), convertido una vez si no.
- **Tope de duracion** (`max_minutos`, defecto 30; 0 = sin tope): un video mas largo NO se
  baja. El trabajo termina con codigo 0, SIN linea `LISTO`, y el log dice `does not pass
  filter`. Con `hasta`, el tope se le aplica al tramo y no al video entero.
- **Lista** (`lista=True`): baja la lista entera, hasta `max_videos` (defecto 25), en una
  subcarpeta con el nombre de la lista; sale un `LISTO` por video, asi que se espera a que el
  trabajo termine, sin `hasta_patron`. Sin `lista`, de un enlace con lista baja SOLO ese video.
- `salida`: carpeta de destino; por defecto `referencias` en la raiz del lugar. El archivo se
  llama `<titulo> [<id>].<ext>`.
- **De donde salio cada archivo**: `indice=True` (defecto) agrega una linea por archivo a
  `referencias.tsv` en la carpeta de destino (fecha, titulo, canal, duracion, tramo, enlace,
  archivo; separado por tabs, abre en una planilla). Ademas el titulo, el autor y el enlace
  quedan DENTRO del archivo (salvo en wav).
- Cada trabajo usa una carpeta propia de intermedios (`.witral/tmp/bajar-<x>`): se puede
  pedir el mismo video en dos formatos a la vez sin que se pisen. Solo lugares locales.
- Instalacion: extra `descargas` del pyproject, desde `server/`:
  `uv sync --extra descargas --inexact`. Hace falta ademas **ffmpeg** en la maquina (Windows:
  `winget install Gyan.FFmpeg`); sin el solo funciona `original` de un video entero.
- **deno** (Windows: `winget install DenoLand.Deno`): el runtime de JavaScript con que yt-dlp
  resuelve los desafios de YouTube. Sin el todavia baja, pero yt-dlp avisa que ese camino esta
  en retirada y que pueden faltar formatos. Si esta, Witral lo pasa con `--js-runtimes`. Los
  scripts que deno ejecuta vienen en el paquete `yt-dlp-ejs`, que entra con el extra
  (`yt-dlp[default]`): no se bajan de GitHub en cada corrida.
- **Cuando deja de funcionar**: los sitios cambian seguido. Lo primero es actualizar yt-dlp y
  sus scripts (`uv lock --upgrade-package yt-dlp --upgrade-package yt-dlp-ejs` y repetir el
  sync) y correr `pruebas_ronda24_red.py`, que baja un video corto de verdad. Los avisos de
  yt-dlp quedan en `err.log` del trabajo: mirarlos aunque la descarga termine.
- **Ficha de una referencia** (receta, no tool): `bajar_youtube(url, formato="wav")` ->
  esperar el `LISTO` -> con esa ruta, `transcribir` (letra con tiempos) y, en trarin,
  `medir_bpm`. Witral no puede llamar a trarin: son dos servidores distintos y los une quien
  llama.
