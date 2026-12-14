"""Assemble the read-only RC demonstration with no network dependencies."""

import re
import subprocess
from pathlib import Path

FRONT = Path(__file__).resolve().parents[1] / "frontend"


def build():
    css = "\n".join(
        (FRONT / "src" / name).read_text()
        for name in ("style.css", "experiments.css", "screen.css")
    )
    js = subprocess.check_output(
        [
            str(FRONT / "node_modules/.bin/esbuild"),
            "src/screen.js",
            "--bundle",
            "--minify",
            "--loader:.css=empty",
            "--supported:template-literal=false",
            "--format=iife",
            "--target=es2022",
        ],
        text=True,
        cwd=FRONT,
    )
    template = (FRONT / "experiments.html").read_text()
    head = template.split('<script type="module"')[0]
    license_text = (FRONT / "node_modules/three/LICENSE").read_text()
    page = head.replace("</head>", f"<style>{css}</style></head>")
    script = re.sub(r"</script", lambda _: r"<\/script", js, flags=re.I)
    page += f"<script>{script}</script><!--{license_text}--></body></html>\n"
    (FRONT / "public/rc.html").write_text(page)


if __name__ == "__main__":
    build()
