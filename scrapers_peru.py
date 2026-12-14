"""Scraping de bolsas de empleo peruanas: Computrabajo, Bumeran y LinkedIn (páginas públicas).

Reglas que sigue este módulo, a propósito:
- Solo páginas públicas, SIN iniciar sesión. Nunca uses tu cuenta de LinkedIn aquí:
  LinkedIn restringe las cuentas que detecta automatizando.
- Pocas consultas, con pausas aleatorias entre una y otra, una vez al día.
- Si un sitio responde con bloqueo (401/403/429, captcha o página de verificación),
  se detiene ese sitio y sigue con los demás. No intenta saltarse protecciones.
- Indeed y Talento Perú (SERVIR) rechazan las IP de servidores y del extranjero. Se leen con un
  navegador real (Playwright) desde TU computadora en Perú, sin trucos anti-detección: si aparece
  un captcha o verificación, ese sitio se salta ese día.
"""
import datetime as dt
import html
import json
import random
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
NOW = dt.datetime.now(dt.timezone.utc)
PE_TZ = dt.timezone(dt.timedelta(hours=-5))


class Blocked(Exception):
    """El sitio pidió que paremos (rate limit, captcha o verificación)."""


def _get(url, data=None, headers=None, min_wait=3, max_wait=6):
    time.sleep(random.uniform(min_wait, max_wait))  # ritmo humano: nunca ráfagas
    h = {"User-Agent": BROWSER_UA, "Accept-Language": "es-PE,es;q=0.9"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data else "GET")
    for intento in range(2):
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429, 999):
                raise Blocked(f"HTTP {e.code}")
            raise
        except (TimeoutError, urllib.error.URLError):
            if intento:
                raise
            time.sleep(random.uniform(10, 20))  # el sitio está lento: esperar y reintentar una vez


def _text(fragment):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def slugify(s):
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _ago(text):
    """'Hace 4 horas', 'Ayer', 'Hace 3 días', 'Más de 30 días' -> datetime aproximada."""
    t = text.lower()
    if "hora" in t or "minuto" in t or "hoy" in t:
        return NOW
    if "ayer" in t:
        return NOW - dt.timedelta(days=1)
    m = re.search(r"(\d+)\s*d[ií]a", t)
    if m:
        return NOW - dt.timedelta(days=int(m.group(1)) + (1 if "más" in t else 0))
    m = re.search(r"(\d+)\s*semana", t)
    if m:
        return NOW - dt.timedelta(weeks=int(m.group(1)))
    m = re.search(r"(\d+)\s*mes", t)
    return NOW - dt.timedelta(days=30 * int(m.group(1))) if m else None


# ------------------------------------------------------------------ Computrabajo
def computrabajo(queries, pages=1):
    """Lee https://pe.computrabajo.com/trabajo-de-<búsqueda> (HTML del servidor)."""
    out, seen = [], set()
    for q in queries:
        for p in range(1, pages + 1):
            url = f"https://pe.computrabajo.com/trabajo-de-{slugify(q)}" + (f"?p={p}" if p > 1 else "")
            page = _get(url)
            if "box_offer" not in page and ("captcha" in page.lower() or "challenge" in page.lower()):
                raise Blocked("verificación anti-bots")
            cards = re.findall(r"<article[^>]*box_offer[^>]*>.*?</article>", page, re.S)
            for a in cards:
                oid = re.search(r"data-id='([^']+)'", a)
                link = re.search(r'<h2.*?<a[^>]*href="([^"#]+)[^"]*"[^>]*>(.*?)</a>', a, re.S)
                if not (oid and link) or oid.group(1) in seen:
                    continue
                seen.add(oid.group(1))
                ps = [_text(x) for x in re.findall(r"<p[^>]*>(.*?)</p>", a, re.S)]
                extras = [_text(x) for x in re.findall(r'<div class="fs13 mt15">(.*?)</div>', a, re.S)]
                company = re.sub(r"^\d,\d\s+", "", ps[0]) if ps else ""  # quita la nota "4,6"
                salary = next((e for e in extras if "S/" in e), "")
                modality = next((e for e in extras if "S/" not in e), "")
                out.append({
                    "source": "Computrabajo", "id": oid.group(1), "title": _text(link.group(2)),
                    "company": company, "url": urllib.parse.urljoin("https://pe.computrabajo.com", link.group(1)),
                    "location": ", ".join(x for x in [ps[1] if len(ps) > 1 else "", modality] if x),
                    "date": _ago(ps[2]) if len(ps) > 2 else None, "salary": salary, "desc": "",
                })
            if len(cards) < 20:
                break  # no hay más páginas
    return out


