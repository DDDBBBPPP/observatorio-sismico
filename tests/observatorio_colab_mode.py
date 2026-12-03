"""Run every notebook code cell without PostgreSQL or dashboard.py installed."""

import contextlib
import io
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

NOTEBOOK = Path(__file__).resolve().parents[1] / "analytics/notebooks/observatorio.ipynb"
cells = [cell for cell in json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
         if cell["cell_type"] == "code"]
assert len(cells) == 5


def run_demo(offline: bool):
    original_host = os.environ.pop("PGHOST", None)
    original_user = os.environ.pop("PGUSER", None)
    original_open = urllib.request.urlopen
    original_cwd = Path.cwd()
    original_path = sys.path[:]
    output = io.StringIO()
    displayed = []
    try:
        if offline:
            def unavailable(*_args, **_kwargs):
                raise OSError("Sin conexión de prueba")
            urllib.request.urlopen = unavailable
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                sys.path = [p for p in sys.path if "observatorio-sismico" not in p]
                namespace = {}
                with contextlib.redirect_stdout(output):
                    for index, cell in enumerate(cells):
                        exec(compile("".join(cell["source"]), cell["id"], "exec"), namespace)
                        if index == 0:
                            namespace["display"] = displayed.append
                assert namespace["MODO"] == "demo_publica"
                assert "psycopg" not in namespace and "SQL_EVENTS" not in namespace
                assert "dashboard" not in sys.modules
            finally:
                os.chdir(original_cwd)
    finally:
        os.chdir(original_cwd)
        sys.path = original_path
        urllib.request.urlopen = original_open
        if original_host is not None:
            os.environ["PGHOST"] = original_host
        if original_user is not None:
            os.environ["PGUSER"] = original_user
    html = "\n".join(item.data for item in displayed)
    assert "atlas-sismico-historico-david-2026.springybunch6.chatgpt.site" in html
    assert "datos ya exportados" in html.lower()
    assert "no consulta PostgreSQL" in output.getvalue()
    assert "SQL omitido" in output.getvalue()
    if offline:
        assert "No se pudieron cargar los totales" in output.getvalue()
    else:
        assert "Instantánea pública generada" in html
        for value in ("14.175", "18.302", "14.969"):
            assert value in html
    return len(displayed)


print("colab_demo_online=ok", "html_blocks", run_demo(False))
print("colab_demo_offline_fallback=ok", "html_blocks", run_demo(True))
