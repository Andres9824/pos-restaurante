# PizzaPOS · Punto de venta para restaurantes con facturación electrónica SRI

Sistema de punto de venta para pizzerías y restaurantes pequeños en Ecuador: toma de pedidos (salón, para llevar y delivery), cocina, caja, inventario, clientes, reportes en Excel y **facturación electrónica del SRI** (XML firmado XAdES-BES, envío a recepción/autorización y RIDE en PDF).

> Plantilla pública. No incluye bases de datos, firmas electrónicas ni datos de clientes reales. Los datos de ejemplo (menú, negocio "Mi Restaurante", RUC `0000000000001`) son ficticios.

## Funciones

- Pedidos con variantes, modificadores y notas para cocina.
- Pantalla de cocina en tiempo real.
- Apertura y cierre de caja, movimientos y pagos mixtos (efectivo, tarjeta, transferencia).
- Facturación electrónica SRI: numeración por establecimiento/punto de emisión, firma XAdES-BES, ambiente de pruebas y producción.
- RIDE y ticket térmico en PDF, envío por correo (SMTP).
- Reportes de ventas exportables a Excel, respaldos automáticos de la base.
- Actualizador opcional que lee *releases* de GitHub.

## Tecnología

FastAPI · SQLite · HTML/JS (Tailwind) · ReportLab · `xades`/`xmlsig` para la firma · PyInstaller para el ejecutable de Windows.

## Cómo probarlo

```bash
python -m venv venv
venv\Scripts\activate          # en Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env         # y cambia POS_APP_SECRET / POS_APP_SALT
python run.py                  # abre http://127.0.0.1:8000
```

En Windows también puedes usar `iniciar_sistema.bat`.
La primera vez se crea `data/pizzeria.db` con un menú de ejemplo.
Usuario de prueba: `admin` / `admin123` (PIN `1234`). **Cámbialo antes de usarlo de verdad.**

Pruebas automáticas: `python -m unittest test_system`.

## Configurar tu negocio

1. En **Ajustes** cambia nombre, RUC, dirección, régimen y datos del ticket.
2. En **Facturación SRI** sube tu firma `.p12` (se guarda en `data/signatures/`, que nunca se versiona) y deja el ambiente en *Pruebas* hasta validar.
3. En **Correo** configura tu SMTP (con Gmail usa una contraseña de aplicación).
4. Si quieres usar el actualizador, cambia `TU_USUARIO/pos-releases` en `app/version.py`.

## Despliegue

- **PC del local:** `build_exe.py` genera un ejecutable con PyInstaller.
- **Nube:** `render.yaml` despliega en Render con un disco persistente en `/data` (define `DATABASE_PATH=/data/pizzeria.db` y las variables de `.env.example`).

## Estructura

```
app/
  main.py            arranque de FastAPI
  database.py        esquema SQLite y migraciones
  seed_data.py       datos iniciales ficticios
  routes/            API (pedidos, caja, SRI, reportes, ...)
  services/          SRI, PDF, correo, respaldos, cifrado
  static/ templates/ interfaz web
run.py               servidor local + navegador
test_system.py       pruebas de extremo a extremo
```

## Licencia

MIT. Más proyectos en [mi portafolio](https://andres-lema.pages.dev).