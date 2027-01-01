#!/usr/bin/env python3
"""URBANNER – sledovanie konkurencie bez AI.

Pre každého konkurenta z competitors.json:
  * web: titulok, popis a nadpisy úvodnej stránky (zmeny), nové podstránky zo sitemapy,
    najnovšie články z RSS,
  * Google Ads Transparency Center: či inzeruje v danej krajine, odhad počtu reklám,
    formáty, ako dlho reklamy bežia, najdlhšie bežiace reklamy.
Výsledok: data/competitors.json. Stav pre porovnanie: state/comp_seen.json.
"""
import json, re, hashlib, html, gzip, io
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse
import concurrent.futures as cf
import requests

from fetch import discover_feed, load, save, text  # rovnaké pomocné funkcie ako pri čítačke

NOW = datetime.now(timezone.utc)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
REGION = {"SK": 2703, "CZ": 2203}
FORMAT = {1: "obrázok", 2: "text", 3: "video"}
MAX_SITEMAP_URLS = 5000
HIST = 30


def sess():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "sk,cs;q=0.9,en;q=0.8"})
    return s


def domain_of(u):
    try:
        return urlparse(u if "//" in u else "https://" + u).netloc.lower().replace("www.", "")
    except Exception:
        return ""


def meta(html_text, name):
    m = re.search(r'<meta[^>]+(?:name|property)=["\']%s["\'][^>]*content=["\']([^"\']*)' % re.escape(name), html_text, re.I)
    if not m:
        m = re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:name|property)=["\']%s["\']' % re.escape(name), html_text, re.I)
    return text(m.group(1), 300) if m else ""


def homepage(s, url):
    r = s.get(url, timeout=25)
    r.raise_for_status()
    t = r.text
    title = text((re.search(r"<title[^>]*>(.*?)</title>", t, re.I | re.S) or [None, ""])[1], 200)
    h1 = [text(x, 150) for x in re.findall(r"<h1[^>]*>(.*?)</h1>", t, re.I | re.S)][:3]
    h2 = [text(x, 120) for x in re.findall(r"<h2[^>]*>(.*?)</h2>", t, re.I | re.S)][:8]
    body = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", t, flags=re.I | re.S)
    vis = text(body, 20000)
    return r.url, t, {
        "title": title,
        "desc": meta(t, "description") or meta(t, "og:description"),
        "h1": " | ".join(x for x in h1 if x),
        "h2": " | ".join(x for x in h2 if x),
        "hash": hashlib.md5(vis.encode()).hexdigest()[:12],
    }


