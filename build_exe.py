import os
import sys
import subprocess
import shutil
import json

def build(is_beta: bool = False):
    exe_name = "PizzaPOS_Beta" if is_beta else "PizzaPOS"
    channel_name = "BETA (PRUEBAS INTERNAS)" if is_beta else "PRODUCCIÓN (CLIENTE OFICIAL)"

    print("====================================================")
    print(f"   COMPILANDO {exe_name} [{channel_name}]")
    print("====================================================")

    project_root = os.path.dirname(os.path.abspath(__file__))
    os.chdir(project_root)

    # 1. Asegurar directorios de build temporales
    build_dir = os.path.join(project_root, f"build_{exe_name}")
    dist_dir = os.path.join(project_root, "dist")
    os.makedirs(dist_dir, exist_ok=True)

    # 2. Garantizar ícono .ico válido para Windows a partir de logo.png
    png_icon = os.path.join(project_root, "app", "static", "img", "logo.png")
    ico_icon = os.path.join(project_root, "app", "static", "img", "logo.ico")
    if os.path.exists(png_icon) and not os.path.exists(ico_icon):
        try:
            import struct
            with open(png_icon, "rb") as pf:
                png_bytes = pf.read()
            # Encabezado ICO oficial que encapsula imagen PNG (Windows Vista+)
            ico_header = struct.pack("<HHHBBBBHHII", 0, 1, 1, 0, 0, 0, 0, 1, 32, len(png_bytes), 22)
            with open(ico_icon, "wb") as icf:
                icf.write(ico_header + png_bytes)
        except Exception as e:
            print(f"[AVISO] No se pudo generar logo.ico: {e}")

    # 3. Argumentos de PyInstaller con recolección completa de dependencias dinámicas
    cmd = [
        sys.executable, "-m", "PyInstaller",
        f"--name={exe_name}",
        f"--workpath={build_dir}",
        "--onefile",
        "--noconsole",
        *( [f"--icon={ico_icon}"] if os.path.exists(ico_icon) else [] ),
        "--add-data=app/static;app/static",
        "--add-data=app/templates;app/templates",
        "--collect-all=reportlab",
        "--collect-all=cryptography",
        "--collect-all=lxml",
        "--collect-all=xmlsig",
        "--collect-all=xades",
        "--collect-all=openpyxl",
        "--hidden-import=uvicorn",
        "--hidden-import=uvicorn.logging",
        "--hidden-import=uvicorn.loops",
        "--hidden-import=uvicorn.loops.auto",
        "--hidden-import=uvicorn.protocols",
        "--hidden-import=uvicorn.protocols.http",
        "--hidden-import=uvicorn.protocols.http.auto",
        "--hidden-import=uvicorn.protocols.websockets",
        "--hidden-import=uvicorn.protocols.websockets.auto",
        "--hidden-import=uvicorn.lifespans",
        "--hidden-import=uvicorn.lifespans.auto",
        "--hidden-import=uvicorn.lifespans.on",
        "--hidden-import=requests",
        "--hidden-import=pydantic",
        "--hidden-import=fastapi",
        "--hidden-import=jinja2",
        "--hidden-import=multipart",
        "--hidden-import=python_multipart",
        "--hidden-import=sqlite3",
        "--hidden-import=email.mime.multipart",
        "--hidden-import=email.mime.text",
        "--hidden-import=email.mime.application",
        "run.py"
    ]

    print("Ejecutando PyInstaller...")
    res = subprocess.run(cmd)
    
    if res.returncode == 0:
        exe_path = os.path.join(dist_dir, f"{exe_name}.exe")
        size_mb = round(os.path.getsize(exe_path) / (1024 * 1024), 2) if os.path.exists(exe_path) else 0
        print("\n====================================================")
        print(f"   ¡COMPILACIÓN EXITOSA DE {exe_name}.exe!")
        print(f"   Ubicación: {exe_path}")
        print(f"   Tamaño: {size_mb} MB")
        print("====================================================")

        if is_beta:
            # Preparar carpeta de entorno beta aislada
            beta_dir = os.path.join(project_root, "entorno_beta")
            os.makedirs(beta_dir, exist_ok=True)
            beta_exe = os.path.join(beta_dir, f"{exe_name}.exe")
            shutil.copy2(exe_path, beta_exe)

            # Carpetas de datos para el entorno beta
            beta_data = os.path.join(beta_dir, "data")
            os.makedirs(os.path.join(beta_data, "backups"), exist_ok=True)
            os.makedirs(os.path.join(beta_data, "pdfs", "comprobantes"), exist_ok=True)
            os.makedirs(os.path.join(beta_data, "pdfs", "comandas"), exist_ok=True)
            os.makedirs(os.path.join(beta_data, "xmls"), exist_ok=True)

            # Archivo version.json configurado como BETA
            with open(os.path.join(beta_data, "version.json"), "w", encoding="utf-8") as vf:
                json.dump({
                    "version": "2.2.0-beta",
                    "channel": "beta",
                    "repo": "TU_USUARIO/pos-beta-releases",
                    "updated_at": ""
                }, vf, indent=2)

            # Copiar base de datos si existe para tener el menú listo en las pruebas
            db_source = os.path.join(project_root, "pizzeria.db")
            db_dest = os.path.join(beta_dir, "pizzeria.db")
            if os.path.exists(db_source) and not os.path.exists(db_dest):
                shutil.copy2(db_source, db_dest)
                print(f"[OK] Base de datos de prueba copiada a: {db_dest}")

            # Crear lanzador iniciar_beta.bat
            bat_path = os.path.join(beta_dir, "iniciar_beta.bat")
            with open(bat_path, "w", encoding="utf-8") as bf:
                bf.write('@echo off\n')
                bf.write('title PizzaPOS Pro - ENTORNO BETA (PRUEBAS)\n')
                bf.write('echo ========================================================\n')
                bf.write('echo    INICIANDO PIZZAPOS PRO - ENTORNO BETA (PRUEBAS)\n')
                bf.write('echo    Canal: https://github.com/TU_USUARIO/pos-beta-releases\n')
                bf.write('echo ========================================================\n')
                bf.write('cd /d "%~dp0"\n')
                bf.write('start "" "PizzaPOS_Beta.exe"\n')

            print("\n" + "=" * 68)
            print("   ENTORNO BETA AISLADO PREPARADO CON EXITO:")
            print("=" * 68)
            print(f"[CARPETA]    {beta_dir}")
            print(f"[EJECUTABLE] {beta_exe}")
            print(f"[LANZADOR]   {bat_path}")
            print("=" * 68)
    else:
        print(f"\n[ERROR] Falló la compilación con código {res.returncode}")

if __name__ == "__main__":
    is_beta = "--beta" in sys.argv or "-b" in sys.argv
    build(is_beta=is_beta)
