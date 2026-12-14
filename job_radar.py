#!/usr/bin/env python3
"""Job Radar: busca prácticas, puestos junior y trabajo remoto abierto a Perú/LATAM
en bolsas de empleo con API pública, los puntúa según tu perfil y genera un reporte.

Solo usa la librería estándar de Python (3.9+).

Uso:
    python job_radar.py                 # busca, guarda reports/latest.html y data/seen.json
    python job_radar.py --all           # incluye ofertas ya vistas antes
    python job_radar.py --email         # además envía el reporte por correo (ver README)
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import smtplib
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "Mozilla/5.0 (compatible; job-radar/1.0; personal job search)"
NOW = dt.datetime.now(dt.timezone.utc)


# ---------------------------------------------------------------- utilidades
def fetch(url, as_json=True, retries=2):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode("utf-8", "replace")
            return json.loads(body) if as_json else body
        except Exception as e:  # red, JSON inválido, 429...
            last = e
            time.sleep(2 * (i + 1))
    raise last


def strip_html(s):
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def norm(s):
    return (s or "").lower()


def term_re(term):
    # coincidencia por palabra completa: "jr" no coincide dentro de "jrpg", "soc" no en "social"
    return re.compile(r"(?<![a-z0-9áéíóúñ])" + re.escape(term.lower()) + r"(?![a-z0-9áéíóúñ])")


def any_term(text, terms):
    return [t for t in terms if term_re(t).search(text)]


def to_dt(v):
    if v in (None, ""):
        return None
    try:
        if isinstance(v, (int, float)) or str(v).isdigit():
            return dt.datetime.fromtimestamp(int(v), dt.timezone.utc)
        s = str(v).replace("Z", "+00:00")
        d = dt.datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(str(v))
        except Exception:
            return None


def job(source, id_, title, company, url, location="", desc="", tags=None, date=None,
        level_hint="", loc_status=None, salary=""):
    return {
        "source": source, "id": f"{source}:{id_}", "title": (title or "").strip(),
        "company": (company or "").strip(), "url": url, "location": location or "",
        "desc": strip_html(desc)[:15000], "tags": [str(t) for t in (tags or [])],
        "date": to_dt(date), "level_hint": level_hint or "", "loc_status": loc_status,
        "salary": salary or "",
    }


# ---------------------------------------------------------------- fuentes
def src_remoteok(cfg):
    data = fetch("https://remoteok.com/api")
    out = []
    for j in data[1:]:
        sal = ""
        if j.get("salary_min"):
            sal = f"USD {j['salary_min']:,}–{j.get('salary_max') or j['salary_min']:,}/año"
        out.append(job("Remote OK", j.get("id"), j.get("position"), j.get("company"),
                       j.get("url"), j.get("location") or "", j.get("description"),
                       j.get("tags"), j.get("epoch"), salary=sal))
    return out


def src_remotive(cfg):
    out = []
    for cat in cfg["remotive_categories"]:
        data = fetch(f"https://remotive.com/api/remote-jobs?category={cat}&limit=100")
        for j in data.get("jobs", []):
            out.append(job("Remotive", j["id"], j["title"], j.get("company_name"), j["url"],
                           j.get("candidate_required_location"), j.get("description"),
                           j.get("tags"), j.get("publication_date"), salary=j.get("salary", "")))
    return out


def src_wwr(cfg):
    out = []
    for feed in cfg["wwr_feeds"]:
        root = ET.fromstring(fetch(feed, as_json=False))
        for it in root.iter("item"):
            t = it.findtext("title") or ""
            company, _, title = t.partition(": ")
            out.append(job("We Work Remotely", it.findtext("guid") or it.findtext("link"),
                           title or t, company, it.findtext("link"),
                           it.findtext("region") or "", it.findtext("description"),
                           [it.findtext("category") or ""], it.findtext("pubDate")))
    return out


GOB_SENIORITY = {1: "sin experiencia", 2: "junior", 3: "semi senior", 4: "senior", 5: "expert"}


def src_getonbrd(cfg):
    out = []
    for q in cfg["getonbrd_queries"]:
        url = "https://www.getonbrd.com/api/v0/search/jobs?" + urllib.parse.urlencode(
            {"query": q, "per_page": 100, "expand": '["company"]'})
        data = fetch(url)
        for j in data.get("data", []):
            a = j["attributes"]
            countries = [norm(c) for c in (a.get("countries") or [])]
            modality = a.get("remote_modality") or ""
            if modality == "fully_remote":
                loc = "ok"
            elif "peru" in countries or "perú" in countries:
                loc = "ok"
            else:
                loc = "block"  # híbrido/presencial o remoto solo para otro país
            sen = (((a.get("seniority") or {}).get("data") or {}).get("id"))
            comp = (((a.get("company") or {}).get("data") or {}).get("attributes") or {}).get("name", "")
            sal = f"USD {a['min_salary']}–{a['max_salary']}/mes" if a.get("min_salary") else ""
            desc = " ".join(str(a.get(k) or "") for k in ("description", "functions", "desirable", "projects"))
            out.append(job("Get on Board", j["id"], a.get("title"), comp,
                           (j.get("links") or {}).get("public_url"),
                           f"{', '.join(a.get('countries') or [])} · {modality}", desc,
                           [a.get("category_name") or ""], a.get("published_at"),
                           level_hint=GOB_SENIORITY.get(sen, ""), loc_status=loc, salary=sal))
    return out


def src_himalayas(cfg):
    out = []
    for q in cfg["himalayas_queries"]:
        url = "https://himalayas.app/jobs/api/search?" + urllib.parse.urlencode({"q": q, "country": "Peru"})
        for j in fetch(url).get("jobs", []):
            restr = j.get("locationRestrictions") or []
            loc = "ok" if (not restr or any(norm(r) in ("peru", "perú") for r in restr)) else "block"
            sal = ""
            if j.get("minSalary"):
                sal = f"{j.get('currency') or ''} {j['minSalary']:,}–{j.get('maxSalary') or j['minSalary']:,}/{j.get('salaryPeriod') or ''}"
            out.append(job("Himalayas", j.get("guid"), j.get("title"), j.get("companyName"),
                           j.get("applicationLink") or j.get("guid"),
                           ", ".join(restr[:5]) or "Worldwide", j.get("description") or j.get("excerpt"),
                           j.get("categories"), j.get("pubDate"),
                           level_hint=", ".join(j.get("seniority") or []), loc_status=loc, salary=sal))
    return out


def src_jobicy(cfg):
    out = []
    for ind in cfg["jobicy_industries"]:
        data = fetch(f"https://jobicy.com/api/v2/remote-jobs?count=100&industry={ind}")
        for j in data.get("jobs", []):
            sal = ""
            if j.get("salaryMin"):
                sal = f"{j.get('salaryCurrency', '')} {j['salaryMin']:,}–{j.get('salaryMax') or j['salaryMin']:,}/{j.get('salaryPeriod', '')}"
            out.append(job("Jobicy", j["id"], html.unescape(j.get("jobTitle") or ""), j.get("companyName"),
                           j.get("url"), j.get("jobGeo"), j.get("jobDescription") or j.get("jobExcerpt"),
                           j.get("jobIndustry"), j.get("pubDate"),
                           level_hint=j.get("jobLevel") or "", salary=sal))
    return out


def src_arbeitnow(cfg):
    data = fetch("https://www.arbeitnow.com/api/job-board-api")
    out = []
    for j in data.get("data", []):
        if not j.get("remote"):
            continue  # casi todo es presencial en Alemania
        out.append(job("Arbeitnow", j["slug"], j["title"], j.get("company_name"), j["url"],
                       j.get("location") or "Remote", j.get("description"),
                       j.get("tags"), j.get("created_at"),
                       loc_status="unknown"))  # "remote" suele ser remoto dentro de Alemania
    return out


EML_DIR = None  # --correos-dir: probar con archivos .eml en vez de Gmail


def src_correo(cfg):
    """LinkedIn, Indeed, Bumeran y Computrabajo, leídos desde las alertas que llegan a tu Gmail."""
    import alertas_correo as ac
    if EML_DIR:
        msgs = ac.load_eml_dir(EML_DIR)
    elif os.environ.get("GMAIL_USER") and os.environ.get("GMAIL_APP_PASSWORD"):
        msgs = ac.fetch_from_gmail(cfg.get("email_alert_days", 3), cfg.get("email_alert_folder", "INBOX"))
    else:
        print("correo     omitido (configura GMAIL_USER y GMAIL_APP_PASSWORD para leer tus alertas)")
        return []
    out = []
    for m in msgs:
        source, jobs = ac.parse_message(m)
        for j in jobs:
            out.append(job(source, j["id"], j["title"], j["company"], j["url"], j["location"],
                           "", [], j["date"].isoformat(), loc_status="ok", salary=j.get("salary", "")))
    return out


def _peru(fn_name, queries_key, opts=None, **kw):
    def run(cfg):
        import scrapers_peru as sp
        fn = getattr(sp, fn_name)
        try:
            items = fn(cfg[queries_key], **{**kw, **(opts(cfg) if opts else {})})
        except sp.Blocked as e:
            raise RuntimeError(f"bloqueado por el sitio ({e}); se reintenta mañana")
        return [job(i["source"], i["id"], i["title"], i["company"], i["url"], i["location"], i["desc"],
                    [], i["date"].isoformat() if i["date"] else None,
                    loc_status=None if i["source"].endswith("(remoto)") else "ok", salary=i["salary"])
                for i in items]
    return run


SOURCES = {
    "correo": src_correo,
    "computrabajo": _peru("computrabajo", "peru_queries", pages=1),
    "bumeran": _peru("bumeran", "peru_queries", pages=1),
    "linkedin": _peru("linkedin", "linkedin_queries", lambda c: {"max_queries": c.get("linkedin_max_queries", 1)}),
    "linkedin_remoto": _peru("linkedin", "linkedin_remote_queries",
                             lambda c: {"max_queries": c.get("linkedin_max_queries", 1), "remote_abroad": True}),
    "indeed": _peru("indeed", "peru_queries", headless=False),
    "servir": _peru("servir", "servir_keywords", headless=False),
    "remoteok": src_remoteok, "remotive": src_remotive, "wwr": src_wwr,
    "getonbrd": src_getonbrd, "himalayas": src_himalayas, "jobicy": src_jobicy,
    "arbeitnow": src_arbeitnow,
}


# ---------------------------------------------------------------- puntuación
YEARS_RE = re.compile(
    r"(?:(?:at least|minimum(?: of)?|mínimo(?: de)?|min\.?)\s+)?(\d{1,2})\s*\+?\s*(?:-|–|to|a)?\s*(?:\d{1,2}\s*)?"
    r"(?:years?|yrs?|años?)\s+(?:of\s+|de\s+)?(?:[a-z\-/ ]{0,40}?)?(?:experience|experiencia)", re.I)
ONLY_RE = re.compile(r"\b([a-z][a-z .]{1,30}?)\s+only\b", re.I)


def years_required(text):
    """Menor cantidad de años de experiencia que pide la descripción (None si no dice)."""
    nums = [int(m.group(1)) for m in YEARS_RE.finditer(text or "") if int(m.group(1)) <= 20]
    return min(nums) if nums else None


def score(j, cfg):
    title = norm(j["title"])
    body = norm(" ".join([j["desc"], " ".join(j["tags"])]))
    hint = norm(j["level_hint"])
    reasons = []

    if any_term(title, cfg["level_reject"]) or any(k in hint for k in ("senior", "expert", "director", "executive", "semi senior")) \
            and not any(k in hint for k in ("entry", "junior", "sin experiencia", "intern")):
        return None

    if any_term(title, cfg["title_reject"]):
        return None  # práctica/oferta que no es de sistemas

    # oferta limitada a otro país indicada en el título: "Junior Engineer (Mexico)", "Intern - USA"
    if any_term(title, cfg["title_country_block"]) and not any_term(title, ["peru", "perú", "latam", "latin america", "remote", "worldwide"]):
        return None

    s = 0
    if any_term(title, cfg["level_internship"]) or "intern" in hint:
        s += 10; j["level"] = "Prácticas"; reasons.append("prácticas/intern")
    elif any_term(title, cfg["level_junior"]) or any(k in hint for k in ("entry", "junior", "sin experiencia", "student")):
        s += 7; j["level"] = "Junior"; reasons.append("junior/entry")
    elif "mid" in hint and not any(k in hint for k in ("entry", "junior")):
        return None
    elif any_term(body[:1500], cfg["level_internship"] + cfg["level_junior"]):
        s += 3; j["level"] = "Posible junior"
    else:
        j["level"] = "Sin nivel indicado"

    # experiencia: descarta puestos que piden más años de los que aceptas
    yrs = years_required(j["desc"])
    if yrs is not None and yrs > cfg.get("max_years_experience", 2):
        return None
    j["years"] = yrs

    # ubicación
    loc_text = norm(j["location"])
    status = j["loc_status"]
    if status is None:
        if any_term(loc_text, cfg["location_block"]) or any_term(body[:2500], cfg["location_block"]):
            status = "block"
        elif any(not any_term(m.group(1).lower(), ["latam", "latin america", "americas", "south america", "peru", "worldwide", "anywhere"])
                 for m in ONLY_RE.finditer(loc_text)):
            status = "block"  # "Oceania Only", "Asia Only", etc.
        elif any_term(loc_text, cfg["location_ok"]):
            status = "ok"
        elif any_term(loc_text, cfg["title_country_block"]):
            status = "block"  # p. ej. jobGeo "USA" o "APAC, EMEA" sin LATAM
        else:
            status = "unknown"
    if status == "block":
        return None
    if status == "ok":
        s += 3; reasons.append("abierto a Perú/LATAM/mundo")
    if j["source"] in PERU_SOURCES:
        s += {"remoto": 3, "híbrido": 2}.get(modality(j), 0)
    j["loc_status"] = status

    # habilidades (tope de 5 puntos para que el nivel pese más que la cantidad de tecnologías)
    matched, skill_pts = [], 0
    for area, terms in cfg["skills"].items():
        if any_term(title, terms):
            skill_pts += 3; matched.insert(0, area)
        elif any_term(body, terms):
            skill_pts += 1; matched.append(area)
    tags = norm(" ".join(j["tags"]))
    strong = [a for a, t in cfg["skills"].items() if a != "general_sistemas" and any_term(tags, t)]
    if not matched or not (any_term(title, sum(cfg["skills"].values(), [])) or strong):
        return None  # ni el título ni las categorías son de sistemas
    s += min(skill_pts, 5)
    # prioridad según tu CV: ciberseguridad primero
    s += max([cfg.get("skill_bonus", {}).get(a, 0) for a in matched if any_term(title, cfg["skills"][a])] or [0])
    j["skills"] = matched

    # antigüedad
    if j["date"]:
        age = (NOW - j["date"]).days
        if age > cfg["max_age_days"]:
            return None
        if age <= 3:
            s += 1; reasons.append("reciente")
    j["score"] = s
    j["reasons"] = reasons
    return s


# ---------------------------------------------------------------- reporte
AREA_LABELS = {"python": "Python", "automatizacion": "Automatización", "web": "Web",
               "java_csharp": "Java/C#", "datos_bd": "Datos/SQL", "soporte_redes": "Soporte/Redes/Cloud",
               "ciberseguridad": "Ciberseguridad", "qa": "QA", "general_sistemas": "Sistemas"}


PERU_SOURCES = {"Computrabajo", "Bumeran", "LinkedIn", "Indeed", "Talento Perú (SERVIR)"}


def region(j):
    if j["source"] in PERU_SOURCES:
        return "peru"
    if j["source"] == "Get on Board" and "remote" not in norm(j["location"]):
        return "peru"  # híbrido o presencial en Perú
    return "remoto"


def in_lima(j):
    t = norm(j["location"])
    return "lima" in t or "callao" in t or modality(j) == "remoto"


def modality(j):
    """Modalidad de una oferta peruana según el texto de ubicación."""
    t = norm(j["location"])
    if "presencial y remoto" in t or "híbrido" in t or "hibrido" in t or "hybrid" in t:
        return "híbrido"
    if "remoto" in t or "remote" in t or "home office" in norm(j["title"]):
        return "remoto"
    return "presencial"


def render_html(jobs, cfg, errors, total):
    def card(j):
        date = j["date"].strftime("%d/%m") if j["date"] else "—"
        loc_badge = {"ok": "✅ Abierto a Perú", "unknown": "❔ Verificar ubicación"}[j["loc_status"]]
        return f"""<tr><td style="padding:10px;border-bottom:1px solid #e5e7eb">