# ------------------------------------------------------------------ Bumeran
def bumeran(queries, pages=1):
    """Bumeran es una app JavaScript; su propia web carga las ofertas desde esta API JSON."""
    out, seen = [], set()
    for q in queries:
        for p in range(pages):
            body = json.dumps({"filtros": [], "query": q}).encode()
            raw = _get(f"https://www.bumeran.com.pe/api/avisos/searchV2?pageSize=20&page={p}&sort=RECIENTES",
                       data=body, headers={"Content-Type": "application/json", "x-site-id": "BMPE",
                                           "Referer": "https://www.bumeran.com.pe/"})
            try:
                data = json.loads(raw)
            except ValueError:
                raise Blocked("respuesta no válida (posible bloqueo)")
            for a in data.get("content", []):
                if a["id"] in seen:
                    continue
                seen.add(a["id"])
                try:
                    date = dt.datetime.strptime(a.get("fechaHoraPublicacion", ""), "%d-%m-%Y %H:%M:%S").replace(tzinfo=PE_TZ)
                except ValueError:
                    date = None
                company = "Empresa confidencial" if a.get("confidencial") else (a.get("empresa") or "")
                out.append({
                    "source": "Bumeran", "id": str(a["id"]), "title": a.get("titulo", ""), "company": company,
                    "url": f"https://www.bumeran.com.pe/empleos/{slugify(a.get('titulo', ''))}-{a['id']}.html",
                    "location": ", ".join(x for x in [a.get("localizacion"), a.get("modalidadTrabajo")] if x),
                    "date": date, "salary": "", "desc": a.get("detalle", ""),
                })
            if (p + 1) * 20 >= data.get("total", 0):
                break
    return out


# ------------------------------------------------------------------ LinkedIn
LINKEDIN_PERU_GEOID = "102927786"


LINKEDIN_WORLDWIDE_GEOID = "92000000"


def linkedin(queries, max_queries=1, remote_abroad=False, rotate=True):
    """Búsqueda pública de empleos de LinkedIn (la que se ve sin iniciar sesión).

    LinkedIn bloquea rápido las IP de servidores en la nube (GitHub Actions incluido).
    Desde tu computadora suele responder si se le hacen pocas consultas lentas.
    Si bloquea, se devuelven las ofertas obtenidas hasta ese momento.
    """
    out, seen = [], set()
    if rotate and queries:  # cada día otra búsqueda: pocas consultas diarias, pero en una semana se cubren todas
        start = (dt.date.today().toordinal() * max_queries) % len(queries)
        queries = (queries[start:] + queries[:start])
    for q in queries[:max_queries]:
        if remote_abroad:  # remotos en cualquier país; los filtros del radar descartan "solo USA", etc.
            params = {"keywords": q, "geoId": LINKEDIN_WORLDWIDE_GEOID, "location": "Worldwide", "f_WT": "2"}
        else:
            params = {"keywords": q, "geoId": LINKEDIN_PERU_GEOID, "location": "Perú"}
        params.update({"f_TPR": "r604800", "start": 0})  # última semana
        params = urllib.parse.urlencode(params)
        try:
            page = _get(f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?{params}",
                        min_wait=20, max_wait=40)
        except Blocked:
            if out:
                break  # nos quedamos con lo que ya tenemos
            raise
        if "base-search-card" not in page:
            if 'http-equiv="refresh"' in page or "challenge" in page:
                if out:
                    break
                raise Blocked("página de verificación")
            continue  # búsqueda sin resultados
        for c in page.split("<li>")[1:]:
            jid = re.search(r"jobPosting:(\d+)", c)
            if not jid or jid.group(1) in seen:
                continue
            seen.add(jid.group(1))
            g = lambda pat: _text((re.search(pat, c, re.S) or [None, ""])[1])
            location = g(r'job-search-card__location">(.*?)</span>')
            if not remote_abroad and location and not re.search(r"per[uú]|lima", location, re.I):
                continue  # LinkedIn a veces mezcla resultados de otros países
            when = re.search(r'datetime="([^"]+)"', c)
            out.append({
                "source": "LinkedIn" + (" (remoto)" if remote_abroad else ""), "id": jid.group(1), "title": g(r'base-search-card__title">(.*?)</h3>'),
                "company": g(r'base-search-card__subtitle">(.*?)</h4>'),
                "url": f"https://www.linkedin.com/jobs/view/{jid.group(1)}/",
                "location": location or "Perú",
                "date": dt.datetime.fromisoformat(when.group(1)).replace(tzinfo=PE_TZ) if when else None,
                "salary": g(r'job-search-card__salary-info">(.*?)</span>'), "desc": "",
            })
    return out


