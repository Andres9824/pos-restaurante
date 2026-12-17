import os
import sys
import json
import shutil
import zipfile
import tempfile
import urllib.request
import urllib.error
from datetime import datetime
from app.version import (
    __version__, get_current_version, get_repo, get_api_url,
    get_releases_page, get_channel_info, GITHUB_REPO, GITHUB_API_URL, GITHUB_RELEASES_PAGE
)
from app.database import DB_PATH, init_db
from app.seed_data import seed_initial_data

if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def parse_version(v_str: str):
    """
    Convierte 'v2.1.0' o '2.1.0' a una tupla de enteros (2, 1, 0) para comparación segura.
    """
    clean = str(v_str).strip().lstrip('vV').strip()
    parts = []
    for p in clean.split('.'):
        num = ''
        for ch in p:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num) if num else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])

def check_for_updates() -> dict:
    """
    Consulta la API pública de GitHub Releases para verificar si existe una versión superior.
    """
    current_ver = get_current_version()
    current_tuple = parse_version(current_ver)
    api_url = get_api_url()
    releases_page = get_releases_page()
    channel_info = get_channel_info()
    
    headers = {
        "User-Agent": "PizzaPOS-Pro-App/2.0",
        "Accept": "application/vnd.github.v3+json"
    }

    req = urllib.request.Request(api_url, headers=headers)
    
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            if response.status != 200:
                return {
                    "has_update": False,
                    "current_version": current_ver,
                    "latest_version": current_ver,
                    "error": f"Respuesta no exitosa de GitHub (Status {response.status})"
                }
            
            data = json.loads(response.read().decode('utf-8'))
            
            tag_name = data.get("tag_name", "")
            remote_tuple = parse_version(tag_name)
            remote_ver_str = tag_name.lstrip('vV')
            
            # Buscar el asset de parche (patch.zip o similar)
            assets = data.get("assets", [])
            patch_asset = None
            for a in assets:
                name = a.get("name", "").lower()
                if name.endswith(".zip") or "patch" in name:
                    patch_asset = a
                    break
            
            if not patch_asset and assets:
                patch_asset = assets[0] # Tomar el primer asset disponible si no tiene nombre patch.zip
            
            has_update = remote_tuple > current_tuple
            
            download_url = patch_asset.get("browser_download_url") if patch_asset else data.get("zipball_url")
            asset_name = patch_asset.get("name", "patch.zip") if patch_asset else "código_fuente.zip"
            asset_size = patch_asset.get("size", 0) if patch_asset else 0
            
            return {
                "has_update": has_update,
                "current_version": current_ver,
                "latest_version": remote_ver_str or tag_name,
                "release_name": data.get("name") or f"Versión {remote_ver_str}",
                "release_notes": data.get("body") or "Mejoras de rendimiento, correcciones y nuevas funciones.",
                "published_at": data.get("published_at"),
                "download_url": download_url,
                "asset_name": asset_name,
                "asset_size": asset_size,
                "channel": channel_info["channel"],
                "is_beta": channel_info["is_beta"],
                "repo": channel_info["repo"],
                "repo_url": releases_page
            }
            
    except urllib.error.HTTPError as e:
        if e.code == 404:
            # Aún no se ha publicado ningún release en el repositorio
            return {
                "has_update": False,
                "current_version": current_ver,
                "latest_version": current_ver,
                "channel": channel_info["channel"],
                "is_beta": channel_info["is_beta"],
                "repo": channel_info["repo"],
                "message": f"Repositorio listo ({channel_info['repo']}). Aún no se han publicado releases en GitHub.",
                "repo_url": releases_page
            }
        return {
            "has_update": False,
            "current_version": current_ver,
            "channel": channel_info["channel"],
            "is_beta": channel_info["is_beta"],
            "repo": channel_info["repo"],
            "error": f"Error HTTP al conectar con GitHub: {e.code}"
        }
    except Exception as e:
        return {
            "has_update": False,
            "current_version": current_ver,
            "channel": channel_info["channel"],
            "is_beta": channel_info["is_beta"],
            "repo": channel_info["repo"],
            "error": f"No se pudo conectar con el servidor de actualizaciones: {str(e)}"
        }

