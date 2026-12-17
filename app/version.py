# version.py - Version y Repositorio de Actualizaciones para PizzaPOS Pro
import os
import sys
import json

__version__ = "2.2.0"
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
    channel = "beta" if "False".lower() == "true" else "stable"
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
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    releases_page = f"https://github.com/{repo}/releases"

    return {
        "version": current_ver,
        "channel": channel,
        "is_beta": is_beta_flag,
        "repo": repo,
        "api_url": api_url,
        "releases_page": releases_page
    }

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
GITHUB_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
