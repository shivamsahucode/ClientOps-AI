"""Serve only the public portfolio on loopback with the Python standard library."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from build_portfolio import FILES


def prepare(directory: Path) -> None:
    directory.mkdir()
    for name, source in FILES.items():
        if name in {"inter.woff2", "Inter-LICENSE.txt"}:
            continue
        if name == "style.css":
            # Use the system fallback so a clean checkout needs no npm install.
            css = source.read_text(encoding="utf-8")
            if css.startswith("@font-face"):
                css = css.split("}", 1)[1]
            (directory / name).write_text(css, encoding="utf-8")
        else:
            copyfile(source, directory / name)


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        prepare(Path(root) / "clientops-demo")
        handler = partial(SimpleHTTPRequestHandler, directory=root)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            print(f"http://127.0.0.1:{server.server_port}/clientops-demo/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