<div style="font-size:15px;font-weight:600"><a href="{html.escape(j['url'] or '#')}" style="color:#1d4ed8;text-decoration:none">{html.escape(j['title'])}</a></div>
<div style="color:#374151;font-size:13px">{html.escape(j['company'])} · {html.escape(j['location'][:80])}</div>
<div style="color:#6b7280;font-size:12px;margin-top:3px">{j['level']} · {loc_badge} · {', '.join(AREA_LABELS.get(a, a) for a in j['skills'] if a != 'general_sistemas') or 'Sistemas'}{(' · ' + html.escape(j['salary'])) if j['salary'] else ''}{(' · pide ' + str(j['years']) + ' año(s)') if j.get('years') is not None else ''} · {date} · vía {j['source']} · puntaje {j['score']}</div>
</td></tr>"""

    def table(rows):
        return '<table style="width:100%;border-collapse:collapse">' + "".join(card(j) for j in rows) + "</table>"

    def h2(text):
        return f'<h2 style="font-size:18px;margin:26px 0 4px;padding:6px 8px;background:#eef2ff;border-radius:6px">{text}</h2>'

    def h3(text):
        return f'<h3 style="font-size:15px;margin:14px 0 4px;color:#374151">{text}</h3>'

    remote = [j for j in jobs if region(j) == "remoto"]
    peru = [j for j in jobs if region(j) == "peru"]
    sections = ""
    if remote:
        sections += h2(f"🌎 Trabajo remoto · extranjero / LATAM ({len(remote)})")
        for name, lv in (("🌱 Junior / Entry level", ("Junior",)),
                         ("💼 Sin nivel indicado (revisa requisitos)", ("Sin nivel indicado", "Posible junior"))):
            g = [j for j in remote if j["level"] in lv]
            if g:
                sections += h3(f"{name} ({len(g)})") + table(g)
    flex = [j for j in peru if modality(j) in ("remoto", "híbrido")]
    onsite = [j for j in peru if modality(j) == "presencial"]
    if flex:
        sections += h2(f"🎓 Prácticas en Lima · remoto o híbrido ({len(flex)})") + table(flex)
    if onsite:
        sections += h2(f"🎓 Prácticas en Lima · presencial ({len(onsite)})") + table(onsite)
    if not jobs:
        sections = "<p>No hubo ofertas nuevas que encajen hoy.</p>"
    links = "".join(f'<li><a href="{html.escape(u)}">{html.escape(n)}</a></li>' for n, u in cfg["manual_links"].items())
    err = ("<p style='color:#b45309;font-size:12px'>Fuentes con error hoy: " + html.escape("; ".join(errors)) + "</p>") if errors else ""
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Job Radar {NOW:%d/%m/%Y}</title></head>
<body style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:760px;margin:auto;padding:16px;color:#111827">
<h1 style="font-size:21px;margin-bottom:2px">Job Radar · {NOW:%d/%m/%Y}</h1>
<p style="color:#6b7280;font-size:13px;margin-top:0">{len(jobs)} ofertas nuevas seleccionadas de {total} revisadas.</p>
{err}{sections}
<h2 style="font-size:17px;margin:26px 0 6px">🔎 Búsquedas en Perú para revisar a mano</h2>
<ul style="font-size:14px">{links}</ul>
<p style="color:#9ca3af;font-size:11px">Fuentes: LinkedIn, Computrabajo y Bumeran (páginas públicas), alertas de Indeed/LinkedIn/Bumeran en tu Gmail, Remote OK, Remotive, We Work Remotely, Get on Board, Himalayas, Jobicy, Arbeitnow. Postula siempre desde el enlace original.</p>
</body></html>"""


