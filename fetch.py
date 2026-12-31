#!/usr/bin/env python3
"""URBANNER čítačka – zber nových článkov bez AI.

Prejde všetky zdroje zo sources.json (RSS/Atom, inak zoznam odkazov na stránke),
porovná ich s tým, čo už videl (state/seen.json), a nové články pridá do
data/new_items.json. Stav zdrojov zapíše do data/status.json.
Claude potom spracuje iba nové články.
"""
import json, re, sys, time, hashlib, html
import concurrent.futures as cf
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse, urlunparse, parse_qsl, urlencode

import requests
import feedparser

UA = "Mozilla/5.0 (compatible; UrbannerReader/1.0; +https://urbanner.online)"
TIMEOUT = 25
KEEP_DAYS = 21          # ako dlho držať položky v new_items.json
MAX_AGE_DAYS = 14       # staršie články nepridávať
FIRST_RUN_LIMIT = 5     # pri prvom behu zdroja najviac toľko položiek
SEEN_CAP = 400          # koľko videných odkazov si pamätať na zdroj
NOW = datetime.now(timezone.utc)

S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "sk,cs;q=0.9,en;q=0.8"})


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def clean_url(u):
    """Odstráni utm_* a fragment, zjednotí koncovú lomku."""
    try:
        p = urlparse(u.strip())
        q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "fbclid", "gclid"))]
        p = p._replace(query=urlencode(q), fragment="")
        s = urlunparse(p)
        return s[:-1] if s.endswith("/") and p.path not in ("", "/") else s
    except Exception:
        return u


def item_id(u):
    s = re.sub(r"^https?://(www\.)?", "", u.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:100]


def iso_date(entry):
    for k in ("published_parsed", "updated_parsed", "created_parsed"):
        t = entry.get(k)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    for k in ("published", "updated"):
        v = entry.get(k)
        if v:
            try:
                return parsedate_to_datetime(v).astimezone(timezone.utc)
            except Exception:
                pass
    return None


def text(s, n=400):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(re.sub(r"\s+", " ", s)).strip()
    return s[:n]


def get(url):
    r = S.get(url, timeout=TIMEOUT, allow_redirects=True)
    r.raise_for_status()
    return r


def parse_feed(url):
    r = get(url)
    f = feedparser.parse(r.content)
    if f.bozo and not f.entries:
        return None
    out = []
    for e in f.entries[:40]:
        link = e.get("link") or ""
        if not link.startswith("http"):
            continue
        d = iso_date(e)
        out.append({
            "title": text(e.get("title"), 300),
            "url": clean_url(link),
            "date": d.date().isoformat() if d else "",
            "desc": text(e.get("summary") or e.get("description")),
        })
    return out


FEED_GUESSES = ["feed/", "rss/", "feed", "rss", "rss.xml", "feed.xml", "atom.xml", "index.xml", "blog/feed/", "?feed=rss2"]


def discover_feed(page_url, html_text):
    cands = []
    for m in re.finditer(r"<link[^>]+>", html_text, re.I):
        tag = m.group(0)
        if re.search(r"type=[\"']application/(rss|atom)\+xml", tag, re.I):
            h = re.search(r"href=[\"']([^\"']+)", tag, re.I)
            if h:
                cands.append(urljoin(page_url, html.unescape(h.group(1))))
    base = page_url if page_url.endswith("/") else page_url + "/"
    cands += [urljoin(base, g) for g in FEED_GUESSES]
    seen = set()
    for c in cands:
        if c in seen or "comments" in c:
            continue
        seen.add(c)
        try:
            items = parse_feed(c)
        except Exception:
            continue
        if items:
            newest = max((i["date"] for i in items if i["date"]), default="")
            if not newest or newest >= (NOW - timedelta(days=365)).date().isoformat():
                return c, items
        if len(seen) > 8:
            break
    return None, None


SKIP_PATH = re.compile(r"/(tag|tags|category|kategoria|kategorie|author|autor|page|strana|search|login|kontakt|contact|about|o-nas|privacy|cookies?|gdpr|terms|careers?|kariera|jobs?)(/|$)", re.I)
SKIP_EXT = re.compile(r"\.(jpg|jpeg|png|gif|svg|webp|pdf|zip|mp4|mp3|css|js)$", re.I)


