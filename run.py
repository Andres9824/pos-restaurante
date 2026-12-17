import os
import sys
import io
import time
import socket
import threading
import webbrowser

# Redirigir streams si se ejecuta sin consola (noconsole / windowed)
if sys.stdout is None:
    sys.stdout = io.StringIO()
if sys.stderr is None:
    sys.stderr = io.StringIO()
if sys.stdin is None:
    sys.stdin = io.StringIO()

def safe_exit_pause():
    try:
        if sys.stdin and hasattr(sys.stdin, 'isatty') and sys.stdin.isatty():
            input("\nPresiona Enter para salir...")
        else:
            time.sleep(3)
    except:
        pass

def find_available_port(start_port=8000, max_attempts=10):
    """Encuentra un puerto libre comenzando desde start_port"""
    for p in range(start_port, start_port + max_attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('127.0.0.1', p)) != 0:
                return p
    return start_port

def open_browser(port):
    time.sleep(0.4)
    url = f"http://127.0.0.1:{port}"
    try:
        webbrowser.open(url)
    except Exception as e:
        print(f"No se pudo abrir el navegador automáticamente: {e}")

class _DiskAppFinder:
    """Permite que los ejecutables PyInstaller carguen archivos actualizados en disco (carpeta 'app/' extraída por parches OTA) con prioridad sobre el bundle congelado."""

    def __init__(self, base_dir: str):
        self.base_dir = base_dir

    def find_spec(self, fullname, path=None, target=None):
        if fullname != "app" and not fullname.startswith("app."):
            return None
        import importlib.util
        parts = fullname.split(".")
        pkg_init = os.path.join(self.base_dir, *parts, "__init__.py")
        if os.path.isfile(pkg_init):
            pkg_dir = os.path.dirname(pkg_init)
            return importlib.util.spec_from_file_location(
                fullname, pkg_init, submodule_search_locations=[pkg_dir]
            )
        mod_file = os.path.join(self.base_dir, *parts) + ".py"
        if os.path.isfile(mod_file):
            return importlib.util.spec_from_file_location(fullname, mod_file)
        return None


if __name__ == "__main__":
    if getattr(sys, 'frozen', False):
        project_dir = os.path.dirname(sys.executable)
    else:
        project_dir = os.path.dirname(os.path.abspath(__file__))

    os.chdir(project_dir)
    if project_dir not in sys.path:
        sys.path.insert(0, project_dir)

    if getattr(sys, 'frozen', False):
        sys.meta_path.insert(0, _DiskAppFinder(project_dir))

    try:
        import uvicorn
        from app.main import app
    except Exception as e:
        print(f"\n[ERROR DE INICIALIZACIÓN]: {e}")
        safe_exit_pause()
        sys.exit(1)

    port = find_available_port(8000)

    print(f"=================================================")
    print(f"   MI RESTAURANTE - SISTEMA POS EN VIVO")
    print(f"   Servidor activo en: http://127.0.0.1:{port}")
    print(f"=================================================")

    threading.Thread(target=open_browser, args=(port,), daemon=True).start()

    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    except Exception as err:
        print(f"\n[ERROR EN EL SERVIDOR]: {err}")
        safe_exit_pause()
