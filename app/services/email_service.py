import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from typing import Dict, Any, Optional
from datetime import datetime

from app.database import query_one, query_all, execute_query, get_db

def get_email_settings() -> Dict[str, Any]:
    """Obtiene la configuración SMTP almacenada en settings con contraseñas descifradas."""
    from app.services.crypto_service import decrypt_value
    rows = query_all("SELECT key, value FROM settings WHERE key LIKE 'smtp_%' OR key LIKE 'business_%' OR key LIKE 'sri_%' OR key LIKE 'tax_%'")
    settings = {r["key"]: r["value"] for r in rows}
    if "smtp_password" in settings:
        settings["smtp_password"] = decrypt_value(settings["smtp_password"])
    return settings


def build_invoice_html_template(order: dict, items: list, settings: dict) -> str:
    """
    Genera una plantilla HTML profesional y fiel a la estructura oficial del RIDE del SRI de Ecuador.
    """
    business_name = settings.get("business_name", "Nombre del Propietario")
    business_ruc = settings.get("business_ruc", "0000000000001")
    business_phone = settings.get("business_phone", "0990000000")
    business_address = settings.get("business_address", "Av. Principal 123 y Calle Secundaria")
    slogan = settings.get("business_slogan", "Sabor de la casa")
    footer_text = settings.get("receipt_footer", "¡Gracias por visitar Mi Restaurante!\nSabor de la casa")
    regime = settings.get("sri_regime", "CONTRIBUYENTE RÉGIMEN RIMPE")
    obligado = settings.get("sri_obligado_contabilidad", "NO")
    
    currency = settings.get("currency_symbol", "$")
    customer_name = (order.get("customer_name") or "CONSUMIDOR FINAL") if (order.get("invoice_type") or "").upper() == "FACTURA" else "CONSUMIDOR FINAL"
    customer_ident = order.get("customer_identification") or "9999999999999"
    customer_phone = order.get("customer_phone") or ""
    customer_email = order.get("customer_email") or ""
    customer_addr = order.get("customer_address") or "N/A"

    order_num = order.get("order_number", 1)
    seq_num = order.get("sri_sequential") or order_num
    from app.services.sri_service import invoice_number_for
    invoice_num_formatted = invoice_number_for(order, settings)
    
    auth_num = order.get("sri_authorization_number") or "En proceso de autorización"
    auth_date = order.get("sri_authorization_date") or order.get("created_at") or datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    access_key = order.get("sri_access_key") or "N/A"
    
    amb_val = str(settings.get("sri_environment", "1")).strip()
    amb_label = "PRODUCCIÓN" if amb_val == "2" else "PRUEBAS"

    tax_rate = float(settings.get("tax_rate", 15.0))
    total = float(order.get("total", 0.0))
    subtotal_con_iva = total / (1 + (tax_rate / 100))
    tax_amount = total - subtotal_con_iva
    discount = float(order.get("discount", 0.0))
    
    # Filas de productos
    items_html = ""
    for idx, it in enumerate(items):
        p_name = it.get("product_name", "Producto")
        v_name = it.get("variant_name") or ""
        qty = it.get("quantity", 1)
        total_p = float(it.get("total_price", 0.0))
        total_p_sin_iva = total_p / (1 + (tax_rate / 100))
        unit_p_sin_iva = total_p_sin_iva / max(1, qty)
        
        desc = f"<strong>{p_name}</strong>"
        if v_name:
            desc += f" ({v_name})"
        if it.get("flavor_details"):
            desc += f"<br><span style='color: #6b7280; font-size: 11px;'>Sabores: {it['flavor_details']}</span>"
        if it.get("notes"):
            desc += f"<br><span style='color: #d97706; font-size: 11px;'>Nota: {it['notes']}</span>"
            
        items_html += f"""
        <tr style="border-bottom: 1px solid #e5e7eb;">
            <td style="padding: 8px 6px; font-size: 12px; color: #374151; font-family: monospace;">PZ-{it.get('product_id', idx+1):02d}</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #111827; text-align: center; font-weight: bold;">{qty}</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #111827;">{desc}</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #374151; text-align: right;">{currency}{unit_p_sin_iva:.2f}</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #374151; text-align: right;">{currency}0.00</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #111827; text-align: right; font-weight: bold;">{currency}{total_p_sin_iva:.2f}</td>
        </tr>
        """

    # Detalle de Servicio de Entrega (Delivery) si aplica
    deliv_fee = float(order.get("delivery_fee", 0.0) or 0.0)
    if deliv_fee > 0:
        deliv_sin_iva = deliv_fee / (1 + (tax_rate / 100))
        items_html += f"""
        <tr style="border-bottom: 1px solid #e5e7eb;">
            <td style="padding: 8px 6px; font-size: 12px; color: #374151; font-family: monospace;">SRV-DELIV</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #111827; text-align: center; font-weight: bold;">1</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #111827;"><strong>Servicio de Entrega a Domicilio (Delivery)</strong></td>
            <td style="padding: 8px 6px; font-size: 12px; color: #374151; text-align: right;">{currency}{deliv_sin_iva:.2f}</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #374151; text-align: right;">{currency}0.00</td>
            <td style="padding: 8px 6px; font-size: 12px; color: #111827; text-align: right; font-weight: bold;">{currency}{deliv_sin_iva:.2f}</td>
        </tr>
        """

    pay_method = order.get("payment_method", "EFECTIVO")
    pay_label = "OTROS CON UTILIZACION DEL SISTEMA FINANCIERO" if pay_method in ["TRANSFERENCIA", "TARJETA", "TARJETA_DEBITO"] else "SIN UTILIZACION DEL SISTEMA FINANCIERO"

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Factura Electrónica Nº {invoice_num_formatted} - {business_name}</title>
</head>
<body style="margin: 0; padding: 0; background-color: #f3f4f6; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
    <table border="0" cellpadding="0" cellspacing="0" width="100%" style="background-color: #f3f4f6; padding: 25px 10px;">
        <tr>
            <td align="center">
                <!-- Contenedor Principal RIDE -->
                <table border="0" cellpadding="0" cellspacing="0" width="100%" style="max-width: 680px; background-color: #ffffff; border-radius: 16px; overflow: hidden; box-shadow: 0 4px 15px rgba(0,0,0,0.06); border: 1px solid #e5e7eb;">
                    
                    <!-- ENCABEZADO 2 CUADROS SRI -->
                    <tr>
                        <td style="padding: 20px 20px 10px 20px;">
                            <table width="100%" border="0" cellpadding="0" cellspacing="0">
                                <tr>
                                    <!-- Cuadro Izquierdo: Emisor -->
                                    <td width="48%" valign="top" style="border: 1px solid #9ca3af; border-radius: 10px; padding: 14px; background: #ffffff;">
                                        <div style="font-size: 22px; margin-bottom: 2px;">🍕</div>
                                        <h2 style="margin: 0 0 4px 0; font-size: 15px; font-weight: 900; color: #111827;">{business_name.upper()}</h2>
                                        <p style="margin: 0 0 8px 0; font-size: 11px; color: #6b7280; font-style: italic;">{slogan}</p>
                                        <hr style="border: 0; border-top: 1px solid #e5e7eb; margin: 8px 0;">
                                        <p style="margin: 0 0 3px 0; font-size: 11px; color: #374151;"><strong>Dir. Matriz:</strong> {business_address}</p>
                                        <p style="margin: 0 0 3px 0; font-size: 11px; color: #374151;"><strong>Dir. Sucursal:</strong> {business_address}</p>
                                        <p style="margin: 0 0 3px 0; font-size: 11px; color: #374151;"><strong>OBLIGADO A LLEVAR CONTABILIDAD:</strong> {obligado}</p>
                                        {f'<p style="margin: 0; font-size: 11px; color: #374151;"><strong>RÉGIMEN:</strong> {regime}</p>' if (regime and str(regime).upper().strip() not in ['GENERAL', 'REGIMEN GENERAL', 'RÉGIMEN GENERAL', 'NO', '']) else ''}
                                    </td>
                                    
                                    <td width="4%">&nbsp;</td>

                                    <!-- Cuadro Derecho: Fiscal & SRI -->
                                    <td width="48%" valign="top" style="border: 1px solid #9ca3af; border-radius: 10px; padding: 14px; background: #fafaf9;">
                                        <p style="margin: 0 0 2px 0; font-size: 13px; font-weight: bold; color: #111827;">R.U.C.: {business_ruc}</p>
                                        <h1 style="margin: 0 0 2px 0; font-size: 18px; font-weight: 900; color: #d97706;">FACTURA</h1>
                                        <p style="margin: 0 0 6px 0; font-size: 13px; font-weight: bold; color: #111827;">No. {invoice_num_formatted}</p>
                                        <hr style="border: 0; border-top: 1px solid #e5e7eb; margin: 6px 0;">
                                        <p style="margin: 0 0 2px 0; font-size: 10px; font-weight: bold; color: #374151;">NÚMERO DE AUTORIZACIÓN:</p>
                                        <p style="margin: 0 0 4px 0; font-size: 9.5px; font-family: monospace; color: #059669; font-weight: bold; word-break: break-all;">{auth_num}</p>
                                        <p style="margin: 0 0 2px 0; font-size: 10px; color: #374151;"><strong>FECHA AUTORIZACIÓN:</strong> {auth_date}</p>
                                        <p style="margin: 0 0 4px 0; font-size: 10px; color: #374151;"><strong>AMBIENTE:</strong> {amb_label} &nbsp;|&nbsp; <strong>EMISIÓN:</strong> NORMAL</p>
                                        <p style="margin: 0 0 2px 0; font-size: 10px; font-weight: bold; color: #374151;">CLAVE DE ACCESO:</p>
                                        <p style="margin: 0; font-size: 9px; font-family: monospace; color: #4b5563; word-break: break-all;">{access_key}</p>
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <!-- CUADRO COMPRADOR -->
                    <tr>
                        <td style="padding: 0 20px 10px 20px;">
                            <div style="border: 1px solid #9ca3af; border-radius: 8px; padding: 10px 14px; background-color: #ffffff;">
                                <table width="100%" border="0" cellpadding="0" cellspacing="0">
                                    <tr>
                                        <td style="font-size: 11.5px; color: #374151; padding-bottom: 4px;"><strong>Razón Social:</strong> {customer_name}</td>
                                        <td style="font-size: 11.5px; color: #374151; text-align: right; padding-bottom: 4px;"><strong>Identificación:</strong> {customer_ident}</td>
                                    </tr>
                                    <tr>
                                        <td style="font-size: 11.5px; color: #374151; padding-bottom: 4px;"><strong>Fecha Emisión:</strong> {auth_date}</td>
                                        <td style="font-size: 11.5px; color: #374151; text-align: right; padding-bottom: 4px;"><strong>Guía Remisión:</strong> N/A</td>
                                    </tr>
                                    <tr>
                                        <td colspan="2" style="font-size: 11.5px; color: #374151;"><strong>Dirección:</strong> {customer_addr}</td>
                                    </tr>
                                </table>
                            </div>
                        </td>
                    </tr>

                    <!-- TABLA DETALLE DE PRODUCTOS -->
                    <tr>
                        <td style="padding: 0 20px 10px 20px;">
                            <table width="100%" border="0" cellpadding="0" cellspacing="0" style="border-collapse: collapse; border: 1px solid #9ca3af; border-radius: 8px; overflow: hidden;">
                                <thead>
                                    <tr style="background-color: #f3f4f6; border-bottom: 1px solid #9ca3af;">
                                        <th style="padding: 8px 6px; font-size: 11px; color: #111827; text-align: left;">Cod.</th>
                                        <th style="padding: 8px 6px; font-size: 11px; color: #111827; text-align: center; width: 40px;">Cant.</th>
                                        <th style="padding: 8px 6px; font-size: 11px; color: #111827; text-align: left;">Descripción</th>
                                        <th style="padding: 8px 6px; font-size: 11px; color: #111827; text-align: right; width: 75px;">P. Unit</th>
                                        <th style="padding: 8px 6px; font-size: 11px; color: #111827; text-align: right; width: 60px;">Dscto</th>
                                        <th style="padding: 8px 6px; font-size: 11px; color: #111827; text-align: right; width: 75px;">Total</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {items_html}
                                </tbody>
                            </table>
                        </td>
                    </tr>

                    <!-- SECCIÓN INFERIOR: INFORMACIÓN ADICIONAL + TOTALES SRI -->
                    <tr>
                        <td style="padding: 0 20px 20px 20px;">
                            <table width="100%" border="0" cellpadding="0" cellspacing="0">
                                <tr>
                                    <!-- Izquierda: Información Adicional y Forma de Pago -->
                                    <td width="52%" valign="top">
                                        <div style="border: 1px solid #9ca3af; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; background: #ffffff;">
                                            <h4 style="margin: 0 0 6px 0; font-size: 11.5px; font-weight: bold; color: #111827;">Información Adicional</h4>
                                            <p style="margin: 0 0 3px 0; font-size: 11px; color: #374151;"><strong>Email:</strong> {customer_email or 'correo@ejemplo.com'}</p>
                                            <p style="margin: 0; font-size: 11px; color: #374151;"><strong>Teléfono:</strong> {customer_phone or business_phone}</p>
                                        </div>

                                        <!-- Tabla Formas de Pago -->
                                        <div style="border: 1px solid #9ca3af; border-radius: 8px; overflow: hidden; background: #ffffff;">
                                            <table width="100%" border="0" cellpadding="0" cellspacing="0" style="border-collapse: collapse;">
                                                <tr style="background-color: #f3f4f6; border-bottom: 1px solid #9ca3af;">
                                                    <th style="padding: 6px; font-size: 10px; color: #111827; text-align: left;">Forma de Pago</th>
                                                    <th style="padding: 6px; font-size: 10px; color: #111827; text-align: right; width: 60px;">Valor</th>
                                                </tr>
                                                <tr>
                                                    <td style="padding: 6px; font-size: 9.5px; color: #374151;">{pay_label}</td>
                                                    <td style="padding: 6px; font-size: 10.5px; color: #111827; font-weight: bold; text-align: right;">{currency}{total:.2f}</td>
                                                </tr>
                                            </table>
                                        </div>
                                    </td>

                                    <td width="4%">&nbsp;</td>

                                    <!-- Derecha: Cuadro Oficial de Subtotales e Impuestos del SRI -->
                                    <td width="44%" valign="top">
                                        <div style="border: 1px solid #9ca3af; border-radius: 8px; overflow: hidden; background: #ffffff;">
                                            <table width="100%" border="0" cellpadding="0" cellspacing="0" style="border-collapse: collapse;">
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151; font-weight: bold;">SUBTOTAL {tax_rate:.0f}%</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace;">{currency}{subtotal_con_iva:.2f}</td>
                                                </tr>
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151;">SUBTOTAL 0%</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace;">{currency}0.00</td>
                                                </tr>
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151;">SUBTOTAL no objeto de IVA</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace;">{currency}0.00</td>
                                                </tr>
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151;">SUBTOTAL Exento de IVA</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace;">{currency}0.00</td>
                                                </tr>
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151; font-weight: bold;">SUBTOTAL SIN IMPUESTOS</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace; font-weight: bold;">{currency}{subtotal_con_iva:.2f}</td>
                                                </tr>
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151;">DESCUENTO</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace;">{currency}{discount:.2f}</td>
                                                </tr>
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151;">ICE</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace;">{currency}0.00</td>
                                                </tr>
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151; font-weight: bold;">IVA {tax_rate:.0f}%</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace; font-weight: bold;">{currency}{tax_amount:.2f}</td>
                                                </tr>
                                                <tr style="border-bottom: 1px solid #e5e7eb;">
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #374151;">PROPINA</td>
                                                    <td style="padding: 4px 8px; font-size: 10.5px; color: #111827; text-align: right; font-family: monospace;">{currency}0.00</td>
                                                </tr>
                                                <tr style="background-color: #fef3c7; border-top: 2px solid #d97706;">
                                                    <td style="padding: 7px 8px; font-size: 12px; color: #92400e; font-weight: 900;">VALOR TOTAL</td>
                                                    <td style="padding: 7px 8px; font-size: 13px; color: #b45309; font-weight: 900; text-align: right; font-family: monospace;">{currency}{total:.2f}</td>
                                                </tr>
                                            </table>
                                        </div>
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>

                    <!-- PIE DE TARJETA -->
                    <tr>
                        <td style="background-color: #fafaf9; border-top: 1px solid #e5e7eb; padding: 15px 20px; text-align: center;">
                            <p style="margin: 0 0 4px 0; font-size: 12px; font-weight: bold; color: #111827;">{footer_text}</p>
                            <p style="margin: 0; font-size: 10.5px; color: #9ca3af;">
                                Para pedidos y consultas: <strong>{business_phone}</strong> &nbsp;|&nbsp; Documento tributario emitido por PizzaPOS Pro con validez SRI.
                            </p>
                        </td>
                    </tr>

                </table>
            </td>
        </tr>
    </table>