def parse_page(page_url, html_text):
    """Odkazy na články zo stránky bez RSS (heuristika)."""
    host = urlparse(page_url).netloc.replace("www.", "")
    base_path = urlparse(page_url).path.rstrip("/")
    out, seen = [], set()
    for m in re.finditer(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", html_text, re.I | re.S):
        href, inner = m.group(1), m.group(2)
        u = clean_url(urljoin(page_url, html.unescape(href)))
        p = urlparse(u)
        if not p.scheme.startswith("http") or p.netloc.replace("www.", "") != host:
            continue
        path = p.path.rstrip("/")
        if not path or path == base_path or SKIP_PATH.search(path) or SKIP_EXT.search(path):
            continue
        slug = path.rsplit("/", 1)[-1]
        if len(slug) < 12 or "-" not in slug:
            continue
        t = text(inner, 300)
        if len(t) < 20:
            alt = re.search(r"(?:title|aria-label)=[\"']([^\"']{20,})", m.group(0), re.I)
            t = text(alt.group(1), 300) if alt else ""
        if len(t) < 20 or u in seen:
            continue
        seen.add(u)
        out.append({"title": t, "url": u, "date": "", "desc": ""})
        if len(out) >= 40:
            break
    return out


def check(src, st):
    """Vráti (items, status_dict)."""
    url, feed = src["url"], src.get("feed") or st.get("feed", "")
    status = {"last": NOW.isoformat(timespec="seconds"), "type": "", "feed": feed, "err": ""}
    try:
        items = None
        if feed:
            try:
                items = parse_feed(feed)
            except Exception:
                items = None
        if not items:
            r = get(url)
            ct = r.headers.get("content-type", "")
            if "xml" in ct or "rss" in ct:
                items = parse_feed(url)
                if items:
                    status["feed"] = url
            if not items:
                f2, items = discover_feed(r.url, r.text)
                if items:
                    status["feed"] = f2
            if not items:
                items = parse_page(r.url, r.text)
                status["type"] = "web"
                status["feed"] = ""
        if status["feed"]:
            status["type"] = "rss"
        if not items:
            status["status"] = "err"
            status["err"] = "Na stránke sa nenašli žiadne články."
            return [], status
        status["status"] = "ok"
        dates = [i["date"] for i in items if i["date"]]
        status["lastItem"] = max(dates) if dates else ""
        return items, status
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else "?"
        status["status"] = "err"
        status["err"] = f"Stránka vrátila chybu {code}" + (" (blokuje čítanie)." if code in (401, 403, 429) else ".")
    except requests.Timeout:
        status["status"] = "err"
        status["err"] = "Stránka neodpovedala včas."
    except Exception as e:
        status["status"] = "err"
        status["err"] = "Stránku sa nepodarilo načítať (" + type(e).__name__ + ")."
    return [], status


def main():
    sources = [s for s in load("sources.json", []) if s.get("active", True)]
    seen = load("state/seen.json", {})
    out = load("data/new_items.json", {"items": []})
    status_all = load("data/status.json", {})
    known = {i["id"] for i in out["items"]}
    cutoff = (NOW - timedelta(days=MAX_AGE_DAYS)).date().isoformat()
    added = 0

    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(check, s, seen.get(s["id"], {})): s for s in sources}
        for fu in cf.as_completed(futs):
            s = futs[fu]
            try:
                items, st = fu.result()
            except Exception as e:
                items, st = [], {"status": "err", "err": "Chyba skriptu.", "last": NOW.isoformat(timespec="seconds")}
            prev = seen.get(s["id"], {})
            first = not prev.get("urls")
            urls = list(prev.get("urls", []))
            uset = set(urls)
            fresh = []
            for it in items:
                if it["url"] in uset:
                    continue
                urls.append(it["url"]); uset.add(it["url"])
                if it["date"] and it["date"] < cutoff:
                    continue
                fresh.append(it)
            if first:
                # pri prvom behu len najnovšie: s dátumom v okne, inak prvých pár zo stránky
                fresh = fresh[:FIRST_RUN_LIMIT]
            for it in fresh:
                iid = item_id(it["url"])
                if iid in known:
                    continue
                known.add(iid)
                out["items"].append({**it, "id": iid, "source": s["id"], "sourceName": s["name"],
                                     "folder": s.get("folder", ""), "found": NOW.isoformat(timespec="seconds"),
                                     "first": first})
                added += 1
            seen[s["id"]] = {"urls": urls[-SEEN_CAP:], "feed": st.get("feed", "")}
            status_all[s["id"]] = st

    keep = (NOW - timedelta(days=KEEP_DAYS)).isoformat()
    out["items"] = [i for i in out["items"] if i["found"] >= keep]
    out["items"].sort(key=lambda i: i["found"], reverse=True)
    out["updated"] = NOW.isoformat(timespec="seconds")
    out["sources"] = len(sources)
    out["added_last_run"] = added
    save("data/new_items.json", out)
    save("data/status.json", status_all)
    save("state/seen.json", seen)
    errs = sum(1 for v in status_all.values() if v.get("status") == "err")
    print(f"Zdrojov: {len(sources)}, nových článkov: {added}, nefunkčných zdrojov: {errs}")


if __name__ == "__main__":
    main()
