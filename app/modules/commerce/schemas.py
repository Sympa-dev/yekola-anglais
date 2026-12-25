from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class CommerceModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class CommercePage(CommerceModel):
    items: list[Any]
    total: int
    page: int
    page_size: int


class LibraryResourceCreate(CommerceModel):
    title: str = Field(min_length=1, max_length=255)
    subtitle: str | None = Field(default=None, max_length=500)
    description: str | None = None
    category: str = Field(min_length=1, max_length=100)
    level: str | None = Field(default=None, max_length=10)
    publisher_name: str | None = Field(default=None, max_length=200)
    price_usd: Decimal = Field(default=Decimal("0"), ge=0)
    pages: int | None = Field(default=None, ge=1)
    file_size_mb: Decimal | None = Field(default=None, ge=0)
    format: str = Field(default="PDF", max_length=32)
    isbn: str | None = Field(default=None, max_length=32)
    file_key: str | None = Field(default=None, max_length=512)
    image_url: str | None = Field(default=None, max_length=1000)
    cover_tone: str | None = Field(default=None, max_length=64)
    table_of_contents: list[dict[str, Any]] = Field(default_factory=list)
    sample_pages: list[dict[str, Any]] = Field(default_factory=list)
    featured: bool = False


class LibraryResourceRead(LibraryResourceCreate):
    id: UUID
    author_id: UUID | None = None
    rating: Decimal
    downloads_count: int
    status: str
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class LibraryResourceStatusUpdate(CommerceModel):
    status: Literal["published", "pending", "rejected"]


class SellerProfileRead(CommerceModel):
    id: UUID
    user_id: UUID
    name: str
    type: str
    headline: str | None = None
    bio: str | None = None
    country: str | None = None
    rating: Decimal
    students_or_buyers: int
    resources_count: int
    verified: bool
    initials: str | None = None
    tone: str | None = None
    specialties: list[str]


class MarketplaceProductCreate(CommerceModel):
    title: str = Field(min_length=1, max_length=255)
    short_description: str | None = Field(default=None, max_length=500)
    description: str | None = None
    category: str = Field(min_length=1, max_length=100)
    level: str | None = Field(default=None, max_length=10)
    type: str = Field(default="digital", max_length=32)
    price_usd: Decimal = Field(ge=0)
    original_price_usd: Decimal | None = Field(default=None, ge=0)
    image_url: str | None = Field(default=None, max_length=1000)
    cover_tone: str | None = Field(default=None, max_length=64)
    included_items: list[str] = Field(default_factory=list)
    file_format: str | None = Field(default=None, max_length=32)
    file_key: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def original_price_not_below_sale_price(self) -> "MarketplaceProductCreate":
        if self.original_price_usd is not None and self.original_price_usd < self.price_usd:
            raise ValueError("originalPriceUsd cannot be lower than priceUsd")
        return self


class MarketplaceProductRead(MarketplaceProductCreate):
    id: UUID
    seller_id: UUID
    rating: Decimal
    reviews_count: int
    sales_count: int
    status: str
    created_at: datetime
    updated_at: datetime


class MarketplaceProductStatusUpdate(CommerceModel):
    status: Literal["published", "pending", "rejected"]


class SellerShopRead(CommerceModel):
    seller: SellerProfileRead
    products: list[MarketplaceProductRead]


class CartItemCreate(CommerceModel):
    item_id: str = Field(min_length=1, max_length=100)
    item_type: Literal["course", "resource", "product"]
    quantity: int = Field(default=1, ge=1, le=99)


class CartItemUpdate(CommerceModel):
    quantity: int = Field(ge=1, le=99)


class CartItemRead(CommerceModel):
    id: UUID
    item_id: str
    item_type: str
    quantity: int
    added_at: datetime
    title: str
    unit_price_usd: Decimal
    line_total_usd: Decimal


class CartRead(CommerceModel):
    items: list[CartItemRead]
    subtotal_usd: Decimal


class OrderPreviewRequest(CommerceModel):
    promo_code: str | None = Field(default=None, max_length=64)


class OrderPreviewRead(CommerceModel):
    subtotal_usd: Decimal
    discount_usd: Decimal
    total_usd: Decimal
    promo_code: str | None = None


class CheckoutRequest(OrderPreviewRequest):
    payment_method: str | None = Field(default=None, max_length=64)


class OrderItemRead(CommerceModel):
    id: UUID
    item_id: str
    item_type: str
    title: str
    seller_id: UUID | None = None
    quantity: int
    price_usd: Decimal
    platform_fee_rate: Decimal
    seller_net_usd: Decimal


class OrderRead(CommerceModel):
    id: UUID
    subtotal_usd: Decimal
    discount_usd: Decimal
    total_usd: Decimal
    promo_code: str | None = None
    payment_method: str | None = None
    status: str
    created_at: datetime
    items: list[OrderItemRead]


class OrderListRead(CommerceModel):
    items: list[OrderRead]
    total: int
    page: int
    page_size: int
