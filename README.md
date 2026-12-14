# Job Radar 🎯

Busca cada mañana **prácticas pre profesionales, puestos junior y trabajo remoto abierto a Perú/LATAM**
en 7 bolsas de empleo con API pública, descarta lo que no te sirve y te manda un resumen a tu Gmail.

| Fuente | Qué aporta |
|---|---|
| Get on Board | Prácticas y empleos tech en LATAM (incluye Perú) |
| Himalayas | Remotos que aceptan postulantes desde Perú |
| Remote OK, Remotive, We Work Remotely, Jobicy | Remotos internacionales en USD |
| Arbeitnow | Remotos/prácticas en empresas europeas |
| **Computrabajo, Bumeran** | Prácticas y empleos en Perú, por scraping de sus páginas públicas |
| **LinkedIn** | Búsqueda pública en Perú **y remotos en el extranjero** (sin iniciar sesión) + tus alertas |
| **Indeed Perú** | Con un navegador real desde tu PC + tus alertas por correo |
| **Talento Perú (SERVIR)** | Prácticas en el Estado, con un navegador real desde tu PC |

### Scraping de bolsas peruanas (`scrapers_peru.py`)

| Sitio | Cómo | Estado |
|---|---|---|
| Computrabajo | Lee el HTML de `pe.computrabajo.com/trabajo-de-<búsqueda>` | ✅ Funciona desde cualquier lugar |
| Bumeran | Usa la misma API JSON que carga su web | ✅ Funciona desde cualquier lugar |
| LinkedIn (Perú y remoto) | Búsqueda pública sin cuenta (`jobs-guest`) | 💻 Desde tu PC en modo prudente (1 búsqueda Lima + 1 remota al día, rotando; si da 429 se detiene hasta mañana). Fuente principal: alertas por correo |
| Indeed Perú | Abre `pe.indeed.com` en Chrome con Playwright | ⛔ Cloudflare pide captcha al navegador automatizado: usar alertas de Indeed por correo |
| Talento Perú (SERVIR) | Abre la página de ofertas en Chrome con Playwright | 💻 Solo desde tu PC en Perú · experimental |

Si una fuente falla, revisa `data/debug/` (copia HTML y captura de lo que vio el navegador). Las fuentes 💻 vienen apagadas. En tu PC actívalas en `config.json`:
`"local_sources": ["linkedin", "linkedin_remoto", "indeed", "servir"]`.

SERVIR es experimental: no pude ver su página desde fuera del Perú. El radar guarda una copia en
`data/debug/servir.html` cada vez que corre; si las ofertas salen mal, mándame ese archivo y se ajusta.

Reglas que respeta: solo páginas públicas, **nunca con tu cuenta** (LinkedIn restringe cuentas que
automatizan), pausas aleatorias entre consultas (3–6 s; 20–40 s en LinkedIn), una ejecución al día, y si
un sitio bloquea o pide captcha se detiene ese sitio ese día, sin intentar saltarse la protección.
Correr desde tu PC no es evadir nada: es el mismo acceso que haces al buscar empleo en tu navegador. Las búsquedas están en
`peru_queries` y `linkedin_queries` de `config.json`. Revisar las condiciones de uso de cada sitio es tu
responsabilidad; úsalo solo para tu búsqueda personal.

**Para que LinkedIn funcione, córrelo desde tu computadora** (ver "Correr en tu PC con Windows").

### Alertas por correo (`alertas_correo.py`)

Complementa el scraping: lee (solo lectura, sin marcar nada como leído) los correos de alerta que esos sitios
ya te mandan, extrae cada oferta y le aplica los mismos filtros que al resto.

Para que funcione, crea alertas en cada sitio con búsquedas como *practicante sistemas*,
*practicante TI*, *practicante ciberseguridad*, *soporte TI junior*, *QA junior*, ubicación Lima/Perú:

- LinkedIn: busca y activa **"Crear alerta de empleo"** — <https://www.linkedin.com/jobs/search/?keywords=practicante%20sistemas&location=Per%C3%BA>
- Indeed: **"Recibir nuevos empleos por email"** — <https://pe.indeed.com/jobs?q=practicante+sistemas>
- Bumeran: **"Crear alerta"** — <https://www.bumeran.com.pe/empleos-busqueda-practicante-sistemas.html>
- Computrabajo: **"Crear alerta"** — <https://pe.computrabajo.com/trabajo-de-practicante-de-sistemas>

