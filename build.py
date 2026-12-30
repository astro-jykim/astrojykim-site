#!/usr/bin/env python3
"""
Build the website.

    python build.py             ->  _site/            (what GitHub Pages serves)
    python build.py --preview   ->  _preview/index.html  (single-file preview of every page)

Sources
    content/*.md      pages (Markdown with a small YAML header)
    data/*.yml        site settings, highlights, members, publications
    templates/*.html  page layouts
    assets/           css and images

Images
    Write ![caption](research/foo.jpg) in Markdown; the file lives in assets/img/research/foo.jpg.
    A non-empty caption becomes a figure caption. A missing file shows a labelled placeholder,
    so the page never breaks while images are still being added.
    Highlight images need no setting at all: assets/img/highlights/<id>.jpg (or .png/.webp).
"""

from __future__ import annotations

import argparse
import base64
import os
import hashlib
import datetime
import html
import mimetypes
import re
import shutil
import sys
from pathlib import Path

import markdown
import yaml
from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup

ROOT = Path(__file__).resolve().parent
CONTENT, DATA, TEMPLATES, ASSETS = ROOT / "content", ROOT / "data", ROOT / "templates", ROOT / "assets"
IMG = ASSETS / "img"
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg")
STAR = Markup("<sup class=\"corr\" title=\"corresponding author\">★</sup>")   # marks the corresponding author


# --------------------------------------------------------------------------- helpers

def load_yaml(name: str, default=None):
    p = DATA / name
    if not p.exists():
        return default
    return yaml.safe_load(p.read_text(encoding="utf-8")) or default


def split_front(text: str):
    if text.startswith("---\n"):
        _, fm, body = text.split("---\n", 2)
        return yaml.safe_load(fm) or {}, body
    return {}, text


def find_image(name: str | None) -> Path | None:
    """Resolve 'research/foo.jpg' -> assets/img/research/foo.<any ext>, or None."""
    if not name:
        return None
    p = IMG / name
    if p.exists():
        return p
    for ext in IMG_EXT:
        q = p.with_suffix(ext)
        if q.exists():
            return q
    return None


def placeholder_svg(key: str, label: str) -> str:
    """Plain grey box naming the missing file (shown only until the picture is added)."""
    return (f'<span class="ph ph-plain"><svg viewBox="0 0 100 75" aria-hidden="true"></svg>'
            f'<span class="slot">picture missing: {html.escape(label)}</span></span>')


# --------------------------------------------------------------------------- build context

