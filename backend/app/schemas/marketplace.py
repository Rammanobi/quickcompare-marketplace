"""Pydantic request/response models for the marketplace API, plus ORM -> schema mappers.

Money is a Decimal serialised as a string with 2 decimals ("34.00").
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator, model_validator

from app.models import (
    Cart,
    Order,
    OrderItem,
    Product,
    User,
    Vendor,
    VendorOrder,
)

Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]
Rate = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]

T = TypeVar("T")

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------- auth ---------------------------


def _lower(v: str) -> str:
    return v.strip().lower()


def _strip(v):
    return v.strip() if isinstance(v, str) else v


class RegisterIn(BaseModel):
    email: Annotated[str, Field(pattern=EMAIL_PATTERN, max_length=255)]
    password: Annotated[str, Field(min_length=8, max_length=128)]
    full_name: Annotated[str, Field(min_length=1, max_length=120)]

    @field_validator("email", mode="before")
    @classmethod
    def _norm(cls, v):
        return _lower(v) if isinstance(v, str) else v

    @field_validator("full_name", mode="before")
    @classmethod
    def _strip_name(cls, v):
        return v.strip() if isinstance(v, str) else v


class RegisterVendorIn(RegisterIn):
    business_name: Annotated[str, Field(min_length=2, max_length=160)]

    @field_validator("business_name", mode="before")
    @classmethod
    def _strip_business(cls, v):
        return v.strip() if isinstance(v, str) else v
    phone: Annotated[str | None, Field(max_length=20)] = None
    gstin: Annotated[str | None, Field(max_length=15)] = None


class LoginIn(BaseModel):
    email: str
    password: str

    @field_validator("email", mode="before")
    @classmethod
    def _norm(cls, v):
        return _lower(v) if isinstance(v, str) else v


class UserOut(Out):
    id: int
    email: str
    full_name: str
    role: str


class VendorOut(Out):
    id: int
    business_name: str
    slug: str
    status: str
    phone: str | None
    gstin: str | None
    commission_rate: Rate | None
    rejection_reason: str | None
    created_at: datetime
    email: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MeOut(UserOut):
    vendor: VendorOut | None = None


def user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, full_name=u.full_name, role=u.role.value)


def vendor_out(v: Vendor) -> VendorOut:
    return VendorOut(
        id=v.id, business_name=v.business_name, slug=v.slug, status=v.status.value,
        phone=v.phone, gstin=v.gstin, commission_rate=v.commission_rate,
        rejection_reason=v.rejection_reason, created_at=v.created_at, email=v.user.email,
    )


# ------------------------------------------------------------ catalog ---------------------------


class CategoryOut(Out):
    id: int
    name: str
    slug: str
    parent_id: int | None
    commission_rate: Rate


class CategoryRef(Out):
    id: int
    name: str
    slug: str


class VendorRef(Out):
    id: int
    business_name: str
    slug: str


class ProductOut(Out):
    id: int
    name: str
    slug: str
    description: str | None
    brand: str | None
    unit_label: str | None
    image_url: str | None
    price: Money
    mrp: Money
    discount_pct: int
    stock: int
    in_stock: bool
    is_active: bool
    category: CategoryRef
    vendor: VendorRef


def product_out(p: Product) -> ProductOut:
    stock = p.inventory.stock if p.inventory else 0
    discount = 0
    if p.mrp and p.mrp > 0 and p.price < p.mrp:
        discount = int(((p.mrp - p.price) / p.mrp * 100).quantize(Decimal("1")))
    return ProductOut(
        id=p.id, name=p.name, slug=p.slug, description=p.description, brand=p.brand,
        unit_label=p.unit_label, image_url=p.image_url, price=p.price, mrp=p.mrp,
        discount_pct=discount, stock=stock, in_stock=stock > 0, is_active=p.is_active,
        category=CategoryRef.model_validate(p.category),
        vendor=VendorRef.model_validate(p.vendor),
    )


# --------------------------------------------------------------- cart ---------------------------


class CartAddIn(BaseModel):
    product_id: int
    qty: Annotated[int, Field(ge=1, le=50)]


class CartQtyIn(BaseModel):
    qty: Annotated[int, Field(ge=1, le=50)]


class CartItemOut(BaseModel):
    id: int
    product: ProductOut
    qty: int
    line_total: Money


class CartOut(BaseModel):
    id: int
    items: list[CartItemOut]
    items_total: Money
    item_count: int


def cart_out(c: Cart) -> CartOut:
    items = [
        CartItemOut(id=i.id, product=product_out(i.product), qty=i.qty,
                    line_total=i.product.price * i.qty)
        for i in c.items
    ]
    return CartOut(
        id=c.id, items=items,
        items_total=sum((i.line_total for i in items), Decimal("0")),
        item_count=sum(i.qty for i in items),
    )


# ------------------------------------------------------------- orders ---------------------------


class CheckoutIn(BaseModel):
    shipping_address: Annotated[str, Field(min_length=10, max_length=1000)]
    payment_method: Literal["mock"] = "mock"

    @field_validator("shipping_address", mode="before")
    @classmethod
    def _strip_address(cls, v):
        return v.strip() if isinstance(v, str) else v


class OrderItemOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    unit_price: Money
    qty: int
    line_total: Money


class VendorRefName(BaseModel):
    id: int
    business_name: str


class VendorOrderOut(BaseModel):
    id: int
    vendor: VendorRefName
    status: str
    subtotal: Money
    commission_total: Money
    gst_on_commission: Money
    payout_amount: Money
    settlement_status: str
    items: list[OrderItemOut]


class VendorOrderListOut(VendorOrderOut):
    order_id: int
    created_at: datetime
    shipping_address: str
    customer_name: str


class PaymentOut(BaseModel):
    provider: str
    status: str
    amount: Money
    provider_ref: str | None


class OrderOut(BaseModel):
    id: int
    status: str
    items_total: Money
    grand_total: Money
    shipping_address: str
    created_at: datetime
    payment: PaymentOut | None
    vendor_orders: list[VendorOrderOut]


class AdminOrderOut(OrderOut):
    customer_email: str


def _item_out(i: OrderItem) -> OrderItemOut:
    return OrderItemOut(id=i.id, product_id=i.product_id, product_name=i.product_name,
                        unit_price=i.unit_price, qty=i.qty, line_total=i.line_total)


def vendor_order_out(vo: VendorOrder) -> VendorOrderOut:
    return VendorOrderOut(**_vo_fields(vo))


def _vo_fields(vo: VendorOrder) -> dict:
    return dict(
        id=vo.id, vendor=VendorRefName(id=vo.vendor.id, business_name=vo.vendor.business_name),
        status=vo.status.value, subtotal=vo.subtotal, commission_total=vo.commission_total,
        gst_on_commission=vo.gst_on_commission, payout_amount=vo.payout_amount,
        settlement_status=vo.settlement_status.value,
        items=[_item_out(i) for i in vo.items],
    )


def vendor_order_list_out(vo: VendorOrder) -> VendorOrderListOut:
    return VendorOrderListOut(
        **_vo_fields(vo), order_id=vo.order_id, created_at=vo.order.created_at,
        shipping_address=vo.order.shipping_address, customer_name=vo.order.user.full_name,
    )


def _order_fields(o: Order) -> dict:
    pay = o.payments[0] if o.payments else None
    return dict(
        id=o.id, status=o.status.value, items_total=o.items_total, grand_total=o.grand_total,
        shipping_address=o.shipping_address, created_at=o.created_at,
        payment=PaymentOut(provider=pay.provider, status=pay.status.value, amount=pay.amount,
                           provider_ref=pay.provider_ref) if pay else None,
        vendor_orders=[vendor_order_out(vo) for vo in o.vendor_orders],
    )


def order_out(o: Order) -> OrderOut:
    return OrderOut(**_order_fields(o))


def admin_order_out(o: Order) -> AdminOrderOut:
    return AdminOrderOut(**_order_fields(o), customer_email=o.user.email)


# ------------------------------------------------------------- vendor ---------------------------


# Upper bounds keep an order total (price x qty 50 x lines) inside NUMERIC(12,2) and stock
# inside a Postgres integer.
MAX_PRICE = Decimal("1000000")
MAX_STOCK = 1_000_000


class ProductCreateIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=200)]
    category_id: int
    price: Annotated[Decimal, Field(gt=0, le=MAX_PRICE, max_digits=12, decimal_places=2)]
    mrp: Annotated[Decimal, Field(gt=0, le=MAX_PRICE, max_digits=12, decimal_places=2)]
    stock: Annotated[int, Field(ge=0, le=MAX_STOCK)]
    description: str | None = None
    brand: Annotated[str | None, Field(max_length=80)] = None
    unit_label: Annotated[str | None, Field(max_length=40)] = None
    image_url: Annotated[str | None, Field(max_length=500)] = None

    _strip_name = field_validator("name", mode="before")(_strip)

    @model_validator(mode="after")
    def _price_le_mrp(self):
        if self.price > self.mrp:
            raise ValueError("price must not exceed mrp")
        return self


class ProductPatchIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=200)] | None = None
    category_id: int | None = None
    price: Annotated[Decimal, Field(gt=0, le=MAX_PRICE, max_digits=12, decimal_places=2)] | None = (
        None)
    mrp: Annotated[Decimal, Field(gt=0, le=MAX_PRICE, max_digits=12, decimal_places=2)] | None = (
        None)
    description: str | None = None
    brand: Annotated[str | None, Field(max_length=80)] = None
    unit_label: Annotated[str | None, Field(max_length=40)] = None
    image_url: Annotated[str | None, Field(max_length=500)] = None
    is_active: bool | None = None

    _strip_name = field_validator("name", mode="before")(_strip)


class InventoryIn(BaseModel):
    stock: Annotated[int, Field(ge=0, le=MAX_STOCK)]


class StatusIn(BaseModel):
    status: Literal["pending", "accepted", "shipped", "delivered", "cancelled"]


class VendorSummaryOut(BaseModel):
    gross_sales: Money
    commission: Money
    gst_on_commission: Money
    payout_due: Money
    payout_settled: Money
    orders_count: int
    products_count: int
    low_stock_count: int


# -------------------------------------------------------------- admin ---------------------------


class RejectIn(BaseModel):
    reason: Annotated[str, Field(min_length=3, max_length=500)]


class CategoryCreateIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=100)]
    parent_id: int | None = None
    commission_rate: Annotated[Decimal, Field(ge=0, le=50, max_digits=5, decimal_places=2)]

    _strip_name = field_validator("name", mode="before")(_strip)


class CategoryPatchIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=100)] | None = None
    commission_rate: (
        Annotated[Decimal, Field(ge=0, le=50, max_digits=5, decimal_places=2)] | None
    ) = None

    _strip_name = field_validator("name", mode="before")(_strip)


class AdminProductPatchIn(BaseModel):
    is_active: bool


class SettlementOut(BaseModel):
    vendor: VendorRefName
    orders: int
    gross_sales: Money
    commission: Money
    gst_on_commission: Money
    payout_due: Money
    payout_settled: Money


class MarkPaidOut(BaseModel):
    settled_count: int
    amount: Money
