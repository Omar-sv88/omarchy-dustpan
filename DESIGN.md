# Diseño: Dustpan, limpiador para Omarchy

Estado: revisado y **validado** (30-12-2026). Nombre: Dustpan. Restos: solo caché y estado. Entrega por etapas.

## 1. Objetivo

Plugin de Omarchy (4.6+) que reúne limpieza, desinstalación y análisis de disco, llega a la paridad
con omasweep y Omarchy Cleaner, y pone la seguridad de borrado por delante.

Fuera de alcance: antivirus, "optimizadores" de RAM (incluido `drop_caches`) y buscador de
duplicados.

## 2. Nombre

**Dustpan.** Id del plugin: `io.github.omar-sv88.dustpan`.

## 3. Lo aprendido del código existente

omasweep (87d5cd1, v0.3.0):
- Borrado por descriptores, detección de montajes y de apps abiertas, comandos propios de cada
  herramienta, unos 76 objetivos, lista blanca, simulación, log y tests amplios.
- Antes de borrar repite la condición completa (proceso en uso, cambios recientes, git).

Omarchy Cleaner (1993016, v0.2.1):
- CLI con `--json` que alimenta el panel; ayudante root con verbos fijos.
- El ayudante root está en una carpeta que el usuario puede escribir y se ejecuta con `pkexec`.
- Borra con `rm -rf --one-file-system` con guardas de ruta; no mira si la app está abierta.
- La papelera entra en la limpieza por defecto. El espacio "liberado" sale del escaneo.
- Una acción por IPC (`cleanDefaults`) limpia sin pedir confirmación.

## 4. Arquitectura

```
manifest.json          bar-widget
Panel.qml + ui/        solo pinta; llama a la CLI y lee JSON
bin/<nombre>           CLI (Python, solo biblioteca estándar)
<nombre>/engine        escaneo, plan, borrado seguro, historial
<nombre>/rules/        objetivos declarativos, solo los incluidos
<nombre>/modules       limpieza, desinstalar, explorar, memoria, mantenimiento
tests/                 HOME falso, sin root
```

- **Python en vez de Bash:** borrado por descriptores y JSON nativos, tests más fáciles. Coste: las
  reglas de omasweep se portan, no se copian.
- **Plan y aplicar:** `scan` guarda un plan. `apply <id>` **vuelve a evaluar la regla entera** antes de
  cada borrado (no solo ruta e inodo), exige que la ruta siga saliendo de su regla y no esté protegida.
  El plan caduca y se usa una sola vez.
- El resultado de una acción en terminal vuelve al panel por un fichero de estado escrito de forma
  atómica.

## 5. Seguridad

| Nivel | Ejemplos | Qué pasa | Preseleccionado |
|---|---|---|---|
| Regenerable | cachés conocidas, builds, caché de build de Docker | se borra tras confirmar | sí, si la app está cerrada |
| Personal | instaladores, restos de apps, archivos grandes | va a la Papelera | no |
| Sin clasificar | carpetas de `~/.cache` no reconocidas | se borra tras confirmar | no |
| Definitivo | vaciar papelera, imágenes y contenedores | irreversible, con aviso | no |
| Sistema | pacman, journal, coredumps | irreversible, con vista previa | pacman y journal |

- Lo que va a la Papelera **no libera espacio** hasta vaciarla; la interfaz lo dice.
- Nunca: seguir enlaces, cruzar montajes ni tocar `.ssh`, `.gnupg`, credenciales, sesiones o
  exclusiones. Tampoco una **carpeta que contenga** algo de eso.
- Carpetas sincronizadas: se detectan por la configuración de cada cliente, no solo por el nombre.
- Papelera implementada con `rename` sobre descriptores, no `gio trash` con una ruta. Si está en otro
  sistema de ficheros, se rechaza en vez de copiar.
- Un solo `apply` a la vez, y no durante `omarchy update` o pacman.
- IPC sin acciones destructivas: abrir, escanear y consultar.
- Sin red y sin telemetría.

### Root
- Ningún script nuestro se ejecuta como root; solo `/usr/bin/sudo` con binarios del sistema.
- Límite que queda: el código que construye el comando está en una carpeta que el usuario puede
  escribir. Esto reduce el riesgo, no lo elimina.
- El lanzador flotante de Omarchy ejecuta su texto con `bash -c`: a la terminal solo se le pasa un id de
  plan validado. Los nombres de paquete se comprueban contra `pacman -Qq`.
- Confirmación propia siempre, aunque haya sudo sin contraseña. `sudo -k` al terminar.

### Docker
- Caché de build: regenerable. Imágenes: opt-in, marcando las que no tienen origen remoto.
  Contenedores parados: uno a uno. Volúmenes: nunca.
- Sin grupo `docker` (es el caso de esta máquina) medir requiere sudo: se ofrece sin tamaño.

