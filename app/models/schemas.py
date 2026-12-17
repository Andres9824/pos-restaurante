from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

class OrderItemModifierCreate(BaseModel):
    modifier_id: Optional[int] = None
    name: str
    price: float

class OrderItemCreate(BaseModel):
    product_id: int
    variant_id: Optional[int] = None
    is_half_and_half: bool = False
    half_product_id: Optional[int] = None
    half_variant_id: Optional[int] = None
    flavor_details: Optional[str] = None # JSON o texto con combinación de hasta 4 sabores
    is_custom_combo: bool = False
    quantity: int = 1
    unit_price: float
    total_price: float
    notes: Optional[str] = ""
    modifiers: List[OrderItemModifierCreate] = []

class OrderCreate(BaseModel):
    order_type: str # 'LOCAL', 'TAKEOUT', 'DELIVERY'
    table_number: Optional[str] = None
    invoice_type: Optional[str] = "CONSUMIDOR_FINAL" # 'CONSUMIDOR_FINAL', 'FACTURA'
    customer_id: Optional[int] = None
    customer_name: Optional[str] = "CONSUMIDOR FINAL"
    customer_identification: Optional[str] = "9999999999999"
    customer_email: Optional[str] = ""
    customer_phone: Optional[str] = None
    customer_address: Optional[str] = None
    customer_reference: Optional[str] = None
    payment_method: str = "EFECTIVO"
    payment_status: Optional[str] = "PAID" # 'PAID', 'PENDING'
    payment_mode: Optional[str] = "INMEDIATO" # 'INMEDIATO', 'AL_SALIR'
    subtotal: float
    tax_amount: float = 0.0 # IVA incluido en precios
    discount: float = 0.0
    delivery_fee: float = 0.0
    total: float
    cash_received: float = 0.0
    change_returned: float = 0.0
    mix_cash: float = 0.0       # Pago mixto: parte en efectivo
    mix_card: float = 0.0       # Pago mixto: parte con tarjeta
    mix_transfer: float = 0.0   # Pago mixto: parte por transferencia / DeUna
    notes: Optional[str] = ""
    items: List[OrderItemCreate]

class OrderPayRequest(BaseModel):
    payment_method: str = "EFECTIVO"
    cash_received: float = 0.0
    change_returned: float = 0.0
    mix_cash: float = 0.0       # Pago mixto: parte en efectivo
    mix_card: float = 0.0       # Pago mixto: parte con tarjeta
    mix_transfer: float = 0.0   # Pago mixto: parte por transferencia / DeUna
    invoice_type: Optional[str] = "CONSUMIDOR_FINAL"
    customer_identification: Optional[str] = "9999999999999"
    customer_name: Optional[str] = "CONSUMIDOR FINAL"
    customer_email: Optional[str] = ""
    customer_phone: Optional[str] = ""
    customer_address: Optional[str] = ""
    customer_reference: Optional[str] = ""
    notes: Optional[str] = ""

class OrderSplitPayRequest(BaseModel):
    item_ids: List[int]
    payment_method: str = "EFECTIVO"
    cash_received: float = 0.0
    change_returned: float = 0.0
    mix_cash: float = 0.0       # Pago mixto: parte en efectivo
    mix_card: float = 0.0       # Pago mixto: parte con tarjeta
    mix_transfer: float = 0.0   # Pago mixto: parte por transferencia / DeUna
    invoice_type: Optional[str] = "CONSUMIDOR_FINAL"
    customer_identification: Optional[str] = "9999999999999"
    customer_name: Optional[str] = "CONSUMIDOR FINAL"
    customer_email: Optional[str] = ""
    customer_phone: Optional[str] = ""
    customer_address: Optional[str] = ""
    customer_reference: Optional[str] = ""
    notes: Optional[str] = ""

class OrderAddItemsRequest(BaseModel):
    items: List[OrderItemCreate]
    notes: Optional[str] = ""

class OrderStatusUpdate(BaseModel):
    status: str # 'PENDING', 'KITCHEN', 'READY', 'DELIVERED', 'CANCELLED'

class CashOpenRequest(BaseModel):
    initial_amount: float
    notes: Optional[str] = ""

class CashMovementRequest(BaseModel):
    type: str # 'INGRESO', 'EGRESO'
    amount: float
    reason: str

class CashCloseRequest(BaseModel):
    final_cash_amount: float
    notes: Optional[str] = ""

class CustomerCreate(BaseModel):
    name: str
    phone: Optional[str] = ""
    identification: Optional[str] = ""
    email: Optional[str] = ""
    address: Optional[str] = ""
    reference: Optional[str] = ""
    notes: Optional[str] = ""

class InventoryItemCreate(BaseModel):
    name: str
    category: str
    unit: str = "UNIDADES"
    current_stock: float = 0.0
    min_stock: float = 5.0
    cost_price: float = 0.0

class InventoryStockAdjust(BaseModel):
    inventory_item_id: int
    movement_type: str # 'ENTRADA', 'SALIDA', 'AJUSTE'
    quantity: float
    reason: Optional[str] = ""

class VariantItem(BaseModel):
    id: Optional[int] = None
    size_name: str
    portions: int = 1
    price: float

class ProductSaveRequest(BaseModel):
    id: Optional[int] = None
    category_id: int
    name: str
    description: Optional[str] = ""
    is_pizza: bool = False
    is_active: bool = True
    variants: List[VariantItem] = []

class ModifierSaveRequest(BaseModel):
    id: Optional[int] = None
    name: str
    category: str = "TOPPING"
    price_personal: Optional[float] = None
    price_mediana: Optional[float] = None
    price_familiar: Optional[float] = None
    price_gigante: Optional[float] = None
    price: Optional[float] = 1.50
    is_active: bool = True
