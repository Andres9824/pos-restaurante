#!/usr/bin/env python
# build_patch.py - Generador de Parches Livianos para GitHub Releases (Producción y Beta)
import os
import sys
import zipfile
import shutil
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(BASE_DIR, "app")

STABLE_REPO = "TU_USUARIO/pos-releases"
BETA_REPO = "TU_USUARIO/pos-beta-releases"

def create_patch(version: str, notes: str, is_beta: bool = False):
    repo = BETA_REPO if is_beta else STABLE_REPO
    channel_name = "BETA (PRUEBAS INTERNAS)" if is_beta else "PRODUCCIÓN (CLIENTE OFICIAL)"
    output_dir = os.path.join(BASE_DIR, "dist_patch_beta" if is_beta else "dist_patch")
    patch_zip = os.path.join(output_dir, "patch.zip")
    new_release_url = f"https://github.com/{repo}/releases/new"

    print("=" * 68)
    print(f"   CREANDO PARCHE DE ACTUALIZACIÓN [{channel_name}] v{version}")
    print(f"   Repositorio Destino: https://github.com/{repo}")
    print("=" * 68)
    
    os.makedirs(output_dir, exist_ok=True)
    if os.path.exists(patch_zip):
        try:
            os.remove(patch_zip)
        except Exception:
            pass

    # 1. Actualizar version.py localmente para el empaquetado
    version_file = os.path.join(APP_DIR, "version.py")
    version_content = f"""# version.py - Version y Repositorio de Actualizaciones para PizzaPOS Pro
import os
import sys
import json

__version__ = "{version}"
DEFAULT_STABLE_REPO = "{STABLE_REPO}"
DEFAULT_BETA_REPO = "{BETA_REPO}"

def _get_base_dir() -> str:
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def get_channel_info() -> dict:
    base_dir = _get_base_dir()
    v_json_path = os.path.join(base_dir, "data", "version.json")
    
    current_ver = __version__
    channel = "beta" if "{is_beta}".lower() == "true" else "stable"
    repo = DEFAULT_BETA_REPO if channel == "beta" else DEFAULT_STABLE_REPO

    if os.path.exists(v_json_path):
        try:
            with open(v_json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if data.get("version"):
                    current_ver = str(data["version"]).strip()
                if data.get("channel"):
                    channel = str(data["channel"]).strip().lower()
                if data.get("repo"):
                    repo = str(data["repo"]).strip()
                elif channel == "beta":
                    repo = DEFAULT_BETA_REPO
        except Exception:
            pass

    is_beta_flag = (channel == "beta")
    api_url = f"https://api.github.com/repos/{{repo}}/releases/latest"
    releases_page = f"https://github.com/{{repo}}/releases"

    return {{
        "version": current_ver,
        "channel": channel,
        "is_beta": is_beta_flag,
        "repo": repo,
        "api_url": api_url,
        "releases_page": releases_page
    }}

def get_current_version() -> str:
    return get_channel_info()["version"]

def get_repo() -> str:
    return get_channel_info()["repo"]

def get_api_url() -> str:
    return get_channel_info()["api_url"]

def get_releases_page() -> str:
    return get_channel_info()["releases_page"]

def is_beta_channel() -> bool:
    return get_channel_info()["is_beta"]

# Compatibilidad con importaciones previas
GITHUB_REPO = DEFAULT_STABLE_REPO
GITHUB_API_URL = f"https://api.github.com/repos/{{GITHUB_REPO}}/releases/latest"
GITHUB_RELEASES_PAGE = f"https://github.com/{{GITHUB_REPO}}/releases"
"""
    with open(version_file, "w", encoding="utf-8") as f:
        f.write(version_content)
    print(f"[OK] app/version.py actualizado a v{version} (Canal: {channel_name})")

    # 2. Empaquetar todo el contenido de app/ en patch.zip
    file_count = 0
    with zipfile.ZipFile(patch_zip, "w", zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(APP_DIR):
            dirs[:] = [d for d in dirs if d not in ["__pycache__", ".pytest_cache", ".git"]]
            for file in files:
                if file.endswith((".pyc", ".pyo", ".p12", ".pfx", ".db", ".log")):
                    continue
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, BASE_DIR)
                zipf.write(full_path, rel_path)
                file_count += 1

    size_bytes = os.path.getsize(patch_zip)
    size_mb = size_bytes / (1024 * 1024)
    size_kb = size_bytes / 1024

    print(f"[OK] {file_count} archivos empaquetados en: {patch_zip}")
    print(f"[OK] Tamaño del parche: {size_mb:.2f} MB ({size_kb:.1f} KB)")
    print("\n" + "=" * 68)
    print(f"   PASOS PARA PUBLICAR EL RELEASE {channel_name} EN GITHUB:")
    print("=" * 68)
    print(f"1. Abre en tu navegador:")
    print(f"   --> {new_release_url}")
    print(f"2. En 'Choose a tag', escribe: v{version} y pulsa 'Create new tag: v{version}'")
    print(f"3. En 'Release title', escribe: PizzaPOS Pro v{version} {'(BETA)' if is_beta else ''}")
    print(f"4. En la descripción escribe:\n   {notes}")
    print(f"5. Arrastra el archivo '{patch_zip}' a la zona 'Attach binaries by dropping them here'")
    print(f"6. Haz clic en el botón verde 'Publish release'")
    print("=" * 68)
    if is_beta:
        print("¡Listo! Tu entorno Beta (PizzaPOS_Beta.exe) detectará y aplicará esta actualización.")
        print("El sistema del restaurante del cliente NO se verá afectado ni recibirá esta alerta.")
    else:
        print("¡Listo! En cuanto lo publiques, el sistema del restaurante detectará la actualización oficial.")
    print("=" * 68)

if __name__ == "__main__":
    args = sys.argv[1:]
    is_beta = "--beta" in args or "-b" in args
    clean_args = [a for a in args if a not in ["--beta", "-b"]]

    ver = clean_args[0] if len(clean_args) > 0 else ("2.2.1-beta" if is_beta else "2.2.0")
    desc = clean_args[1] if len(clean_args) > 1 else ("Parche de pruebas en entorno beta." if is_beta else "Mejoras de estabilidad, nuevos reportes y correcciones.")
    create_patch(ver, desc, is_beta=is_beta)