def sitemap_urls(s, base):
    cands = []
    try:
        rb = s.get(urljoin(base, "/robots.txt"), timeout=15)
        cands += re.findall(r"(?im)^sitemap:\s*(\S+)", rb.text)
    except Exception:
        pass
    cands += [urljoin(base, p) for p in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")]
    urls, done, queue = set(), set(), list(dict.fromkeys(cands))
    while queue and len(done) < 15 and len(urls) < MAX_SITEMAP_URLS:
        sm = queue.pop(0)
        if sm in done:
            continue
        done.add(sm)
        try:
            r = s.get(sm, timeout=20)
            if r.status_code != 200:
                continue
            data = r.content
            if sm.endswith(".gz"):
                data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
            x = data.decode("utf-8", "replace")
        except Exception:
            continue
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", x)
        if "<sitemapindex" in x:
            subs = [html.unescape(l) for l in locs]
            # najprv podstránky / články / produkty, obrázkové mapy preskoč
            subs.sort(key=lambda u: (("image" in u) or ("media" in u), u))
            queue += subs[:12]
        else:
            for l in locs:
                urls.add(html.unescape(l).strip())
                if len(urls) >= MAX_SITEMAP_URLS:
                    break
    return urls


def google_ads(s, dom, region):
    rid = REGION.get(region, 2703)
    s.get("https://adstransparency.google.com/?region=" + region, timeout=30)
    H = {"content-type": "application/x-www-form-urlencoded", "origin": "https://adstransparency.google.com",
         "referer": "https://adstransparency.google.com/"}
    body = {"2": 100, "3": {"8": [rid], "12": {"1": dom, "2": True}}, "7": {"1": 1}}
    r = s.post("https://adstransparency.google.com/anji/_/rpc/SearchService/SearchCreatives?authuser=0",
               data={"f.req": json.dumps(body)}, headers=H, timeout=30)
    r.raise_for_status()
    d = r.json() or {}
    cr = d.get("1", [])
    out = {"region": region, "lo": int(d.get("4") or 0) if cr else 0, "hi": int(d.get("5") or 0) if cr else 0,
           "sample": len(cr), "formats": {}, "advertisers": [], "active7": 0, "longest": [], "newest": [],
           "link": f"https://adstransparency.google.com/?region={region}&domain={dom}"}
    if not cr:
        return out
    adv = {}
    items = []
    for c in cr:
        f = FORMAT.get(c.get("4"), str(c.get("4")))
        out["formats"][f] = out["formats"].get(f, 0) + 1
        adv[c.get("12", "")] = c.get("1", "")
        first = int((c.get("6") or {}).get("1") or 0)
        last = int((c.get("7") or {}).get("1") or 0)
        if last and (NOW.timestamp() - last) < 7 * 86400:
            out["active7"] += 1
        img = ""
        m = re.search(r'src=\\?"(https://[^"\\]+)', json.dumps(c.get("3", {})))
        if m:
            img = m.group(1)
        items.append({
            "format": f, "days": int(c.get("13") or 0),
            "first": datetime.fromtimestamp(first, timezone.utc).date().isoformat() if first else "",
            "last": datetime.fromtimestamp(last, timezone.utc).date().isoformat() if last else "",
            "img": img,
            "url": f"https://adstransparency.google.com/advertiser/{c.get('1','')}/creative/{c.get('2','')}?region={region}",
        })
    out["advertisers"] = [{"name": k, "id": v, "url": f"https://adstransparency.google.com/advertiser/{v}?region={region}"} for k, v in adv.items() if k]
    out["longest"] = sorted(items, key=lambda i: -i["days"])[:6]
    out["newest"] = sorted(items, key=lambda i: i["first"], reverse=True)[:6]
    return out


def check(comp, region, prev):
    s = sess()
    res = {"at": NOW.isoformat(timespec="seconds"), "web": {}, "google": {}}
    st = {"home": prev.get("home", {}), "urls": set(prev.get("urls", [])), "hist": prev.get("hist", [])}
    web = comp.get("web", "").strip()
    dom = domain_of(web)
    if web:
        url = web if web.startswith("http") else "https://" + web
        try:
            final, page, h = homepage(s, url)
            old = st["home"]
            changes = []
            if old:
                for k, lab in (("title", "titulok"), ("desc", "popis"), ("h1", "hlavný nadpis"), ("h2", "podnadpisy")):
                    if h.get(k) != old.get(k):
                        changes.append({"what": lab, "old": old.get(k, ""), "new": h.get(k, ""), "at": NOW.date().isoformat()})
                if h["hash"] != old.get("hash") and not changes:
                    changes.append({"what": "obsah úvodnej stránky", "old": "", "new": "zmenil sa text na úvodnej stránke", "at": NOW.date().isoformat()})
            st["home"] = h
            urls = sitemap_urls(s, final)
            first = not prev.get("urls")
            new_urls = sorted(urls - st["urls"]) if not first else []
            st["urls"] = urls if urls else st["urls"]
            feed, posts = None, None
            try:
                feed, posts = discover_feed(final, page)
            except Exception:
                pass
            if changes or new_urls:
                st["hist"] = (st["hist"] + changes + ([{"what": "nové podstránky", "old": "", "new": f"{len(new_urls)} nových", "at": NOW.date().isoformat(), "urls": new_urls[:30]}] if new_urls else []))[-HIST:]
            res["web"] = {"url": final, **{k: h[k] for k in ("title", "desc", "h1", "h2")}, "pages": len(st["urls"]),
                          "newPages": new_urls[:30], "newCount": len(new_urls), "changes": changes,
                          "posts": (posts or [])[:5], "feed": feed or "", "first": first}
        except requests.HTTPError as e:
            res["web"] = {"err": f"Web vrátil chybu {e.response.status_code if e.response is not None else '?'}."}
        except Exception as e:
            res["web"] = {"err": "Web sa nepodarilo načítať (" + type(e).__name__ + ")."}
    if dom:
        try:
            res["google"] = google_ads(s, dom, region)
        except Exception as e:
            res["google"] = {"err": "Google Ads Transparency sa nepodarilo načítať (" + type(e).__name__ + ")."}
    res["hist"] = st["hist"]
    return res, {"home": st["home"], "urls": sorted(st["urls"])[:MAX_SITEMAP_URLS], "hist": st["hist"]}


def main():
    clients = load("competitors.json", [])
    seen = load("state/comp_seen.json", {})
    out = {"updated": NOW.isoformat(timespec="seconds"), "clients": {}}
    jobs = []
    for cl in clients:
        region = (cl.get("region") or "SK").upper()
        out["clients"][cl["cid"]] = {"region": region, "items": {}}
        for comp in cl.get("items", []):
            key = cl["cid"] + "/" + comp["id"]
            jobs.append((cl["cid"], comp, region, key))
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(check, comp, region, seen.get(key, {})): (cid, comp, key) for cid, comp, region, key in jobs}
        for fu in cf.as_completed(futs):
            cid, comp, key = futs[fu]
            try:
                res, st = fu.result()
            except Exception as e:
                res, st = {"at": NOW.isoformat(timespec="seconds"), "err": "Chyba skriptu."}, seen.get(key, {})
            res["name"] = comp.get("name", "")
            out["clients"][cid]["items"][comp["id"]] = res
            seen[key] = st
    save("data/competitors.json", out)
    save("state/comp_seen.json", seen)
    print(f"Konkurentov: {len(jobs)}")


if __name__ == "__main__":
    main()
