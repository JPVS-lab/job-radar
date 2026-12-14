"""Lee las alertas de empleo que LinkedIn, Indeed, Bumeran y Computrabajo envían a tu Gmail
y las convierte en ofertas para Job Radar.

No hace scraping de esos sitios: solo lee correos que ya recibes, con tu permiso
(contraseña de aplicación de Gmail, acceso de solo lectura por IMAP).
"""
import datetime as dt
import email
import email.policy
import imaplib
import os
import re
import urllib.parse
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

SENDERS = {
    "linkedin.com": "LinkedIn",
    "indeed.com": "Indeed",
    "bumeran.com": "Bumeran",
    "computrabajo.com": "Computrabajo",
}

# textos de botones, avisos y adornos que nunca son el título de una oferta
JUNK = re.compile(
    r"^(nuevo|nueva|destacad[oa]|urgente|hoy|ayer|publicado.*|hace .*|postularme|postulación rápida|"
    r"postular|ver|ver empleo|ver más.*|ver todos.*|ver anuncio.*|ver oferta.*|solicitud sencilla|"
    r"solicitar.*|apto discapacidad|full-time|part-time|tiempo completo|medio tiempo|presencial|"
    r"remoto|híbrido|hibrido|guardar|\||·)$", re.I)


class _Tokens(HTMLParser):
    """Convierte el HTML del correo en una lista de (texto, enlace)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.href, self.skip, self.out = None, 0, []

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head", "title"):
            self.skip += 1
        if tag == "a":
            self.href = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head", "title"):
            self.skip = max(0, self.skip - 1)
        if tag == "a":
            self.href = None

    def handle_data(self, data):
        t = re.sub(r"[\s‌͏\xad]+", " ", data).strip()
        if t and not self.skip and re.search(r"\w", t):
            self.out.append((t, self.href or ""))


def tokens(html_text):
    p = _Tokens()
    p.feed(html_text)
    return p.out


def _split_company(line):
    """'Bancom Perú · Lima (Híbrido)' -> ('Bancom Perú', 'Lima (Híbrido)')"""
    if "·" in line:
        a, _, b = line.partition("·")
        return a.strip(), b.strip()
    return line.strip(), ""


def _linkedin_url(href):
    m = re.search(r"/jobs/view/(\d+)", href)
    return (f"https://www.linkedin.com/jobs/view/{m.group(1)}/", m.group(1)) if m else (None, None)


def parse_linkedin(toks):
    """Alertas de empleo, 'empleos recomendados' y 'personas como tú solicitaron'."""
    jobs, seen = [], set()
    for i, (text, href) in enumerate(toks):
        url, jid = _linkedin_url(href)
        if not url or jid in seen or JUNK.match(text):
            continue
        nxt = [t for t, h in toks[i + 1:i + 4] if h == href and not JUNK.match(t)]
        company, location = _split_company(nxt[0]) if nxt else ("", "")
        seen.add(jid)
        jobs.append({"id": jid, "title": text, "company": company, "location": location or "Perú", "url": url})
    return jobs


def parse_indeed(toks, subject=""):
    """Correos 'empleo compatible' (1 oferta) y alertas con varias ofertas."""
    jobs, seen = [], set()
    for i, (text, href) in enumerate(toks):
        if "indeed." not in href or JUNK.match(text) or len(text) < 6:
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else ("", "")
        if "·" not in nxt[0] and " - " not in nxt[0]:
            continue  # el título va seguido de "Empresa · Ubicación"
        company, location = _split_company(nxt[0].replace(" - ", " · ", 1))
        key = (text.lower(), company.lower())
        if key in seen:
            continue
        seen.add(key)
        salary = next((t for t, _ in toks[i + 2:i + 5] if "S/." in t or "por mes" in t or "por hora" in t), "")
        jobs.append({"id": f"{text}|{company}", "title": text, "company": company,
                     "location": location or "Perú", "url": href, "salary": salary})
    if not jobs and " en " in subject:  # respaldo: el asunto es "TÍTULO en EMPRESA"
        title, _, company = subject.rpartition(" en ")
        link = next((h for t, h in toks if t.lower().startswith("ver empleo") and h), "")
        jobs.append({"id": f"{title}|{company}", "title": title, "company": company,
                     "location": "Perú", "url": link})
    return jobs


def _posted_days(text):
    t = text.lower()
    if "hoy" in t or "hora" in t:
        return 0
    if "ayer" in t:
        return 1
    m = re.search(r"(\d+)\s*d[ií]a", t)
    if m:
        return int(m.group(1)) + (1 if "más de" in t else 0)
    m = re.search(r"(\d+)\s*semana", t)
    return int(m.group(1)) * 7 if m else None


def parse_cards(toks, domain):
    """Bumeran (y Computrabajo): cada oferta es un bloque dentro de un solo enlace:
    [Nuevo] [Publicado hace N días] Título · Empresa · Ubicación · Jornada · Modalidad · Postularme"""
    groups, cur_href, cur = [], None, []
    for text, href in toks:
        if href and href == cur_href:
            cur.append(text)
        else:
            if cur_href and cur:
                groups.append((cur_href, cur))
            cur_href, cur = href, [text] if href else []
    if cur_href and cur:
        groups.append((cur_href, cur))

    jobs, seen = [], set()
    for href, texts in groups:
        if domain not in href and "delivery." not in href:
            continue
        days = next((d for d in (_posted_days(t) for t in texts if re.match(r"(publicad|hace|hoy|ayer)", t, re.I)) if d is not None), None)
        fields = [t for t in texts if not JUNK.match(t) and not re.match(r"(publicad|hace )", t, re.I)]
        if len(fields) < 2 or len(texts) < 3:
            continue  # logos, botones y enlaces del pie
        title, company = fields[0], fields[1]
        location = fields[2] if len(fields) > 2 else "Perú"
        modality = next((t for t in texts if t.lower() in ("presencial", "remoto", "híbrido", "hibrido")), "")
        key = (title.lower(), company.lower())
        if key in seen:
            continue
        seen.add(key)
        jobs.append({"id": f"{title}|{company}", "title": title, "company": company,
                     "location": f"{location}{' · ' + modality if modality else ''}", "url": href,
                     "days_ago": days})
    return jobs


def parse_message(msg):
    """Recibe un email.message.EmailMessage y devuelve (fuente, [ofertas])."""
    sender = (msg.get("From") or "").lower()
    source = next((name for dom, name in SENDERS.items() if dom in sender), None)
    if not source:
        return None, []
    body = msg.get_body(preferencelist=("html",))
    if body is None:
        return source, []
    toks = tokens(body.get_content())
    subject = str(msg.get("Subject") or "")
    if source == "LinkedIn":
        jobs = parse_linkedin(toks)
    elif source == "Indeed":
        jobs = parse_indeed(toks, subject)
    elif source == "Bumeran":
        jobs = parse_cards(toks, "bumeran")
    else:
        jobs = parse_cards(toks, "computrabajo")
    try:
        date = parsedate_to_datetime(msg.get("Date"))
    except Exception:
        date = dt.datetime.now(dt.timezone.utc)
    for j in jobs:
        d = j.pop("days_ago", None)
        j["date"] = date - dt.timedelta(days=d) if d is not None else date
    return source, jobs


def fetch_from_gmail(days=3, folder="INBOX"):
    """Descarga en modo solo lectura las alertas de los últimos `days` días."""
    user, pwd = os.environ.get("GMAIL_USER"), os.environ.get("GMAIL_APP_PASSWORD")
    if not (user and pwd):
        raise RuntimeError("faltan GMAIL_USER y GMAIL_APP_PASSWORD")
    froms = " OR ".join(SENDERS)
    query = f"from:({froms}) newer_than:{days}d"
    msgs = []
    with imaplib.IMAP4_SSL("imap.gmail.com") as im:
        im.login(user, pwd)
        im.select(folder, readonly=True)  # no marca nada como leído
        typ, data = im.search(None, "X-GM-RAW", f'"{query}"')
        for num in (data[0].split() if typ == "OK" else []):
            typ, parts = im.fetch(num, "(BODY.PEEK[])")
            if typ == "OK" and parts and isinstance(parts[0], tuple):
                msgs.append(email.message_from_bytes(parts[0][1], policy=email.policy.default))
    return msgs


def load_eml_dir(path):
    """Para probar sin Gmail: lee archivos .eml guardados en una carpeta."""
    return [email.message_from_bytes(p.read_bytes(), policy=email.policy.default)
            for p in sorted(Path(path).glob("*.eml"))]
