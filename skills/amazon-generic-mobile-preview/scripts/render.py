"""Render the same offline storefront from embedded or project-relative images."""
import re
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import unquote


def _image(item, kind, index):
    src = item["src"]
    if not re.match(r"data:image/(?:jpeg|png|webp|gif|avif);base64,", src, re.I):
        path = unquote(src)
        if (not path.startswith("assets/") or any(p in ("", ".", "..") for p in path.split("/"))
                or re.search(r"[\\?#\x00-\x1f]", path)):
            raise ValueError("Expected an embedded raster image or a path inside assets/")
    alt = escape(item.get("alt") or f"商品{'紹介' if kind == 'aplus' else ''}画像 {index + 1}")
    return f'<img data-{kind}="{index}" src="{escape(src)}" alt="{alt}">'


def _aplus(data):
    images = data.get("aPlusImages") or []
    if not images:
        return ""
    modules = data.get("aPlusModules") or {}
    order = modules.get("order") or list(range(len(images)))
    if sorted(order) != list(range(len(images))):
        raise ValueError("aPlusModules.order must include each A+ image index once")
    labels = modules.get("navTitles") or []
    links, body = [], []
    for i in order:
        if i < len(labels) and labels[i].strip():
            links.append(f'<a href="#module-{i}">{escape(labels[i])}</a>')
        body.append(f'<div id="module-{i}">{_image(images[i], "aplus", i)}</div>')
    nav = f'<nav aria-label="商品紹介の目次">{"".join(links)}</nav>' if links else ""
    return f'<section id="aplus"><h2>商品紹介</h2>{nav}{"".join(body)}</section>'


def render(template_dir: Path, data: dict) -> str:
    """Treat all listing copy as plain text and substitute template slots only once."""
    def read(name):
        return (template_dir / name).read_text(encoding="utf-8")

    def optional(key, markup):
        value = data.get(key)
        return markup.format(escape(value)) if value else ""

    images = data["images"]
    if not images:
        raise ValueError("The product gallery needs at least one image")
    gallery = "".join(_image(item, "gallery", i) for i, item in enumerate(images))
    dots = "".join(
        f'<button data-go="{i}" aria-current="{str(i == 0).lower()}" aria-label="画像 {i+1}"></button>'
        for i in range(len(images)) if len(images) > 1
    )
    choices = "".join(
        f'<button data-style="{i}" aria-pressed="{str(i == 0).lower()}" disabled>{escape(label)}</button>'
        for i, label in enumerate(data.get("styles") or [])
    )
    return Template(read("index.html")).substitute(
        css=read("styles.css"), js=read("app.js"), title=escape(data["title"]),
        brand=optional("brand", '<p class="brand">{}</p>'),
        delivery=optional("delivery", '<div class="delivery"><span>{}</span></div>'),
        gallery=gallery, dots=dots, count=len(images),
        styles=f'<h2>スタイル</h2><div class="styles">{choices}</div>' if choices else "",
        price=optional("price", '<p class="price"><span>価格</span>{}</p>'),
        description=optional("description", '<section class="description"><h2>商品について</h2><p>{}</p></section>'),
        jump='<a href="#aplus">商品紹介へ ↓</a>' if data.get("aPlusImages") else "",
        aplus=_aplus(data),
    )
