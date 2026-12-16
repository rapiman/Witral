# Guia de Witral — Git

> Anexo de `WITRAL_PARA_CLAUDE.md` (raiz del repo), que es el punto de entrada y dice
> que anexo leer para cada cosa. Este archivo vive en un repo PUBLICO: mismas reglas
> que el nucleo (sin credenciales, IPs internas ni datos de clientes).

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