def edge_colour(path) -> str:
    """Average colour of a picture's outer border, so the frame around it looks seamless."""
    try:
        from PIL import Image
        im = Image.open(path).convert("RGB")
        im.thumbnail((200, 200))
        w, h = im.size
        px = [im.getpixel((x, y)) for x in range(w) for y in (0, 1, h - 2, h - 1)] + \
             [im.getpixel((x, y)) for y in range(h) for x in (0, 1, w - 2, w - 1)]
        from collections import Counter
        q = Counter((c[0] // 16, c[1] // 16, c[2] // 16) for c in px).most_common(1)[0][0]
        if min(q) == 15:
            return "#fff"                           # plots on white: exactly white, so no frame shows
        r, g, b = (v * 16 + 8 for v in q)          # the most common border colour
        return f"rgb({r},{g},{b})"
    except Exception:
        return "#10151c"


class Builder:
    def __init__(self, preview: bool):
        self.preview = preview
        self.site = load_yaml("site.yml", {})
        self.env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True,
                               trim_blocks=True, lstrip_blocks=True)
        self.md = markdown.Markdown(extensions=["extra", "sane_lists", "toc"],
                                    extension_configs={"toc": {"permalink": False}})
        self.missing_images: set[str] = set()
        self.used_images: set[str] = set()
        # "/repo" when served at https://user.github.io/repo/ before the domain is connected
        self.base = "" if preview else os.environ.get("SITE_BASEURL", self.site.get("baseurl", "")).rstrip("/")

    # ---- urls
    def href(self, url: str) -> str:
        if self.preview and url.startswith("/"):
            slug = url.strip("/") or "home"
            return "#" + slug.split("#")[0].split("/")[0]
        return self.base + url if url.startswith("/") else url

    def asset(self, rel: str) -> str:
        # ?v=<hash> makes browsers fetch the file again whenever it changes
        f = ASSETS / rel
        v = hashlib.sha1(f.read_bytes()).hexdigest()[:8] if f.exists() else ""
        return f"{self.base}/assets/{rel}" + (f"?v={v}" if v else "")

    def image_src(self, name: str) -> str | None:
        p = find_image(name)
        if not p:
            self.missing_images.add(name)
            return None
        rel = p.relative_to(IMG).as_posix()
        self.used_images.add(rel)
        if self.preview:
            return self._preview_uri(p)
        return f"{self.base}/assets/img/{rel}"

    def _preview_uri(self, p: Path) -> str:
        """Single-file preview: embed a downscaled copy (keeps the file small)."""
        cache = self.__dict__.setdefault("_uri_cache", {})
        if p in cache:
            return cache[p]
        if p.suffix.lower() == ".svg":
            uri = "data:image/svg+xml;base64," + base64.b64encode(p.read_bytes()).decode()
        else:
            try:
                from PIL import Image
                import io
                im = Image.open(p)
                im.thumbnail((1200, 1200))
                if im.mode not in ("RGB", "L"):
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    bg.paste(im, mask=im.convert("RGBA").split()[-1])
                    im = bg
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=72, optimize=True)
                uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
            except Exception:
                mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
                uri = f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
        cache[p] = uri
        return uri

    def figure(self, name: str, caption: str = "", link: bool = False, thumb: bool = False) -> Markup:
        src = self.image_src(name)
        if not src:
            return Markup(placeholder_svg(name, f"assets/img/{name}"))
        img = f'<img src="{src}" alt="{html.escape(caption)}" loading="lazy">'
        if thumb:   # fixed-shape frame: whole figure visible, empty space in the picture's own edge colour
            return Markup(f'<span class="thumb" style="background:{edge_colour(find_image(name))}">{img}</span>')
        return Markup(img)

    def md_inline(self, text: str) -> Markup:
        out = markdown.markdown(text or "")
        out = re.sub(r"^<p>(.*)</p>$", r"\1", out.strip(), flags=re.S)
        return Markup(self.fix_links(out))

    # ---- markdown post-processing
    def fix_links(self, html_text: str) -> str:
        soup = BeautifulSoup(html_text, "html.parser")
        for a in soup.find_all("a", href=True):
            h = a["href"]
            if h.startswith("http"):
                a["target"], a["rel"] = "_blank", "noopener"
            elif h.startswith("/") and not (self.base and h.startswith(self.base + "/")):
                a["href"] = self.href(h)
        return str(soup)

    @staticmethod
    def add_toc(html_body: str, spec) -> str:
        """Quick links to the sections of a long page, placed at the top.
        Front matter:  toc: h2   (or h3; optional "stop: <id>" to ignore headings after that id)."""
        if isinstance(spec, str):
            spec = {"level": spec}
        level, stop = spec.get("level", "h2"), spec.get("stop")
        soup = BeautifulSoup(html_body, "html.parser")
        links = []
        for h in soup.find_all(["h2", "h3", "p"]):
            if stop and h.get("id") == stop:
                break
            if h.name == level and h.get("id"):
                links.append((h["id"], h.get_text(" ", strip=True)))
        if not links:
            return html_body
        nav = soup.new_tag("p", attrs={"class": "chips toc"})
        for hid, text in links:
            a = soup.new_tag("a", href=f"#{hid}")
            a.string = text
            nav.append(a)
        first = soup.find(True)
        if first and "langswitch" in (first.get("class") or []):
            first.insert_after(nav)
        else:
            soup.insert(0, nav)
        return str(soup)

    def render_markdown(self, body: str) -> str:
        self.md.reset()
        raw = self.md.convert(body)
        soup = BeautifulSoup(raw, "html.parser")

        # images -> real file, figure with caption, or placeholder
        for img in soup.find_all("img"):
            name, caption = img.get("src", ""), img.get("alt", "")
            if name.startswith(("http", "/", "data:")):
                continue
            src = self.image_src(name)
            if src:
                new = soup.new_tag("img", src=src, alt=caption, loading="lazy")
                inner = soup.new_tag("a", href=src if not self.preview else "#", target="_blank")
                inner.append(new)
                node = inner
            else:
                node = BeautifulSoup(placeholder_svg(name, f"assets/img/{name}"), "html.parser")
            fig = soup.new_tag("figure")
            if img.get("class"):            # {: .wide}, {: .logo} ... carried over to the figure
                fig["class"] = list(img.get("class"))
            fig.append(node)
            if caption:
                fc = soup.new_tag("figcaption")
                fc.string = caption
                fig.append(fc)
            parent = img.parent
            if parent.name == "p" and len([c for c in parent.contents if str(c).strip()]) == 1:
                parent.replace_with(fig)
            else:
                img.replace_with(fig)

        # Wide tables scroll sideways inside their own box on small screens (the page itself never does)
        for table in soup.find_all("table"):
            if table.parent and "table-wrap" not in (table.parent.get("class") or []):
                table.wrap(soup.new_tag("div", attrs={"class": "table-wrap"}))

        # CV rows:  "- 2024-2026 | text"  ->  two columns (works for tight and loose lists)
        for li in soup.find_all("li"):
            target = li.find("p", recursive=False) or li
            first = next((c for c in target.contents if not (isinstance(c, str) and not c.strip())), None)
            if not (isinstance(first, str) and " | " in first):
                continue
            when, rest = first.split(" | ", 1)
            labelled = not re.search(r"\d", when)      # "Science cases | ..." -> label above the text
            if len(when.strip()) > (80 if labelled else 24):
                continue
            first.replace_with(rest.lstrip())
            span_t = soup.new_tag("span")
            for c in list(target.contents):
                span_t.append(c.extract())
            span_w = soup.new_tag("span", attrs={"class": "label" if labelled else "when"})
            span_w.string = when.strip()
            li.clear()
            li["class"] = li.get("class", []) + ["labelled" if labelled else "row"]
            li.append(span_w)
            li.append(span_t)

        # <!-- highlights: id1, id2 -->  ->  a row of highlight cards
        from bs4 import Comment
        for c in soup.find_all(string=lambda t: isinstance(t, Comment) and t.strip().startswith("highlights:")):
            ids = [i.strip() for i in c.strip()[len("highlights:"):].split(",") if i.strip()]
            cards, _ = self.highlight_cards(only=ids)
            html_cards = self.env.get_template("_results.html").render(cards=cards, md_inline=self.md_inline)
            wrap = (f'<details class="topic papers"><summary>Selected papers <span class="n">{len(cards)}</span></summary>'
                    f'<div class="related">{html_cards}</div></details>')
            c.replace_with(BeautifulSoup(wrap, "html.parser"))

        # <!-- summary-figure -->  ->  the research summary (templates/_summary.html), laid out for each screen size
        for c in soup.find_all(string=lambda t: isinstance(t, Comment) and t.strip() == "summary-figure"):
            c.replace_with(BeautifulSoup(self.env.get_template("_summary.html").render(href=self.href), "html.parser"))

        # <!-- projects -->  ->  project / facility cards from data/projects.yml
        for c in soup.find_all(string=lambda t: isinstance(t, Comment) and t.strip() == "projects"):
            projects = []
            for p in load_yaml("projects.yml", []) or []:
                imgs = p.get("image") or [f"projects/{p['id']}.jpg"]
                imgs = [imgs] if isinstance(imgs, str) else imgs
                name = next((i for i in imgs if find_image(i)), imgs[0])
                projects.append({**p, "figure": self.figure(name, p.get("name", ""), thumb=True)})
            html_p = self.env.get_template("_projects.html").render(projects=projects)
            c.replace_with(BeautifulSoup(f'<details class="topic"><summary>Facility details <span class="n">{len(projects)}</span></summary>{html_p}</details>', "html.parser"))

        return self.fix_links(str(soup))

    # ---- pages
    def pages(self):
        pages = []
        for path in sorted(CONTENT.glob("*.md")):
            fm, body = split_front(path.read_text(encoding="utf-8"))
            slug = path.stem
            fm.setdefault("title", slug.replace("-", " ").title())
            fm["slug"] = slug
            fm["url"] = "/" if slug == "home" else f"/{slug}/"
            pages.append((fm, body))
        for slug, layout, title in [("highlights", "highlights", "Highlights"), ("members", "members", "Members")]:
            if not (CONTENT / f"{slug}.md").exists():
                pages.append(({"slug": slug, "url": f"/{slug}/", "title": title, "layout": layout}, ""))
        return pages

    def highlight_cards(self, limit=None, only=None):
        items = load_yaml("highlights.yml", []) or []
        if only:
            by_id = {h["id"]: h for h in items}
            items = [by_id[i] for i in only if i in by_id]
        cards = []
        for h in items[:limit] if limit else items:
            name = h.get("image") or f"highlights/{h['id']}.jpg"
            cards.append({**h, "figure": self.figure(name, h.get("title", ""), thumb=True)})
        return cards, len(items)

    def pubs_by_year(self):
        pubs = load_yaml("publications.yml", []) or []
        years = {}
        for p in pubs:
            authors = p.get("authors") or []
            short = (authors[0].split(",")[0] + (" et al." if len(authors) > 1 else "")) if authors else ""
            title = html.escape(p.get("title") or "")
            title = re.sub(r"&lt;(/?)(sup|sub|i|b)&gt;", r"<\1\2>", title, flags=re.I)   # keep ADS super/subscripts
            years.setdefault(p.get("year"), []).append({**p, "authors_short": short, "title_html": Markup(title)})
        # RNAAS notes: first in their year, with a label; not in publications.yml, so not in the metrics
        for n in reversed(load_yaml("research-notes.yml", []) or []):
            journal = ", ".join(str(n[k]) for k in ("journal", "volume") if n.get(k))
            years.setdefault(n.get("year"), []).insert(0, {
                **n, "authors_short": n.get("authors") or "", "journal": journal, "note": True,
                "title_html": Markup.escape(n.get("title") or "")})
        return sorted(years.items(), key=lambda kv: -(kv[0] or 0))

    @staticmethod
    def starred_authors(s):
        """All authors of a submitted.yml entry, with a star on the corresponding author."""
        corr = s.get("corresponding") or ("Jae-Young Kim" if s.get("role") == "corresponding author" else "")
        names = [x.strip() for x in str(s.get("authors") or "").split(",") if x.strip()]
        return Markup(", ").join(Markup.escape(nm) + (STAR if nm == corr else "") for nm in names)

    def led_papers(self):
        """First-author papers and papers led by group members with JY Kim as (corresponding) co-author."""
        pubs = load_yaml("publications.yml", []) or []
        cfg = load_yaml("publications-led.yml", {}) or {}
        inc, exc = set(cfg.get("include") or []), set(cfg.get("exclude") or [])
        # "status: published" in submitted.yml: listed from there until ADS has the paper (same DOI)
        published = {str(s["doi"]).lower(): s for s in load_yaml("submitted.yml", []) or []
                     if s.get("status") == "published" and s.get("doi")}
        in_ads = {str(p.get("doi") or "").lower(): p.get("bibcode") for p in pubs}
        inc |= {in_ads[d] for d in published if d in in_ads}

        def is_me(name):
            n = (name or "").lower()
            return n.startswith("kim, j") and ("young" in n or "j.-y" in n or "j. -y" in n or "j.y" in n)

        # group members as (surname, full given name, initials): "Seung-Yeon Lee" -> ("lee", "seungyeon", "sy")
        keys = set()
        for g in (load_yaml("members.yml", {}) or {}).get("groups", []):
            for person in g.get("people", []):
                name = person.get("name", "")
                parts = name.split()
                if len(parts) < 2 or name == "Jae-Young Kim":
                    continue
                given = " ".join(parts[:-1]).lower()
                chunks = [c for c in re.split(r"[-\s.]+", given) if c]
                keys.add((parts[-1].lower(), "".join(chunks), "".join(c[0] for c in chunks)))

        def by_member(name):
            if "," not in (name or ""):
                return False
            last, given = [x.strip().lower() for x in name.split(",", 1)]
            chunks = [c for c in re.split(r"[-\s.]+", given) if c]
            full, ini = "".join(chunks), "".join(c[0] for c in chunks)
            return any(last == l and (full == f or (len(ini) >= 2 and ini == i)) for l, f, i in keys)

        led = []
        for p in pubs:
            a = p.get("authors") or []
            bib = p.get("bibcode")
            if bib in exc:
                continue
            n = p.get("n_authors") or len(a)
            if a and is_me(a[0]):
                role = "first author"
            elif (n == 2 and len(a) > 1 and is_me(a[1])) or bib in inc:
                role = "corresponding author"
            else:
                continue
            t = html.escape(p.get("title") or "")
            names = [x.split(",")[0] for x in a]
            short = " & ".join(names) if n == 2 else (names[0] + (" et al." if n > 1 else "")) if names else ""
            if role == "corresponding author" and names and len(names) == n <= 3:
                # all names, with a star on the corresponding author: "Ryu & Kim★"
                marked = [Markup.escape(nm) + (STAR if is_me(full) else "") for nm, full in zip(names, a)]
                short = marked[0] if n == 1 else Markup(", ").join(marked[:-1]) + Markup(" & ") + marked[-1]
            listed = published.get(str(p.get("doi") or "").lower())
            if listed:         # keep the full author list and the star after ADS takes over the entry
                short = self.starred_authors(listed)
            led.append({**p, "role": role, "authors_short": short,
                        "title_html": Markup(re.sub(r"&lt;(/?)(sup|sub|i|b)&gt;", r"<\1\2>", t, flags=re.I))})
        waiting = []   # shown in the list, not counted in the metrics (those are ADS only)
        for d, s in published.items():
            if d not in in_ads:
                waiting.append({**s, "authors_short": self.starred_authors(s),
                                "title_html": Markup.escape(s.get("title") or ""),
                                "journal": ", ".join(str(s[k]) for k in ("journal", "volume") if s.get(k))})
        key = lambda p: (-(p.get("year") or 0), p.get("title") or "")
        return {"papers": sorted(led + waiting, key=key),
                "first": sum(1 for p in led if p["role"] == "first author"),
                "corresponding": sum(1 for p in led if p["role"] != "first author")}

    def pub_stats(self):
        """Numbers, two charts and short lists for the top of the Publications page."""
        pubs = load_yaml("publications.yml", []) or []
        if not pubs:
            return None

        def is_me(name: str) -> bool:
            n = (name or "").lower()
            return n.startswith("kim, j") and ("young" in n or "j.-y" in n or "j. -y" in n or "j.y" in n)

        led_bibs = {p.get("bibcode") for p in self.led_papers()["papers"]}

        def kind(p):
            a = p.get("authors") or []
            if p.get("bibcode") in led_bibs:
                return "first"
            return "collab" if (p.get("n_authors") or len(a)) > 50 else "team"

        cites = sorted((p.get("citations") or 0 for p in pubs), reverse=True)
        h = sum(1 for i, c in enumerate(cites, 1) if c >= i)
        i10 = sum(1 for c in cites if c >= 10)
        years = sorted({p["year"] for p in pubs if p.get("year")})
        years = list(range(years[0], years[-1] + 1))
        per = {y: {"first": 0, "team": 0, "collab": 0} for y in years}
        cit_year = {y: 0 for y in years}
        for p in pubs:
            if p.get("year") in per:
                per[p["year"]][kind(p)] += 1
                cit_year[p["year"]] += p.get("citations") or 0

        def chart(values_by_year, stacked, label):
            w, hgt = 1100, 240
            bw = w / len(years)
            top = max((sum(v.values()) if stacked else v) for v in values_by_year.values()) or 1
            out = []
            for i, y in enumerate(years):
                v = values_by_year[y]
                x = i * bw + bw * 0.18
                base = hgt - 18
                parts = [("first", v["first"]), ("team", v["team"]), ("collab", v["collab"])] if stacked else [("team", v)]
                total = 0
                for cls, n in parts:
                    bh = (hgt - 40) * n / top
                    if n:
                        out.append(f'<rect class="{cls}" x="{x:.1f}" y="{base - bh:.1f}" width="{bw*0.64:.1f}" height="{bh:.1f}"><title>{y}: {n}</title></rect>')
                    base -= bh
                    total += n
                if total:
                    lab = f"{total:,}" if not stacked else str(total)
                    out.append(f'<text class="n" x="{i*bw + bw/2:.1f}" y="{base - 4:.1f}">{lab}</text>')
                if y % 2 == years[-1] % 2 or len(years) <= 12:
                    out.append(f'<text x="{i*bw + bw/2:.1f}" y="{hgt - 4}">{y}</text>')
            return Markup(f'<svg class="pubchart" viewBox="0 0 {w} {hgt}" role="img" aria-label="{label}">{"".join(out)}</svg>')

        def title_html(t):
            t = html.escape(t or "")
            return Markup(re.sub(r"&lt;(/?)(sup|sub|i|b)&gt;", r"<\1\2>", t, flags=re.I))

        top_cited = [{**p, "title_html": title_html(p.get("title"))}
                     for p in sorted(pubs, key=lambda p: -(p.get("citations") or 0))[:5]]
        journals = {}
        for p in pubs:
            j = (p.get("journal") or "").strip()
            if j:
                journals[j] = journals.get(j, 0) + 1
        return {
            "papers": len(pubs), "citations": sum(cites), "h": h, "i10": i10,
            "first": sum(v["first"] for v in per.values()),
            "recent": sum(1 for p in pubs if (p.get("year") or 0) >= years[-1] - 4),
            "recent_from": years[-1] - 4,
            "collab": sum(v["collab"] for v in per.values()),
            "chart": chart(per, True, "Refereed papers per year by authorship"),
            "top_cited": top_cited,
            # journals listed in site.yml "journals_last" go to the end of the list
            "journals": sorted(journals.items(), key=lambda kv: (
                kv[0] in (self.site.get("journals_last") or []), -kv[1], kv[0])),
        }

    def render_page(self, fm: dict, body: str, extra: dict | None = None) -> str:
        layout = fm.get("layout", "page")
        fm = dict(fm)
        fm.setdefault("banner_size", (self.site.get("banner_sizes") or {}).get(fm["slug"]))
        fm.setdefault("banner_position", (self.site.get("banner_positions") or {}).get(fm["slug"]))
        tpl = self.env.get_template(f"{layout}.html")
        banner_name = fm.get("banner") or (self.site.get("banners") or {}).get(fm["slug"])
        if banner_name == "none":            # "banner: none" -> no banner band, just the page title
            banner_name = None
        if isinstance(banner_name, list):   # first existing file wins
            banner_name = next((n for n in banner_name if find_image(n)), banner_name[-1])
        banner = self.image_src(banner_name) if banner_name else None
        banner_credit = (self.site.get("banner_credits") or {}).get(banner_name) if banner else None
        logo = self.image_src(self.site.get("logo")) if self.site.get("logo") else None
        # Link previews (OpenGraph) and canonical address — absolute URLs on the live domain
        domain = self.site.get("domain", "")
        og_file = find_image(banner_name) if banner_name else None
        og_file = og_file or find_image(self.site.get("og_image", "banners/home.jpg"))
        og_image = f"https://{domain}/assets/img/{og_file.relative_to(IMG).as_posix()}" if og_file and domain else None
        abs_url = f"https://{domain}{fm.get('url', '/')}" if domain else None
        html_body = self.render_markdown(body) if body.strip() else ""
        if html_body and fm.get("toc"):
            html_body = self.add_toc(html_body, fm["toc"])
        ctx = dict(site=self.site, page=fm, content=Markup(html_body) if html_body else "",
                   banner=banner, banner_credit=banner_credit, logo=logo, href=self.href, asset=self.asset, md_inline=self.md_inline,
                   photo=self.figure(fm["photo"], "") if fm.get("photo") else None,
                   og_image=og_image, abs_url=abs_url, is_preview=self.preview,
                   build_date=datetime.date.today().isoformat())
        if layout in ("home", "highlights"):
            limit = self.site.get("home_highlights", 6) if layout == "home" else None
            ctx["cards"], ctx["highlights_total"] = self.highlight_cards(limit)
        if layout == "home":
            ctx["programs"] = [{**p, "url": self.href(p["link"]), "figure": self.figure(p["image"], p["title"], thumb=True) if p.get("image") else None}
                               for p in fm.get("programs") or []]
            ctx["research_figure"] = self.figure(fm["research_figure"], fm.get("research_caption", "")) if fm.get("research_figure") else None
            ctx["stats"] = self.pub_stats() if self.site.get("publication_stats", True) else None
        if layout == "members":
            ctx["members"] = load_yaml("members.yml", {})
        if layout == "publications":
            jm = load_yaml("journals.yml", {}) or {}
            metrics = {}
            for name, m in (jm.get("journals") or {}).items():
                m = dict(m or {})
                if m.get("rank") and "/" in str(m["rank"]):
                    r, n = (int(x) for x in str(m["rank"]).split("/"))
                    m["top"] = max(1, round(100 * r / n))
                metrics[name] = m
            ctx["journal_metrics"], ctx["journal_source"] = metrics, jm.get("source")
            ctx["pubs_by_year"] = self.pubs_by_year()
            ctx["led"] = self.led_papers()
            subs = []   # not refereed yet: listed, not counted
            for s in load_yaml("submitted.yml", []) or []:
                subs.append({**s, "authors_html": self.starred_authors(s)})
            ctx["submitted"] = subs
            ctx["stats"] = self.pub_stats() if self.site.get("publication_stats", True) else None
        ctx.update(extra or {})
        return tpl.render(**ctx)


