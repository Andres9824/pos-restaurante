import base64
import os
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from typing import Optional

# Clave maestra de la aplicación: se lee del entorno (ver .env.example).
# Cambia ambos valores en tu instalación; si los cambias después, los datos ya cifrados no se podrán leer.
_APP_SALT = os.environ.get("POS_APP_SALT", "cambia-esta-sal").encode()
_APP_SECRET = os.environ.get("POS_APP_SECRET", "cambia-este-secreto").encode()

def _get_fernet() -> Fernet:
    """Deriva una clave Fernet de 32 bytes usando PBKDF2HMAC con SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_APP_SALT,
        iterations=100000,
    )
    key = base64.urlsafe_b64encode(kdf.derive(_APP_SECRET))
    return Fernet(key)

_cipher = _get_fernet()

def encrypt_value(text: Optional[str]) -> str:
    """
    Cifra un valor de texto plano y le agrega el prefijo 'enc:'.
    Si el valor ya está cifrado o es nulo/vacío, lo retorna adecuadamente.
    """
    if text is None:
        return ""
    text_str = str(text).strip()
    if not text_str:
        return ""
    if text_str.startswith("enc:"):
        return text_str # Ya cifrado

    encrypted_bytes = _cipher.encrypt(text_str.encode("utf-8"))
    return f"enc:{encrypted_bytes.decode('utf-8')}"


def decrypt_value(text: Optional[str]) -> str:
    """
    Descifra un valor cifrado con prefijo 'enc:'.
    Si no tiene el prefijo 'enc:', asume texto plano heredado y lo retorna intacto.
    """
    if text is None:
        return ""
    text_str = str(text).strip()
    if not text_str:
        return ""
    if not text_str.startswith("enc:"):
        return text_str # Texto plano

    try:
        raw_cipher = text_str[4:] # Quitar 'enc:'
        decrypted_bytes = _cipher.decrypt(raw_cipher.encode("utf-8"))
        return decrypted_bytes.decode("utf-8")
    except Exception as e:
        print(f"Aviso al descifrar valor sensible: {e}")
        return ""


def migrate_sensitive_settings():
    """
    Revisa la tabla de settings y cifra en disco cualquier credencial sensible
    (sri_signature_password, smtp_password, admin_pin) que aún esté en texto plano.
    """
    from app.database import query_all, execute_query
    
    sensitive_keys = ["sri_signature_password", "smtp_password", "admin_pin"]
    for key in sensitive_keys:
        rows = query_all("SELECT key, value FROM settings WHERE key = ?", (key,))
        if rows:
            val = rows[0]["value"]
            if val and not str(val).startswith("enc:"):
                enc_val = encrypt_value(str(val))
                execute_query("UPDATE settings SET value = ? WHERE key = ?", (enc_val, key))