</body>
</html>"""
    return html


def test_smtp_connection(to_email: str, custom_settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Envía un correo de prueba para validar que el servidor SMTP y credenciales funcionen correctamente.
    """
    settings = custom_settings or get_email_settings()
    host = settings.get("smtp_host", "smtp.gmail.com").strip()
    port = int(settings.get("smtp_port", 587))
    user = settings.get("smtp_user", "").strip()
    password = settings.get("smtp_password", "").strip().replace(" ", "")
    from_name = settings.get("smtp_from_name", "Mi Restaurante")
    
    if not user or not password:
        return {
            "success": False,
            "error": "Debes configurar el correo remitente y la contraseña de aplicación de Gmail primero."
        }
        
    if not to_email:
        to_email = user

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"🍕 Correo de Prueba - Facturación {from_name}"
        msg["From"] = f"{from_name} <{user}>"
        msg["To"] = to_email

        body_html = f"""
        <div style="font-family: sans-serif; padding: 20px; border: 1px solid #e7e5e4; border-radius: 12px; max-width: 500px; margin: 0 auto; background: #ffffff;">
            <h2 style="color: #059669; margin-top: 0;">✅ ¡Conexión SMTP Exitosa!</h2>
            <p style="color: #44403c; font-size: 14px; line-height: 1.5;">
                Este es un mensaje de prueba enviado desde <strong>{from_name}</strong> para verificar la conexión de envío de facturas electrónicas.
            </p>
            <hr style="border: 0; border-top: 1px solid #e7e5e4; margin: 15px 0;">
            <p style="font-size: 12px; color: #78716c; margin: 0;">
                • Remitente: <code>{user}</code><br>
                • Servidor: <code>{host}:{port}</code><br>
                • Destinatario de prueba: <code>{to_email}</code><br>
                • Fecha y Hora: <code>{datetime.now().strftime('%d/%m/%Y %H:%M:%S')}</code>
            </p>
        </div>
        """
        msg.attach(MIMEText(body_html, "html", "utf-8"))

        server = smtplib.SMTP(host, port, timeout=12)
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(user, password)
        server.sendmail(user, [to_email], msg.as_string())
        server.quit()

        return {
            "success": True,
            "message": f"Correo de prueba enviado exitosamente a {to_email}"
        }

    except smtplib.SMTPAuthenticationError:
        return {
            "success": False,
            "error": "Error de autenticación: Verifica tu correo de Gmail y la Contraseña de Aplicación de 16 caracteres."
        }
    except Exception as e:
        return {
            "success": False,
            "error": f"Fallo al conectar con el servidor SMTP: {str(e)}"
        }


