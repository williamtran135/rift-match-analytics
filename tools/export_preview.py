"""Render the fictional profiles with Flask for the static GitHub Pages preview."""

import argparse
import re
import shutil
from html import escape, unescape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from rift_analytics import database
from rift_analytics.app import app
from rift_analytics.sample import FEATURED, ROSTER


def page_name(view, identifier):
    name, _, tag = identifier.partition("#")
    if tag != "DEMO" or name not in {name for name, _ in ROSTER}:
        raise ValueError(f"Unexpected sample player: {identifier}")
    return f"{name.lower()}-{view}.html"


def static_url(url):
    if url.startswith("#"):
        return url
    target = urlsplit(url)
    if target.netloc or target.scheme:
        raise ValueError(f"Unexpected external resource: {url}")
    path = target.path
    if path.startswith("/static/"):
        return path.lstrip("/")
    if path == "/":
        return "index.html"
    if path.startswith("/demo/players/sample_"):
        name, _ = ROSTER[int(path.rsplit("_", 1)[1])]
        return page_name("matches", f"{name}#DEMO")
    if path in ("/demo", "/demo/dashboard", "/demo/matches"):
        view = "matches" if path.endswith("/matches") else "dashboard"
        identifier = parse_qs(target.query).get("player_name", [FEATURED])[0]
        return page_name(view, identifier)
    raise ValueError(f"Not a sample route: {url}")


def export(output):
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(
        Path(app.static_folder),
        output / "static",
        ignore=shutil.ignore_patterns("rank_icons"),
    )
    pages = [("index.html", "/", {})]
    for name, _ in ROSTER:
        player = f"{name}#DEMO"
        for view in ("dashboard", "matches"):
            pages.append(
                (page_name(view, player), f"/demo/{view}", {"player_name": player})
            )
    links = set()

    def rewrite(match):
        dest = static_url(unescape(match[2]))
        if not dest.startswith("#"):
            links.add(dest)
        return f'{match[1]}="{escape(dest, quote=True)}"'

    original = database.DATABASE_PATH
    try:
        with TemporaryDirectory() as temp:
            database.DATABASE_PATH = Path(temp) / "preview.db"
            client = app.test_client()
            for name, path, query in pages:
                response = client.get(path, query_string=query)
                if response.status_code != 200 or "<form " in response.text:
                    raise RuntimeError(
                        "Expected a read-only page. Unset RIOT_API_KEY before exporting."
                    )
                html = re.sub(r'\b(href|src)="([^"]*)"', rewrite, response.text)
                (output / name).write_text(html, encoding="utf-8")
    finally:
        database.DATABASE_PATH = original
    for link in links:
        if not (output / link).is_file():
            raise FileNotFoundError(link)
    print(f"Exported {len(pages)} pages; verified {len(links)} local link targets.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A new directory for the static site")
    export(parser.parse_args().output)
