"""Bundle the offline preview into one portable HTML file."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
ICON_SPRITE_SHA = "d33815f627d151ebd193d868b979e927bf6ee98ff4bb5854c89bab64144438be"


def main():
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "CS2.AI-Preview.html"
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    # Bundle only the six reviewed raster/ICO paths, never arbitrary local assets.
    for name, mime in (
        ("favicon.ico", "image/x-icon"),
        ("favicon-16x16.png", "image/png"), ("favicon-32x32.png", "image/png"),
        ("apple-touch-icon.png", "image/png"),
        ("cs2ai-logo-32.png", "image/png"), ("cs2ai-logo-64.png", "image/png"),
    ):
        rel = f"assets/brand/{name}"
        if html.count(rel) != 1:
            raise ValueError(f"Expected exactly one reference to {rel}")
        data = b64encode((ROOT / rel).read_bytes()).decode("ascii")
        html = html.replace(rel, f"data:{mime};base64,{data}")
    sprite = (ROOT / "assets/icons/tactical.svg").read_bytes()
    # The served document already embeds the exact passive sprite. Keep it
    # byte-identical in standalone so rerendering never performs an asset GET.
    if sha256(sprite).hexdigest() != ICON_SPRITE_SHA or html.count(sprite.decode("utf-8").strip()) != 1:
        raise ValueError("Expected exactly one copy of the reviewed line icon sprite in index.html")
    for name in ("styles.css", "studio.css"):
        css = (ROOT / name).read_text(encoding="utf-8")
        if re.search(r"</style", css, re.I):
            raise ValueError(f"{name} contains literal closing style markup")
        html, changed = re.subn(rf'<link rel="stylesheet" href="{re.escape(name)}">',
                                lambda _: f"<style>{css}</style>", html)
        if changed != 1:
            raise ValueError(f"Expected exactly one stylesheet reference for {name}")
    scripts = (
        "sample.js", "library.js", "setpos-radar.js", "radar-diagnostics.js", "icons.js", "viewer.js",
        "first-kill.js", "opening-conversion.js", "scout-brief.js", "prep-brief.js",
        "flash-impact.js", "opening-loadout.js", "paired-evidence.js", "trade-replay.js",
        "trade-story.js", "tools.js", "studio.js", "app.js",
    )
    bundle = []
    for name in scripts:
        blob = (ROOT / name).read_text(encoding="utf-8")
        if re.search(r"</script", blob, re.I):
            raise ValueError(f"{name} contains literal closing script markup")
        html, changed = re.subn(rf'<script src="{re.escape(name)}"(?: defer)?></script>\s*', "", html)
        if changed != 1:
            raise ValueError(f"Expected exactly one source reference for {name}")
        bundle.append(f"<script>\n{blob}\n</script>")
    if html.count("</body>") != 1:
        raise ValueError("Unexpected document structure")
    html = html.replace("</body>", "\n".join(bundle) + "\n</body>")
    output.write_text(html, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