## 6. Funciones

La columna **Versión** sigue el plan por etapas de la sección 8.

| Función | omasweep | Cleaner | Versión |
|---|---|---|---|
| Cachés de apps, navegadores y desarrollo | sí | parcial | 0.1 |
| Modelos de IA de navegadores, shaders, Steam, Wine, Lutris, Spotify, Telegram, Kdenlive, JetBrains, nube | sí | parcial | 0.1 |
| Apps abiertas y pausa del precalentado del navegador | sí | no | 0.1 |
| Comando propio de cada herramienta | sí | parcial | 0.1 |
| Versiones antiguas (mise, CLIs de IA), extensiones obsoletas | sí | no | 0.1 |
| Docker y Podman | sí | Docker | 0.1 |
| Modelos de IA y navegadores de test (opt-in) | sí | sí | 0.1 |
| Builds de proyectos abandonados | sí | no | 0.1 |
| pacman (y descargas parciales), journal, coredumps, AUR | sí | sí | 0.1 |
| Flatpak (experimental: aquí no está instalado) | sí | no | 0.1 |
| Instaladores viejos y descargas a medias | sí | no | 0.1 |
| Vaciar papelera, también de discos externos | sí | sí | 0.1 |
| Carpetas de caché sin clasificar | no | sí | 0.1 |
| Lanzadores rotos (con `shlex` y `$TERMINAL`), archivos grandes | no | sí | 0.1 |
| Exclusiones, solo/omitir objetivos, selección guardada | sí | sí | 0.1 |
| Retenciones configurables (versiones, días, carpetas de proyectos) | sí | parcial | 0.1 |
| Aviso de menos de 10 GB libres | sí | no | 0.1 |
| Simulación, log, historial, CLI con JSON e IPC | sí | sí | 0.1 |
| Panel gráfico, español e inglés | resumen | sí | 0.1 |
| **Deshacer** (vía Papelera) | no | parcial | 0.1 |
| **Desinstalador con restos** | no | no | 0.2 |
| RAM por app, cerrar, forzar, procesos atascados | no | sí | 0.3 |
| Mantenimiento (fuentes, base de lanzadores, DNS, TRIM, locate) | no | sí | 0.3 |
| Escaneo programado y aviso tras `omarchy update` | hook | timer | 0.3 |
| Huérfanos y snapshots (informativo; lo limpia Omarchy) | no | sí | 0.3 |
| **Explorador de disco** | no | no | 1.0 |

### Criterios
- Journal: por antigüedad (4 semanas). Coredumps: sin preseleccionar, sirven para diagnosticar.
- Huérfanos y snapshots: `omarchy update` ya los limpia; solo se muestran.
- Espacio liberado: estimado y diferencia real de disco, por separado.

### Desinstalador (0.2)
- Se apoya en lo que Omarchy ya trae (`omarchy-remove-launcher-entry` y `omarchy-remove-*`); lo nuestro
  son los restos. Guardar `.desktop` e icono de las web apps antes, para poder deshacer.
- Restos buscados antes, por coincidencia exacta, descartando los que use otra app. Se mueven solo si
  la desinstalación terminó bien.
- Nada preseleccionado. Solo caché y estado; datos y perfiles no se ofrecen.
- `pacman -Rns` sin `--noconfirm`. `-n` borra configuración de `/etc` sin copia: se avisa.

### Explorador de disco (1.0)
- Primero solo lectura; después, mandar a la Papelera. Tamaños aproximados: el disco usa compresión.

### Snapshots
`/home`, `/var/log` y la caché de pacman son subvolúmenes aparte y solo `/` tiene snapshots. Basta una
nota en las acciones sobre `/` (desinstalar, coredumps, Docker).

## 7. Verificación

- HOME falso: enlaces, carpeta cambiada entre escaneo y borrado, proyecto reactivado, plan manipulado
  o caducado, carpeta padre de una ruta protegida, montajes, exclusiones, app abierta, nombres con
  `;`, `$()` o saltos de línea, dos `apply` a la vez, `pacman` cancelado, papelera en otro sistema.
- Cada protección se comprueba rompiéndola: el test debe fallar sin ella.
- CI en un contenedor Arch. Panel probado en Omarchy real.

## 8. Etapas

- **0.1:** motor, limpieza, Papelera y panel. Primero solo escaneo y simulación; el borrado, cuando
  pasen los tests adversos.
- **0.2:** desinstalador.
- **0.3:** RAM, mantenimiento y programación. Aquí se alcanza la paridad.
- **1.0:** explorador de disco.

## 9. Licencia

MIT. Lo portado de omasweep y Omarchy Cleaner conserva su aviso de copyright.

## 10. Decisiones tomadas

1. Nombre: Dustpan.
2. Desinstalador: solo caché y estado; datos y perfiles no se ofrecen.
3. Publicación por etapas.