def apply_update(download_url: str = None, target_version: str = None) -> dict:
    """
    Descarga el paquete .zip de actualización, respalda la BD, extrae los archivos en caliente,
    ejecuta migraciones automáticas y actualiza la versión del sistema de forma persistente.
    """
    if target_version:
        new_version = str(target_version).lstrip("vV").strip()
    else:
        check = check_for_updates()
        new_version = (check.get("latest_version") or "2.0.6").lstrip("vV").strip()
        if not download_url:
            download_url = check.get("download_url")

    if not download_url:
        check = check_for_updates()
        download_url = check.get("download_url")
        if not download_url:
            raise ValueError("No se pudo obtener la URL de descarga del paquete de actualización.")

    # 1. Respaldo Preventivo de la Base de Datos
    backup_dir = os.path.join(BASE_DIR, "data", "backups")
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"backup_pre_update_{timestamp}.db"
    backup_path = os.path.join(backup_dir, backup_filename)
    
    if os.path.exists(DB_PATH):
        try:
            shutil.copy2(DB_PATH, backup_path)
        except Exception as e:
            print(f"Advertencia creando backup pre-update: {e}")

    # 2. Descargar el archivo .zip temporal
    temp_zip = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
    temp_zip_path = temp_zip.name
    temp_zip.close()

    headers = {
        "User-Agent": "PizzaPOS-Pro-App/2.0"
    }

    try:
        req = urllib.request.Request(download_url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as response, open(temp_zip_path, 'wb') as out_file:
            shutil.copyfileobj(response, out_file)

        # 3. Validar y Extraer el archivo .zip de forma segura
        with zipfile.ZipFile(temp_zip_path, 'r') as zip_ref:
            # Lista de archivos a extraer (NUNCA permitir sobrescribir pizzeria.db)
            for member in zip_ref.namelist():
                # Prevenir Path Traversal y proteger base de datos
                if ".." in member or member.startswith("/") or member.startswith("\\"):
                    continue
                if member.endswith("pizzeria.db") or "/data/" in member or "\\data\\" in member:
                    continue
                
                # Extraer archivo sobre BASE_DIR
                target_path = os.path.join(BASE_DIR, member)
                if member.endswith("/"):
                    os.makedirs(target_path, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(target_path), exist_ok=True)
                    with zip_ref.open(member) as source, open(target_path, "wb") as target:
                        shutil.copyfileobj(source, target)

        # 4. Ejecutar migraciones de base de datos de forma segura
        init_db()
        seed_initial_data(False)

        # 5. Guardar versión persistente en data/version.json preservando el canal
        try:
            data_dir = os.path.join(BASE_DIR, "data")
            os.makedirs(data_dir, exist_ok=True)
            v_json_path = os.path.join(data_dir, "version.json")
            existing_data = {}
            if os.path.exists(v_json_path):
                try:
                    with open(v_json_path, "r", encoding="utf-8") as vf:
                        existing_data = json.load(vf)
                except Exception:
                    pass

            existing_data["version"] = new_version
            existing_data["updated_at"] = datetime.now().isoformat()
            with open(v_json_path, "w", encoding="utf-8") as vf:
                json.dump(existing_data, vf, indent=2)
        except Exception as jse:
            print(f"Error guardando version.json: {jse}")

        version_file = os.path.join(BASE_DIR, "app", "version.py")
        if os.path.exists(version_file):
            try:
                content = f"""# version.py - Version y Repositorio de Actualizaciones para PizzaPOS Pro
import os
import sys
import json

__version__ = "{new_version}"
DEFAULT_STABLE_REPO = "TU_USUARIO/pos-releases"
DEFAULT_BETA_REPO = "TU_USUARIO/pos-beta-releases"

def _get_base_dir() -> str:
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def get_channel_info() -> dict:
    base_dir = _get_base_dir()
    v_json_path = os.path.join(base_dir, "data", "version.json")
    
    current_ver = __version__
    channel = "stable"
    repo = DEFAULT_STABLE_REPO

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

    is_beta = (channel == "beta")
    api_url = f"https://api.github.com/repos/{{repo}}/releases/latest"
    releases_page = f"https://github.com/{{repo}}/releases"

    return {{
        "version": current_ver,
        "channel": channel,
        "is_beta": is_beta,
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
                with open(version_file, "w", encoding="utf-8") as vf:
                    vf.write(content)
            except Exception as ve:
                print(f"Error actualizando version.py: {ve}")

        return {
            "success": True,
            "message": f"¡Sistema actualizado exitosamente a la versión {new_version}!",
            "new_version": new_version,
            "backup_created": backup_filename
        }

    finally:
        # Limpieza de archivo temporal
        if os.path.exists(temp_zip_path):
            try:
                os.remove(temp_zip_path)
            except:
                pass
