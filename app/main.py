import os
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from app.database import init_db
from app.seed_data import seed_initial_data
from app.routes import (
    pos_router,
    products_router,
    cash_router,
    customers_router,
    reports_router,
    settings_router,
    auth_router,
    documents_router,
    sri_router,
    email_router,
    kitchen_router,
    inventory_router,
    updater_router
)

app = FastAPI(title="PizzaPOS Pro - Sistema de Ventas para Pizzería", version="1.0.0")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Middleware para forzar no-cache en todos los archivos estáticos y respuestas
@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

import sys
if getattr(sys, 'frozen', False):
    # Si está congelado en PyInstaller
    disk_app = os.path.join(os.path.dirname(sys.executable), "app")
    mei_app = os.path.join(sys._MEIPASS, "app")
    
    # Priorizar carpetas actualizadas en disco (por parches) sobre el bundle original
    TEMPLATES_DIR = os.path.join(disk_app, "templates") if os.path.exists(os.path.join(disk_app, "templates")) else os.path.join(mei_app, "templates")
    STATIC_DIR = os.path.join(disk_app, "static") if os.path.exists(os.path.join(disk_app, "static")) else os.path.join(mei_app, "static")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    STATIC_DIR = os.path.join(BASE_DIR, "static")
    TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Inicializar Base de Datos al iniciar
@app.on_event("startup")
def on_startup():
    init_db()
    seed_initial_data()

# Incluir Rutas de la API
app.include_router(pos_router)
app.include_router(products_router)
app.include_router(cash_router)
app.include_router(customers_router)
app.include_router(reports_router)
app.include_router(settings_router)
app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(sri_router)
app.include_router(email_router)
app.include_router(kitchen_router)
app.include_router(inventory_router)
app.include_router(updater_router)

@app.get("/")
def read_root():
    if getattr(sys, 'frozen', False):
        disk_index = os.path.join(os.path.dirname(sys.executable), "app", "templates", "index.html")
        index_file = disk_index if os.path.exists(disk_index) else os.path.join(TEMPLATES_DIR, "index.html")
    else:
        index_file = os.path.join(TEMPLATES_DIR, "index.html")
        
    response = FileResponse(index_file, media_type="text/html")
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

@app.get("/favicon.ico")
def favicon():
    import os
    favicon_path = os.path.join(STATIC_DIR, 'img', 'logo.png')
    if os.path.exists(favicon_path):
        return FileResponse(favicon_path, media_type='image/png')
    return Response(status_code=204)
