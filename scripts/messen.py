#!/usr/bin/env python3
"""Liest die Messen in St. Dionysius Thülen aus den Pastoralbriefen
des Pastoralen Raums Brilon und schreibt sie nach messen.json.

Läuft täglich über GitHub Actions (.github/workflows/messen.yml).
Benötigt pdftotext (poppler-utils).
"""
import json, re, subprocess, sys, tempfile, urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = "https://www.pastoralverbund-brilon.de"
SEITEN = [BASE + "/gottesdienste/", BASE + "/gottesdienste/pastoralbrief-2-2/"]
KIRCHE = "St. Dionysius"          # gibt es im Pastoralen Raum nur in Thülen
TZ = ZoneInfo("Europe/Berlin")
ZIEL = Path(__file__).resolve().parent.parent / "messen.json"

DATUM = re.compile(r"^\s*(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag),\s*(\d{2})\.(\d{2})\.(\d{4})")
ZEILE = re.compile(r"^\s*(\d{1,2})[.:](\d{2})\s+" + re.escape(KIRCHE) + r"\s{2,}(\S.*?)\s*$")
TABELLE = re.compile(r"^\s*(\d{2})\.(\d{2})\.(\d{4})\s+(\d{1,2})[.:](\d{2})\s+" + re.escape(KIRCHE) + r"\s{2,}(\S.*?)\s*$")
MESSE = re.compile(r"messe|hochamt|eucharistie", re.I)
KEINE = re.compile(r"\bkeine\b|entfällt|fällt aus", re.I)


def holen(url):
    req = urllib.request.Request(url, headers={"User-Agent": "dashboard-messen/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def pdf_links():
    links = set()
    for s in SEITEN:
        try:
            html = holen(s).decode("utf-8", "replace")
        except Exception as e:
            print("Seite nicht erreichbar:", s, e, file=sys.stderr)
            continue
        links |= set(re.findall(r'https://www\.pastoralverbund-brilon\.de/wp-content/uploads/[^"\']*Pastoralbrief[^"\']*\.pdf', html))
    # Neueste zuerst (Upload-Ordner JJJJ/MM im Pfad)
    def key(u):
        m = re.search(r"/uploads/sites/\d+/(\d{4})/(\d{2})/", u)
        return (m.group(1), m.group(2), u) if m else ("0", "0", u)
    return sorted(links, key=key, reverse=True)[:3]


def termine(text):
    tag = None
    for zeile in text.splitlines():
        m = TABELLE.match(zeile)
        if m:
            d, mo, y, h, mi, t = m.groups()
            yield datetime(int(y), int(mo), int(d), int(h), int(mi)), t
            continue
        m = DATUM.match(zeile)
        if m:
            d, mo, y = map(int, m.groups())
            tag = (y, mo, d)
            continue
        m = ZEILE.match(zeile)
        if m and tag:
            h, mi, t = m.groups()
            yield datetime(*tag, int(h), int(mi)), t


def main():
    jetzt = datetime.now(TZ).replace(tzinfo=None)
    links = pdf_links()
    if not links:
        sys.exit("Keine Pastoralbriefe gefunden – messen.json bleibt unverändert.")
    alle, abgesagt, quellen = {}, set(), []
    for url in links:
        try:
            pdf = holen(url)
        except Exception as e:
            print("PDF nicht erreichbar:", url, e, file=sys.stderr)
            continue
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(pdf); f.flush()
            text = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True, check=True).stdout
        quellen.append(url)
        for zeit, titel in termine(text):
            titel = re.sub(r"\s+", " ", titel).strip(" ,")
            if KEINE.search(titel):
                abgesagt.add(zeit)
            elif MESSE.search(titel):
                alle.setdefault(zeit, titel)
    messen = [
        {"zeit": z.strftime("%Y-%m-%dT%H:%M"), "titel": t, "kirche": KIRCHE}
        for z, t in sorted(alle.items())
        if z not in abgesagt and (jetzt - z).total_seconds() < 2 * 3600
    ]
    daten = {"quelle": quellen, "messen": messen}
    alt = None
    if ZIEL.exists():
        try:
            alt = json.loads(ZIEL.read_text())
        except Exception:
            pass
    if alt and alt.get("messen") == messen and alt.get("quelle") == quellen:
        print("Keine Änderung.")
        return
    daten["stand"] = datetime.now(TZ).strftime("%Y-%m-%dT%H:%M")
    ZIEL.write_text(json.dumps(daten, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(messen)} Messen gespeichert:", *[m["zeit"] + " " + m["titel"] for m in messen[:8]], sep="\n  ")


if __name__ == "__main__":
    main()