El lector está probado con correos reales de LinkedIn (alertas, recomendaciones y "personas como tú
solicitaron"), Indeed ("empleo compatible") y Bumeran ("Jobi encontró para ti"). Computrabajo usa el
mismo lector de tarjetas que Bumeran; si cuando te lleguen sus alertas alguna sale mal, avísame
con un ejemplo y se ajusta.

Si tienes un filtro de Gmail que archiva estas alertas en una etiqueta, pon su nombre en
`email_alert_folder` dentro de `config.json` (por defecto `INBOX`).

## Cómo se ve el reporte

1. **🌎 Trabajo remoto · extranjero / LATAM**: empleos junior y "sin nivel indicado" abiertos a Perú
   (sin prácticas; hasta 45).
2. **🎓 Prácticas en Lima · remoto o híbrido** (hasta 40 en total con la siguiente).
3. **🎓 Prácticas en Lima · presencial** (hasta 15, para que no tape lo demás).

En Perú solo se muestran prácticas ubicadas en Lima o Callao (o 100% remotas). Para ocultar las
presenciales, en `config.json` deja `"peru_modalidades": ["remoto", "híbrido"]`. Los cupos se cambian
con `max_remote`, `max_unleveled`, `max_peru` y `max_peru_presencial`.

## Qué filtra

- **Nivel:** sube prácticas/intern/trainee y junior/entry; descarta senior, semi senior, mid, lead, manager, architect.
- **Ubicación:** descarta "US only", "Europe only", "(Mexico)" en el título, híbridos o presenciales fuera de Perú.
  Marca ✅ lo que está abierto a Perú/LATAM/mundo y ❔ lo que hay que verificar.
- **Área:** solo sistemas (Python, web, Java/C#, BD, soporte/redes, ciberseguridad/auditoría, QA, automatización).
  Descarta marketing, ventas, RR. HH., diseño, etc.
- **Experiencia:** lee la descripción y descarta las ofertas que piden más de 2 años
  (`max_years_experience`). En los remotos "sin nivel indicado" solo deja los que piden ≤ 2 años o
  tienen un título de entrada (analyst, associate, specialist, support…).
- **Novedad:** ofertas de los últimos 21 días y que no te mostró antes (`data/seen.json`).

Todo se ajusta en `config.json` sin tocar código (palabras clave, días, puntaje mínimo, consultas por fuente).

## Usarlo en tu computadora

```bash
python job_radar.py          # genera reports/latest.html (ábrelo en el navegador)
python job_radar.py --all    # vuelve a mostrar también lo ya visto
python job_radar.py --only getonbrd,himalayas
python job_radar.py --only correo                    # solo tus alertas de Gmail
python job_radar.py --correos-dir mis_alertas/       # probar con correos .eml guardados
```

Para leer tus alertas desde tu computadora, define antes las variables:
`GMAIL_USER=tu_correo@gmail.com` y `GMAIL_APP_PASSWORD=xxxxxxxxxxxxxxxx`.

Requiere solo Python 3.9+; no hay que instalar nada.

## Cómo se usa (resumen)

1. **GitHub (automático):** cada día a las 7:17 a. m. te llega un correo con prácticas en Lima
   (Computrabajo, Bumeran), trabajo remoto (7 fuentes internacionales) y tus alertas de Gmail.
2. **Tu PC (opcional):** `ejecutar_windows.bat` busca solo en Talento Perú (SERVIR), que bloquea a
   GitHub, y te manda un segundo correo corto ("Job Radar · PC") sin repetir lo del primero.
3. **LinkedIn:** su búsqueda pública devuelve "429 demasiadas solicitudes" incluso desde casa, así que
   no se fuerza. Sus ofertas entran por **alertas de LinkedIn** en tu Gmail, que GitHub lee cada día.
   Crea alertas remotas como *junior SOC analyst*, *junior security analyst*, *IT support* con
   ubicación **"Latinoamérica"** o **"Todo el mundo"** y filtro **"En remoto"**.
4. **Indeed:** Cloudflare le pide captcha al navegador automatizado, así que tampoco se fuerza. Entra por
   **alertas de Indeed** ("Recibir nuevos empleos por email") en tu Gmail.

## Correr en tu PC con Windows (recomendado para LinkedIn)

1. Instala Python 3 desde <https://www.python.org/downloads/> (marca "Add python.exe to PATH").
   Luego, en una terminal: `pip install playwright` y `python -m playwright install chromium`
   (si ya tienes Google Chrome, el radar lo usa directamente).
2. Copia la carpeta `job-radar` a tu PC, por ejemplo en `C:\job-radar`.
3. En la carpeta crea `credenciales.bat` con dos líneas: `set GMAIL_USER=tu_correo@gmail.com` y `set GMAIL_APP_PASSWORD=tu_contraseña_de_aplicación`. Ese archivo nunca se sube a GitHub.
4. Doble clic en `ejecutar_windows.bat` para probarlo. Verás abrirse Chrome un momento (Indeed y
   SERVIR) y al final se abre el reporte. Si un sitio pide captcha, ese día se salta.
5. Para que corra solo: **Programador de tareas → Crear tarea básica → Diariamente 7:30 a. m. →
   Iniciar un programa → `C:\job-radar\ejecutar_windows.bat`**.

## Que corra solo todos los días (gratis, con GitHub Actions)

Computrabajo, Bumeran, las fuentes internacionales y tus alertas de correo funcionan aquí; LinkedIn
probablemente quede bloqueado (lo indicará el reporte).


1. Crea un repositorio **privado** en GitHub y sube esta carpeta (incluida `.github/`).
2. En tu cuenta de Google activa la verificación en 2 pasos y crea una **contraseña de aplicación**
   en <https://myaccount.google.com/apppasswords> (16 letras). No uses tu contraseña normal.
3. En el repositorio: **Settings → Secrets and variables → Actions → New repository secret** y crea:
   - `GMAIL_USER` → tu correo de Gmail
   - `GMAIL_APP_PASSWORD` → la contraseña de aplicación (sirve para enviar el resumen y para leer tus alertas)
   - `EMAIL_TO` → (opcional) a dónde mandar el resumen; por defecto, a ti mismo
4. Pestaña **Actions → Job Radar diario → Run workflow** para probarlo. Después corre solo a las 7:17 a. m. (hora Perú).

## Úsalo también como proyecto de portafolio

Este script ya es un ejemplo de lo que piden en prácticas de sistemas: consumo de APIs REST y RSS,
limpieza de datos, reglas de puntuación, deduplicación, reportes HTML, envío de correos y CI/CD con
GitHub Actions. Súbelo a tu GitHub público (sin `data/` ni `reports/`) y menciónalo en tu CV como
*"Automatización en Python que monitorea 11 bolsas de empleo (APIs REST, RSS y alertas por IMAP) y envía alertas diarias"*.