# ------------------------------------------------------------------ Navegador real (Indeed, SERVIR)
DEBUG_DIR = None  # job_radar.py lo apunta a data/debug para guardar copias de las páginas


BLOCK_PHRASES = ("verify you are human", "verifica que eres", "verificar que eres", "are you a robot",
                 "eres un robot", "unusual traffic", "tráfico inusual", "access denied", "acceso denegado",
                 "request blocked", "solicitud bloqueada", "attention required", "checking your browser",
                 "just a moment", "un momento")


def _browser_pages(urls, name, headless=False, wait_ms=4000, ready_selector=None):
    """Abre cada URL en Chrome/Chromium con Playwright y entrega (url, page, aviso_de_bloqueo).

    Solo mira el TEXTO VISIBLE para detectar bloqueos (muchas páginas normales cargan un script de
    reCAPTCHA en su código sin pedirte nada). Guarda copia HTML y captura en data/debug/ para revisar.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError("instala Playwright: pip install playwright && python -m playwright install chromium")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=headless)  # tu Chrome, si lo tienes
        except Exception:
            browser = pw.chromium.launch(headless=headless)
        page = browser.new_page(locale="es-PE")
        try:
            for i, url in enumerate(urls):
                time.sleep(random.uniform(4, 8))
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                if ready_selector:
                    try:  # esperar a que carguen los resultados (hasta 20 s)
                        page.wait_for_selector(ready_selector, timeout=20000)
                    except Exception:
                        pass
                page.wait_for_timeout(wait_ms)
                if DEBUG_DIR:
                    DEBUG_DIR.mkdir(parents=True, exist_ok=True)
                    (DEBUG_DIR / f"{name}_{i + 1}.html").write_text(page.content(), encoding="utf-8")
                    page.screenshot(path=str(DEBUG_DIR / f"{name}_{i + 1}.png"))
                visible = page.inner_text("body").lower()[:5000]
                hit = next((w for w in BLOCK_PHRASES if w in visible), None)
                yield url, page, hit
        finally:
            browser.close()


INDEED_JS = """() => [...document.querySelectorAll('div.job_seen_beacon, li div.cardOutline')].map(c => {
  const a = c.querySelector('h2.jobTitle a, a[data-jk]');
  const t = s => (c.querySelector(s)?.innerText || '').trim();
  return {jk: a?.getAttribute('data-jk') || '', title: (a?.innerText || '').trim(),
          company: t('[data-testid="company-name"], .companyName'),
          location: t('[data-testid="text-location"], .companyLocation'),
          salary: t('[data-testid="attribute_snippet_testid"], .salary-snippet-container'),
          posted: t('[data-testid="myJobsStateDate"], .date')};
}).filter(j => j.jk && j.title)"""


def indeed(queries, headless=False):
    """Busca en pe.indeed.com con un navegador real (solo desde una PC en Perú)."""
    urls = [f"https://pe.indeed.com/jobs?q={urllib.parse.quote_plus(q)}&l=Per%C3%BA&fromage=14&sort=date" for q in queries]
    out, seen = [], set()
    for url, page, hit in _browser_pages(urls, "indeed", headless, ready_selector="div.job_seen_beacon"):
        found = page.evaluate(INDEED_JS)
        if not found and hit:
            if out:
                break  # nos quedamos con lo ya obtenido
            raise Blocked(f"la página muestra '{hit}' (ver data/debug/indeed_*.png)")
        for j in found:
            if j["jk"] in seen:
                continue
            seen.add(j["jk"])
            out.append({"source": "Indeed", "id": j["jk"], "title": j["title"], "company": j["company"],
                        "url": f"https://pe.indeed.com/viewjob?jk={j['jk']}", "location": j["location"] or "Perú",
                        "date": _ago(j["posted"]) if j["posted"] else None,
                        "salary": j["salary"] if "S/" in j["salary"] else "", "desc": ""})
    return out


SERVIR_URL = "https://app.servir.gob.pe/DifusionOfertasExterno/faces/consultas/ofertas_laborales.xhtml"
SERVIR_JS = """(kw) => {
  const re = new RegExp(kw, 'i'); const out = [];
  for (const el of document.querySelectorAll('tr, li, div')) {
    const txt = (el.innerText || '').trim();
    if (!re.test(txt) || txt.length > 900) continue;
    // quedarse con el contenedor más pequeño (la fila/tarjeta), no con la tabla o la página entera
    if ([...el.querySelectorAll('tr, li, div')].some(d => re.test(d.innerText || ''))) continue;
    // subir hasta la tarjeta completa (título + entidad + enlace) mientras contenga una sola oferta
    let card = el;
    while (!['TR', 'LI'].includes(card.tagName) && card.parentElement && (card.parentElement.innerText || '').length < 700 &&
           (card.parentElement.innerText.match(new RegExp(kw, 'gi')) || []).length === 1) card = card.parentElement;
    if (out.some(o => o.el === card)) continue;
    const a = card.querySelector('a[href]') || card.closest('a[href]');
    out.push({el: card, text: (card.innerText || '').trim(), href: a ? a.href : ''});
  }
  return out.map(({el, ...rest}) => rest);
}"""


def servir(keywords=("practicante", "practicas"), headless=False):
    """Talento Perú (SERVIR): practicas en el Estado. EXPERIMENTAL: guarda una copia de la página
    y una captura en data/debug/servir_1.* para poder ajustar el lector si cambia el diseño."""
    out, seen = [], set()
    for _, page, hit in _browser_pages([SERVIR_URL], "servir", headless, wait_ms=8000):
        rows = page.evaluate(SERVIR_JS, "|".join(keywords))
        if not rows and hit:
            raise Blocked(f"la página muestra '{hit}' (ver data/debug/servir_1.png)")
        for row in rows:
            lines = [l.strip() for l in re.split(r"[\n\t]+", row["text"]) if l.strip()]
            title = next((l for l in lines if re.search("|".join(keywords), l, re.I)), lines[0])
            entity = next((l for l in lines if re.search(r"ministerio|municipalidad|gobierno|instituto|"
                           r"superintendencia|hospital|universidad|banco|sunat|seguro|programa|autoridad|"
                           r"organismo|poder judicial|contralor|defensor|registro|servicio", l, re.I) and l != title), "")
            key = (title.lower(), entity.lower())
            if key in seen:
                continue
            seen.add(key)
            out.append({"source": "Talento Perú (SERVIR)", "id": f"{title}|{entity}", "title": title,
                        "company": entity or "Entidad pública", "url": row["href"] or SERVIR_URL,
                        "location": "Perú (sector público)", "date": None, "salary": "",
                        "desc": " ".join(lines)})
    return out