# --------------------------------------------------------------------------- outputs

def build_site(out: Path) -> Builder:
    b = Builder(preview=False)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(ASSETS, out / "assets", ignore=shutil.ignore_patterns("README*", ".*"))
    urls = []
    for fm, body in b.pages():
        html_out = b.render_page(fm, body)
        dest = out / "index.html" if fm["slug"] == "home" else out / fm["slug"] / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html_out, encoding="utf-8")
        urls.append(fm["url"])
    # 404, redirects, sitemap, robots.txt, CNAME
    (out / "404.html").write_text(b.render_page({"slug": "404", "url": "", "title": "Page not found", "layout": "404"}, ""),
                                  encoding="utf-8")
    for old, new in (b.site.get("redirects") or {}).items():
        new = b.href(new)
        d = out / old.strip("/") / "index.html"
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_text(f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={new}">'
                     f'<link rel="canonical" href="{new}"><a href="{new}">Moved here</a>', encoding="utf-8")
    domain = b.site.get("domain")
    if domain:
        (out / "CNAME").write_text(domain + "\n", encoding="utf-8")
        bots = load_yaml("robots.yml", {}) or {}
        blocked = [a for group in ("ai_training", "seo") for a in bots.get(group) or []]
        (out / "robots.txt").write_text(
            "# Search engines are welcome. Collecting this site to train AI models is not permitted.\n\n"
            + "".join(f"User-agent: {a}\n" for a in blocked) + "Disallow: /\n\n"
            "User-agent: *\nContent-Signal: search=yes, ai-input=yes, ai-train=no\nAllow: /\n\n"
            f"Sitemap: https://{domain}/sitemap.xml\n", encoding="utf-8")
        # Machine-readable text-and-data-mining opt-out (W3C TDMRep, EU DSM Directive Art. 4)
        (out / ".well-known").mkdir(exist_ok=True)
        (out / ".well-known" / "tdmrep.json").write_text('[{"location": "/*", "tdm-reservation": 1}]\n', encoding="utf-8")
        (out / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>https://{domain}{u}</loc></url>\n" for u in sorted(urls)) + "</urlset>\n",
            encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return b


PREVIEW_ROUTER = """
(function(){
  var secs=[].slice.call(document.querySelectorAll('[data-page]'));
  function show(){
    var k=(location.hash||'#home').slice(1).split('/')[0]||'home';
    if(!document.querySelector('[data-page="'+k+'"]')) k='home';
    secs.forEach(function(s){ s.hidden = s.getAttribute('data-page')!==k; });
    [].forEach.call(document.querySelectorAll('nav.tabs a'),function(a){
      if(a.getAttribute('href')==='#'+k) a.setAttribute('aria-current','page'); else a.removeAttribute('aria-current');
    });
    window.scrollTo(0,0);
  }
  window.addEventListener('hashchange',show); show();
})();
"""


def build_preview(out_file: Path) -> Builder:
    """Every page in one self-contained HTML file (for sharing a preview)."""
    b = Builder(preview=True)
    css = (ASSETS / "css" / "site.css").read_text(encoding="utf-8")
    sections = []
    for fm, body in b.pages():
        full = b.render_page(fm, body)
        soup = BeautifulSoup(full, "html.parser")
        banner = soup.select_one(".banner")
        main = soup.select_one("main")
        sections.append(f'<div data-page="{fm["slug"]}" hidden>{banner or ""}<main>{main.decode_contents()}</main></div>')
    shell = b.render_page({"slug": "home", "url": "/", "title": b.site.get("title"), "layout": "page"}, "",
                          {"inline_css": Markup(css), "extra_script": Markup(PREVIEW_ROUTER)})
    soup = BeautifulSoup(shell, "html.parser")
    soup.select_one(".banner").decompose()
    main = soup.select_one("main")
    main.replace_with(BeautifulSoup("".join(sections), "html.parser"))
    for a in soup.select("nav.tabs a"):
        a.attrs.pop("aria-current", None)
    for f in soup.select("iframe.map"):          # embedded frames are blocked in previews: link instead
        link = soup.new_tag("a", href=f["src"], target="_blank", rel="noopener")
        link.string = "Open the map (Google Maps)"
        wrap = soup.new_tag("p")
        wrap.append(link)
        f.replace_with(wrap)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(str(soup), encoding="utf-8")
    return b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="write _preview/index.html instead of _site/")
    args = ap.parse_args()
    if args.preview:
        b = build_preview(ROOT / "_preview" / "index.html")
        print("preview -> _preview/index.html")
    else:
        b = build_site(ROOT / "_site")
        print(f"site -> _site/  ({sum(1 for _ in (ROOT/'_site').rglob('index.html'))} pages)")
    if b.missing_images:
        print(f"{len(b.missing_images)} image(s) not added yet (placeholders shown). "
              f"Run ops/get-images.sh (outside the repo) or add the files.")


if __name__ == "__main__":
    sys.exit(main())
