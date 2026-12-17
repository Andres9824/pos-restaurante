import os
import sys
from fastapi import APIRouter, HTTPException, Query, Body
from typing import Optional
from pydantic import BaseModel
from app.version import get_current_version, get_repo, get_releases_page, get_channel_info, GITHUB_REPO, GITHUB_RELEASES_PAGE
from app.services.updater_service import check_for_updates, apply_update

router = APIRouter(prefix="/api/updater", tags=["updater"])

class ApplyUpdateRequest(BaseModel):
    download_url: Optional[str] = None
    version: Optional[str] = None

@router.get("/status")
def get_updater_status():
    """
    Retorna la versión actual instalada (dinámica), canal y la información del repositorio GitHub.
    """
    info = get_channel_info()
    return {
        "version": info["version"],
        "channel": info["channel"],
        "is_beta": info["is_beta"],
        "repo": info["repo"],
        "releases_page": info["releases_page"]
    }

@router.get("/check")
def check_updates():
    """
    Consulta en tiempo real los releases de GitHub para verificar si existe una nueva versión.
    """
    try:
        result = check_for_updates()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al verificar actualizaciones: {str(e)}")

@router.post("/apply")
def apply_system_update(req: ApplyUpdateRequest = Body(...)):
    """
    Descarga el parche, respalda la base de datos y aplica los cambios.
    """
    try:
        res = apply_update(download_url=req.download_url, target_version=req.version)
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error durante la actualización: {str(e)}")
