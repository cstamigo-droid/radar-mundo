# -*- coding: utf-8 -*-
"""radar_mundo.py — colector de acontecer mundial, sin claves de API.

Reúne titulares de medios internacionales por RSS, los agrupa por historia
(no por titular) y ordena por CORROBORACIÓN: cuántos medios *distintos*
cubren lo mismo.

Por qué así:

  · Sin claves. Sólo la biblioteca estándar. Se puede correr en cualquier
    máquina sin registrarse en ningún servicio.

  · Una fuente caída no tumba la corrida. Cada feed se trae por separado y
    si falla se reporta y se sigue: el resultado dice explícitamente cuántas
    fuentes respondieron, para que un barrido a medias no se confunda con
    uno completo.

  · Se agrupa por historia. Diez medios cubriendo lo mismo son UNA noticia
    con diez respaldos, no diez noticias. La deduplicación compara las
    palabras significativas del titular, no el texto exacto.

  · Se ordena por cuántos medios distintos la cubren, no por keywords. Es la
    señal más honesta que se puede calcular sin opinar del contenido.
"""
import argparse
import concurrent.futures
import html
import json
import re
import sys
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

TIMEOUT = 12
_UA = {"User-Agent": "Mozilla/5.0 (compatible; radar-mundo/1.0)"}
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)

# Fuentes por categoría. Todas RSS públicos y sin clave.
FUENTES = {
    "mundo": [
        ("https://feeds.bbci.co.uk/mundo/rss.xml", "BBC Mundo"),
        ("https://www.france24.com/es/rss", "France 24"),
        ("https://feeds.bbci.co.uk/news/world/rss.xml", "BBC World"),
        ("https://www.aljazeera.com/xml/rss/all.xml", "Al Jazeera"),
    ],
    "economia": [
        ("https://feeds.bbci.co.uk/news/business/rss.xml", "BBC Business"),
        ("https://www.france24.com/es/economía/rss", "France 24 Economía"),
    ],
    "tecnologia": [
        ("https://feeds.bbci.co.uk/news/technology/rss.xml", "BBC Tech"),
        ("https://feeds.arstechnica.com/arstechnica/index", "Ars Technica"),
    ],
    "ciencia": [
        ("https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "BBC Ciencia"),
    ],
}

_STOP = {
    "para", "como", "este", "esta", "esto", "sobre", "entre", "desde", "hasta",
    "porque", "cuando", "donde", "tras", "ante", "según", "segun", "más", "mas",
    "pero", "sus", "con", "por", "los", "las", "del", "una", "uno", "que", "the",
    "and", "for", "with", "from", "after", "over", "into", "says", "will", "his",
    "her", "their", "its", "new", "top", "how", "why", "what",
}


# ─────────────────────────── recolección ───────────────────────────

def _limpia(raw):
    m = _CDATA.search(raw)
    if m:
        raw = m.group(1)
    return html.unescape(re.sub("<.*?>", "", raw)).strip()


def leer_feed(url, fuente, n=10, abrir=None):
    """Un feed RSS/Atom → [{titulo, fuente, link}].

    Devuelve [] si la fuente falla: una caída no puede tumbar la corrida.
    `abrir` se inyecta en las pruebas para no depender de la red.
    """
    try:
        if abrir is not None:
            data = abrir(url)
        else:
            req = urllib.request.Request(url, headers=_UA)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                data = r.read().decode("utf-8", "ignore")
    except Exception:
        return []

    bloques = re.findall(r"<item[ >](.*?)</item>", data, re.S) or \
              re.findall(r"<entry[ >](.*?)</entry>", data, re.S)

    out = []
    for it in bloques[:n]:
        t = re.search(r"<title[^>]*>(.*?)</title>", it, re.S)
        if not t:
            continue
        titulo = _limpia(t.group(1))
        lnk = re.search(r"<link>(.*?)</link>", it, re.S)
        link = _limpia(lnk.group(1)) if lnk else ""
        if not link:
            la = re.search(r'<link[^>]*href="([^"]+)"', it)
            link = la.group(1) if la else ""
        if titulo:
            out.append({"titulo": titulo, "fuente": fuente, "link": link})
    return out


def recolectar(feeds, n_por_feed=10, abrir=None):
    """Trae varios feeds en paralelo.

    Devuelve `(items, fuentes_ok, fuentes_totales)`. Los dos últimos existen
    para que quien lea el resultado sepa si el barrido fue completo: cero
    noticias porque no pasó nada y cero porque se cayó la red se ven igual,
    y no son lo mismo.
    """
    items, ok = [], 0
    if not feeds:
        return [], 0, 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(feeds))) as ex:
        futs = [ex.submit(leer_feed, u, f, n_por_feed, abrir) for u, f in feeds]
        for fut in concurrent.futures.as_completed(futs):
            try:
                r = fut.result() or []
            except Exception:
                continue
            if r:
                ok += 1
                items.extend(r)
    return items, ok, len(feeds)


# ─────────────────────────── agrupación ───────────────────────────