def _read_document_bytes(row: Optional[dict]) -> bytes:
    if not row:
        return b""
    if row.get("file_path") and os.path.exists(row["file_path"]):
        with open(row["file_path"], "rb") as f:
            return f.read()
    return bytes(row["content"]) if row.get("content") else b""


def send_invoice_email(order_id: int, recipient_email: Optional[str] = None) -> Dict[str, Any]:
    """
    Envía la factura electrónica oficial (HTML RIDE + PDF RIDE A4 + XML firmado adjuntos) de una orden al cliente.
    """
    settings = get_email_settings()
    host = settings.get("smtp_host", "smtp.gmail.com").strip()
    port = int(settings.get("smtp_port", 587))
    user = settings.get("smtp_user", "").strip()
    password = settings.get("smtp_password", "").strip().replace(" ", "")
    from_name = settings.get("smtp_from_name", "Mi Restaurante")

    if not user or not password:
        return {
            "success": False,
            "error": "Configura el correo remitente y la contraseña de aplicación de Gmail en Ajustes."
        }

    order = query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not order:
        return {"success": False, "error": f"Orden #{order_id} no encontrada"}

    # Solo se envían comprobantes autorizados por el SRI
    if order.get("sri_status") != "AUTORIZADO":
        return {
            "success": False,
            "error": "El comprobante aún no está autorizado por el SRI. Reenvíalo desde Comprobantes y, cuando salga AUTORIZADO, podrás enviarlo por correo."
        }

    to_email = (recipient_email or order.get("customer_email") or "").strip()
    if not to_email:
        return {
            "success": False,
            "error": "La orden no tiene una dirección de correo electrónico registrada para el cliente."
        }

    items = query_all("""
        SELECT oi.*, p.name as product_name, pv.size_name as variant_name
        FROM order_items oi
        JOIN products p ON oi.product_id = p.id
        LEFT JOIN product_variants pv ON oi.variant_id = pv.id
        WHERE oi.order_id = ?
    """, (order_id,))

    # RIDE (factura A4) y XML autorizado: se toman del archivo o, si se borró, de la copia guardada en la base de datos
    from app.services.pdf_generator import generate_ride_pdf
    ride_row = query_one("SELECT file_path, content FROM order_documents WHERE order_id = ? AND doc_type = 'RIDE'", (order_id,))
    if not ride_row or not (ride_row.get("content") or (ride_row.get("file_path") and os.path.exists(ride_row["file_path"]))):
        generate_ride_pdf(order_id)
        ride_row = query_one("SELECT file_path, content FROM order_documents WHERE order_id = ? AND doc_type = 'RIDE'", (order_id,))
    pdf_bytes = _read_document_bytes(ride_row)

    xml_row = query_one("SELECT file_path, content FROM order_documents WHERE order_id = ? AND doc_type = 'XML_SRI'", (order_id,))
    xml_bytes = _read_document_bytes(xml_row)
    if not xml_bytes and order.get("sri_xml_path") and os.path.exists(order["sri_xml_path"]):
        with open(order["sri_xml_path"], "rb") as f:
            xml_bytes = f.read()

    from app.services.sri_service import invoice_number_for
    invoice_num_str = invoice_number_for(order, settings)

    try:
        msg = MIMEMultipart()
        msg["Subject"] = f"Comprobante Electrónico Factura Nº {invoice_num_str} - {from_name}"
        msg["From"] = f"{from_name} <{user}>"
        msg["To"] = to_email

        # 1. Cuerpo HTML RIDE
        html_content = build_invoice_html_template(order, items, settings)
        msg.attach(MIMEText(html_content, "html", "utf-8"))

        # 2. Adjuntar RIDE PDF A4 oficial
        if pdf_bytes:
            pdf_attachment = MIMEApplication(pdf_bytes, _subtype="pdf")
            pdf_attachment.add_header("Content-Disposition", "attachment", filename=f"Factura_{invoice_num_str}.pdf")
            msg.attach(pdf_attachment)

        # 3. Adjuntar XML autorizado
        if xml_bytes:
            xml_attachment = MIMEApplication(xml_bytes, _subtype="xml")
            xml_attachment.add_header("Content-Disposition", "attachment", filename=f"Factura_{invoice_num_str}.xml")
            msg.attach(xml_attachment)

        # Enviar vía SMTP TLS
        server = smtplib.SMTP(host, port, timeout=15)
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(user, password)
        server.sendmail(user, [to_email], msg.as_string())
        server.quit()

        return {
            "success": True,
            "message": f"Factura enviada exitosamente al correo {to_email}",
            "recipient": to_email
        }

    except smtplib.SMTPAuthenticationError:
        return {
            "success": False,
            "error": "Error de autenticación SMTP: Verifica tu contraseña de aplicación de 16 caracteres de Gmail."
        }
    except Exception as e:
        return {
            "success": False,
            "error": f"Fallo al enviar correo: {str(e)}"
        }