def send_email(html_body, n, label=""):
    user, pwd = os.environ.get("GMAIL_USER"), os.environ.get("GMAIL_APP_PASSWORD")
    to = os.environ.get("EMAIL_TO") or user
    if not (user and pwd):
        print("Falta GMAIL_USER / GMAIL_APP_PASSWORD; no se envía correo.", file=sys.stderr)
        return
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Job Radar{(' · ' + label) if label else ''}: {n} ofertas nuevas ({NOW:%d/%m})"
    msg["From"], msg["To"] = user, to
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(user, pwd)
        s.sendmail(user, [to], msg.as_string())
    print(f"Correo enviado a {to}")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="no filtrar ofertas ya vistas")
    ap.add_argument("--email", action="store_true", help="enviar el reporte por Gmail")
    ap.add_argument("--only", help="fuentes separadas por coma, ej: getonbrd,remotive,correo")
    ap.add_argument("--correos-dir", help="carpeta con alertas .eml para probar sin conectarse a Gmail")
    args = ap.parse_args()
    global EML_DIR
    EML_DIR = args.correos_dir
    import scrapers_peru
    scrapers_peru.DEBUG_DIR = ROOT / "data" / "debug"

    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    seen_path = ROOT / "data" / "seen.json"
    seen = json.loads(seen_path.read_text()) if seen_path.exists() else {}

    names = args.only.split(",") if args.only else [
        n for n in SOURCES if n not in ("indeed", "servir", "linkedin", "linkedin_remoto") or n in cfg.get("local_sources", [])]
    all_jobs, errors = [], []
    for name in names:
        if name == "linkedin_remoto" and any(e.startswith("linkedin:") for e in errors):
            print(f"{name:10s} omitido: LinkedIn ya bloqueó hoy, no se insiste")
            continue
        try:
            got = SOURCES[name](cfg)
            print(f"{name:10s} {len(got):4d} ofertas")
            all_jobs += got
        except Exception as e:
            errors.append(f"{name}: {type(e).__name__}")
            print(f"{name:10s} ERROR {e}", file=sys.stderr)

    # deduplicar (misma oferta en varias fuentes o varias búsquedas)
    uniq, keys = [], set()
    for j in all_jobs:
        k = (norm(j["title"]), norm(j["company"]))
        if j["id"] in keys or k in keys:
            continue
        keys.update([j["id"], k]); uniq.append(j)

    picked = [j for j in uniq if score(j, cfg) is not None and j["score"] >= cfg["min_score"]]
    if not args.all:
        picked = [j for j in picked if j["id"] not in seen]
    picked.sort(key=lambda j: (-j["score"], -(j["date"].timestamp() if j["date"] else 0)))
    # cupos separados para que las prácticas peruanas no desplacen a los remotos (y viceversa)
    remote = [j for j in picked if region(j) == "remoto" and j["level"] != "Prácticas"]
    if cfg.get("unleveled_requires_entry_signal", True):
        # "sin nivel indicado" solo si pide <= max_years o el título es de entrada
        remote = [j for j in remote if j["level"] not in ("Sin nivel indicado", "Posible junior")
                  or j.get("years") is not None or any_term(norm(j["title"]), cfg["entry_titles"])]
    unleveled = [j for j in remote if j["level"] in ("Sin nivel indicado", "Posible junior")][cfg["max_unleveled"]:]
    remote = [j for j in remote if j not in unleveled][: cfg["max_remote"]]
    allowed = set(cfg.get("peru_modalidades", ["remoto", "híbrido", "presencial"]))
    peru = [j for j in picked if region(j) == "peru" and j["level"] == "Prácticas"
            and in_lima(j) and modality(j) in allowed]
    onsite = [j for j in peru if modality(j) == "presencial"][cfg["max_peru_presencial"]:]
    peru = [j for j in peru if j not in onsite][: cfg["max_peru"]]
    picked = remote + peru

    report = render_html(picked, cfg, errors, len(uniq))
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "latest.html").write_text(report, encoding="utf-8")
    (ROOT / "reports" / "latest.json").write_text(json.dumps(
        [{k: (v.isoformat() if isinstance(v, dt.datetime) else v) for k, v in j.items() if k != "desc"} for j in picked],
        ensure_ascii=False, indent=1), encoding="utf-8")

    for j in picked:
        seen[j["id"]] = NOW.date().isoformat()
    cutoff = (NOW - dt.timedelta(days=90)).date().isoformat()
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    seen_path.parent.mkdir(exist_ok=True)
    seen_path.write_text(json.dumps(seen, indent=0, sort_keys=True))

    print(f"\n{len(picked)} ofertas seleccionadas de {len(uniq)} únicas -> reports/latest.html")
    for j in picked[:15]:
        print(f"  [{j['score']:2d}] {j['level']:<18} {j['title'][:60]} — {j['company'][:25]} ({j['source']})")
    if args.email and picked:
        send_email(report, len(picked), "PC: SERVIR + LinkedIn" if args.only and set(names) <= {"linkedin", "linkedin_remoto", "indeed", "servir"} else "")


if __name__ == "__main__":
    main()