def outlet(fuente):
    """El MEDIO detrás de un feed. 'BBC Mundo', 'BBC Tech' y 'BBC Business'
    son secciones del mismo diario: contarlas como tres corroboraciones sería
    inflar la señal justamente con lo que este colector dice evitar."""
    return (fuente or "").strip().split()[0].lower() if fuente else ""


def palabras_clave(titulo):
    return {w for w in re.sub(r"[^\w\sáéíóúñü]", " ", titulo.lower()).split()
            if len(w) > 3 and w not in _STOP}


def agrupar(items, umbral=0.45):
    """Agrupa titulares que cuentan la MISMA historia.

    Dos titulares son la misma historia si comparten una fracción de sus
    palabras significativas mayor a `umbral` (índice de Jaccard). Cada grupo
    guarda cuántos MEDIOS DISTINTOS lo cubren — no cuántos titulares, porque
    una misma agencia replicada diez veces no es corroboración.
    """
    grupos = []
    for it in items:
        claves = palabras_clave(it["titulo"])
        if not claves:
            continue
        destino = None
        for g in grupos:
            union = claves | g["claves"]
            if union and len(claves & g["claves"]) / len(union) >= umbral:
                destino = g
                break
        if destino is None:
            grupos.append({"titulo": it["titulo"], "claves": claves, "items": [it]})
        else:
            destino["items"].append(it)
            destino["claves"] |= claves

    salida = []
    for g in grupos:
        medios = sorted({i["fuente"] for i in g["items"]})
        outlets = sorted({outlet(i["fuente"]) for i in g["items"] if i["fuente"]})
        salida.append({
            "titular": g["titulo"],
            "medios": medios,
            "outlets": outlets,
            "corroboracion": len(outlets),
            "enlaces": [i["link"] for i in g["items"] if i["link"]][:3],
        })
    return sorted(salida, key=lambda x: (-x["corroboracion"], x["titular"]))


def barrer(categorias=None, n_por_feed=10, abrir=None):
    """Barrido completo. Devuelve un informe con su propia trazabilidad."""
    cats = categorias or list(FUENTES)
    feeds, faltantes = [], []
    for c in cats:
        if c in FUENTES:
            feeds.extend(FUENTES[c])
        else:
            faltantes.append(c)

    items, ok, total = recolectar(feeds, n_por_feed, abrir)
    return {
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "categorias": cats,
        "categorias_desconocidas": faltantes,
        "fuentes_ok": ok,
        "fuentes_totales": total,
        "barrido_completo": ok == total and total > 0,
        "titulares_crudos": len(items),
        "historias": agrupar(items),
    }


# ─────────────────────────── salida ───────────────────────────

def render(informe, top=12):
    L = []
    L.append("RADAR MUNDO — %s UTC" % informe["generado"].replace("T", " ")[:16])
    L.append("=" * 62)
    if not informe["barrido_completo"]:
        L.append("!! BARRIDO INCOMPLETO: respondieron %d de %d fuentes."
                 % (informe["fuentes_ok"], informe["fuentes_totales"]))
        L.append("   Lo que sigue es parcial. No es que no haya pasado nada.")
    else:
        L.append("%d fuentes, %d titulares, %d historias."
                 % (informe["fuentes_totales"], informe["titulares_crudos"],
                    len(informe["historias"])))
    if informe["categorias_desconocidas"]:
        L.append("   categorías desconocidas, ignoradas: %s"
                 % ", ".join(informe["categorias_desconocidas"]))
    L.append("")
    for i, h in enumerate(informe["historias"][:top], 1):
        marca = "***" if h["corroboracion"] >= 3 else ("** " if h["corroboracion"] == 2 else "   ")
        L.append("%s %2d. %s" % (marca, i, h["titular"]))
        detalle = ", ".join(h["medios"])
        if len(h["medios"]) != h["corroboracion"]:
            detalle += "  (= %d medio real)" % h["corroboracion"]
        L.append("        %d medio(s) distinto(s): %s" % (h["corroboracion"], detalle))
        if h["enlaces"]:
            L.append("        %s" % h["enlaces"][0])
        L.append("")
    if not informe["historias"]:
        L.append("Sin historias. Revisá si las fuentes respondieron (arriba).")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Colector de acontecer mundial, sin claves de API.")
    ap.add_argument("--categorias", nargs="*", default=None,
                    help="mundo economia tecnologia ciencia (por defecto: todas)")
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--json", action="store_true", help="salida JSON en vez de texto")
    a = ap.parse_args(argv)

    inf = barrer(a.categorias, abrir=None)
    if a.json:
        inf_ser = dict(inf)
        print(json.dumps(inf_ser, ensure_ascii=False, indent=2))
    else:
        print(render(inf, a.top))
    # exit code que SIGNIFICA algo: 0 completo, 2 parcial, 1 nada
    if not inf["historias"]:
        return 1
    return 0 if inf["barrido_completo"] else 2


if __name__ == "__main__":
    sys.exit(main())
