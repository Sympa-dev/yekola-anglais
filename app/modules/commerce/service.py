from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AppException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.infrastructure.supabase.storage import SupabaseStorageClient
from app.modules.academy.models import Course
from app.modules.audit.service import AuditService
from app.modules.commerce.models import (
    CartItem,
    CommerceOrder,
    CommerceOrderItem,
    LibraryResource,
    MarketplaceProduct,
    PlatformSetting,
    PromoCode,
    SellerProfile,
    UserEntitlement,
)
from app.modules.commerce.schemas import (
    CartItemCreate,
    CartItemRead,
    CartItemUpdate,
    CartRead,
    CheckoutRequest,
    LibraryResourceCreate,
    MarketplaceProductCreate,
    OrderItemRead,
    OrderPreviewRead,
    OrderRead,
)
from app.modules.users.models import Profile
from app.shared.utils.datetime_utils import utc_now

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _to_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class CommerceService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._audit = AuditService(db)

    @staticmethod
    def _catalog_item(
        item_type: str,
        item_id: str,
        db: Session,
    ) -> tuple[str, Decimal, UUID | None]:
        try:
            parsed_id = UUID(item_id)
        except ValueError:
            parsed_id = None
        if item_type == "course":
            item = (
                db.scalar(
                    select(Course).where(Course.id == parsed_id, Course.status == "published")
                )
                if parsed_id
                else None
            )
        elif item_type == "resource":
            item = (
                db.scalar(
                    select(LibraryResource).where(
                        LibraryResource.id == parsed_id,
                        LibraryResource.status == "published",
                    )
                )
                if parsed_id
                else None
            )
        elif item_type == "product":
            item = (
                db.scalar(
                    select(MarketplaceProduct).where(
                        MarketplaceProduct.id == parsed_id,
                        MarketplaceProduct.status == "published",
                    )
                )
                if parsed_id
                else None
            )
        else:
            item = None
        if item is None:
            raise NotFoundException("Catalog item not found", code="CATALOG_ITEM_NOT_FOUND")
        seller_id = getattr(item, "seller_id", None)
        return item.title, Decimal(item.price_usd), seller_id

    def list_resources(
        self,
        *,
        page: int,
        page_size: int,
        category: str | None = None,
        level: str | None = None,
        resource_format: str | None = None,
        search: str | None = None,
        admin: bool = False,
        author_id: UUID | None = None,
    ) -> tuple[list[LibraryResource], int]:
        stmt = select(LibraryResource)
        if not admin:
            if author_id is None:
                stmt = stmt.where(LibraryResource.status == "published")
            else:
                stmt = stmt.where(
                    or_(
                        LibraryResource.status == "published",
                        LibraryResource.author_id == author_id,
                    )
                )
        if category:
            stmt = stmt.where(LibraryResource.category == category)
        if level:
            stmt = stmt.where(LibraryResource.level == level)
        if resource_format:
            stmt = stmt.where(LibraryResource.format.ilike(resource_format))
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    LibraryResource.title.ilike(pattern),
                    LibraryResource.description.ilike(pattern),
                )
            )
        total = self._db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = list(
            self._db.scalars(
                stmt.order_by(
                    LibraryResource.published_at.desc().nullslast(),
                    LibraryResource.created_at.desc(),
                )
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def get_resource(
        self,
        resource_id: UUID,
        *,
        admin: bool = False,
        owner_id: UUID | None = None,
    ) -> LibraryResource:
        resource = self._db.get(LibraryResource, resource_id)
        if resource is None or (
            resource.status != "published"
            and not admin
            and (owner_id is None or resource.author_id != owner_id)
        ):
            raise NotFoundException("Library resource not found", code="RESOURCE_NOT_FOUND")
        return resource

    def submit_resource(
        self,
        payload: LibraryResourceCreate,
        *,
        actor_id: UUID,
        admin: bool,
    ) -> LibraryResource:
        data = payload.model_dump()
        data.pop("featured", None)
        resource = LibraryResource(
            **data,
            author_id=actor_id,
            featured=payload.featured if admin else False,
            status="pending",
        )
        self._db.add(resource)
        self._db.flush()
        self._audit.record(
            action="LIBRARY_RESOURCE_SUBMITTED",
            actor_id=actor_id,
            target_type="library_resource",
            target_id=str(resource.id),
            metadata={"title": resource.title},
        )
        self._db.commit()
        self._db.refresh(resource)
        return resource

    def update_resource_status(
        self,
        resource_id: UUID,
        status: str,
        *,
        actor_id: UUID,
    ) -> LibraryResource:
        resource = self._db.get(LibraryResource, resource_id)
        if resource is None:
            raise NotFoundException("Library resource not found", code="RESOURCE_NOT_FOUND")
        resource.status = status
        resource.published_at = utc_now() if status == "published" else None
        self._audit.record(
            action="LIBRARY_RESOURCE_STATUS_UPDATED",
            actor_id=actor_id,
            target_type="library_resource",
            target_id=str(resource.id),
            metadata={"status": status},
        )
        self._db.commit()
        self._db.refresh(resource)
        return resource

    def get_resource_download_url(
        self,
        resource_id: UUID,
        *,
        user_id: UUID,
        admin: bool,
        storage: SupabaseStorageClient,
        expires_in: int = 900,
    ) -> tuple[str, str]:
        resource = self.get_resource(resource_id, admin=admin)
        if not resource.file_key:
            raise NotFoundException(
                "Resource has no downloadable file",
                code="RESOURCE_FILE_NOT_FOUND",
            )
        entitled = self._db.scalar(
            select(UserEntitlement.id).where(
                UserEntitlement.user_id == user_id,
                UserEntitlement.item_id == str(resource.id),
                UserEntitlement.item_type == "resource",
            )
        )
        if not admin and resource.price_usd > ZERO and not entitled:
            raise ForbiddenException(
                "A purchase is required to download this resource",
                code="ENTITLEMENT_REQUIRED",
            )
        url = storage.create_signed_url(resource.file_key, expires_in=expires_in)
        self._db.execute(
            update(LibraryResource)
            .where(LibraryResource.id == resource.id)
            .values(downloads_count=LibraryResource.downloads_count + 1)
        )
        self._db.commit()
        return url, resource.title

    def _get_or_create_seller(
        self,
        actor_id: UUID,
        *,
        name: str | None = None,
    ) -> SellerProfile:
        seller = self._db.scalar(select(SellerProfile).where(SellerProfile.user_id == actor_id))
        if seller is not None:
            return seller
        profile = self._db.get(Profile, actor_id)
        seller = SellerProfile(
            user_id=actor_id,
            name=(
                name
                or (profile.display_name if profile and profile.display_name else "YeKola Seller")
            ),
            type="seller",
            country=profile.country_code if profile else None,
        )
        self._db.add(seller)
        self._db.flush()
        return seller

    def list_products(
        self,
        *,
        page: int,
        page_size: int,
        category: str | None = None,
        level: str | None = None,
        search: str | None = None,
        admin: bool = False,
        seller_user_id: UUID | None = None,
    ) -> tuple[list[MarketplaceProduct], int]:
        stmt = select(MarketplaceProduct)
        if not admin:
            if seller_user_id is None:
                stmt = stmt.where(MarketplaceProduct.status == "published")
            else:
                seller = self._db.scalar(
                    select(SellerProfile).where(SellerProfile.user_id == seller_user_id)
                )
                if seller is None:
                    stmt = stmt.where(MarketplaceProduct.status == "published")
                else:
                    stmt = stmt.where(
                        or_(
                            MarketplaceProduct.status == "published",
                            MarketplaceProduct.seller_id == seller.id,
                        )
                    )
        if category:
            stmt = stmt.where(MarketplaceProduct.category == category)
        if level:
            stmt = stmt.where(MarketplaceProduct.level == level)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    MarketplaceProduct.title.ilike(pattern),
                    MarketplaceProduct.description.ilike(pattern),
                )
            )
        total = self._db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = list(
            self._db.scalars(
                stmt.order_by(MarketplaceProduct.updated_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def get_product(
        self,
        product_id: UUID,
        *,
        admin: bool = False,
        seller_user_id: UUID | None = None,
    ) -> MarketplaceProduct:
        product = self._db.get(MarketplaceProduct, product_id)
        if product is None:
            raise NotFoundException("Marketplace product not found", code="PRODUCT_NOT_FOUND")
        if product.status != "published" and not admin:
            seller = self._db.get(SellerProfile, product.seller_id)
            if seller_user_id is None or seller is None or seller.user_id != seller_user_id:
                raise NotFoundException("Marketplace product not found", code="PRODUCT_NOT_FOUND")
        return product

    def submit_product(
        self,
        payload: MarketplaceProductCreate,
        *,
        actor_id: UUID,
    ) -> MarketplaceProduct:
        seller = self._get_or_create_seller(actor_id)
        product = MarketplaceProduct(
            **payload.model_dump(),
            seller_id=seller.id,
            status="pending",
        )
        self._db.add(product)
        self._db.flush()
        self._audit.record(
            action="MARKETPLACE_PRODUCT_SUBMITTED",
            actor_id=actor_id,
            target_type="marketplace_product",
            target_id=str(product.id),
            metadata={"title": product.title, "seller_id": str(seller.id)},
        )
        self._db.commit()
        self._db.refresh(product)
        return product

    def update_product_status(
        self,
        product_id: UUID,
        status: str,
        *,
        actor_id: UUID,
    ) -> MarketplaceProduct:
        product = self._db.get(MarketplaceProduct, product_id)
        if product is None:
            raise NotFoundException("Marketplace product not found", code="PRODUCT_NOT_FOUND")
        product.status = status
        self._audit.record(
            action="MARKETPLACE_PRODUCT_STATUS_UPDATED",
            actor_id=actor_id,
            target_type="marketplace_product",
            target_id=str(product.id),
            metadata={"status": status},
        )
        self._db.commit()
        self._db.refresh(product)
        return product

    def get_seller(self, seller_id: UUID) -> tuple[SellerProfile, list[MarketplaceProduct]]:
        seller = self._db.get(SellerProfile, seller_id)
        if seller is None:
            raise NotFoundException("Seller not found", code="SELLER_NOT_FOUND")
        products = list(
            self._db.scalars(
                select(MarketplaceProduct)
                .where(
                    MarketplaceProduct.seller_id == seller_id,
                    MarketplaceProduct.status == "published",
                )
                .order_by(MarketplaceProduct.updated_at.desc())
            ).all()
        )
        return seller, products

    def _cart_rows(self, user_id: UUID) -> list[tuple[CartItem, str, Decimal, UUID | None]]:
        cart_items = list(
            self._db.scalars(
                select(CartItem).where(CartItem.user_id == user_id).order_by(CartItem.added_at)
            ).all()
        )
        return [
            (item, *self._catalog_item(item.item_type, item.item_id, self._db))
            for item in cart_items
        ]

    def get_cart(self, user_id: UUID) -> CartRead:
        rows = self._cart_rows(user_id)
        items = [
            CartItemRead(
                id=item.id,
                item_id=item.item_id,
                item_type=item.item_type,
                quantity=item.quantity,
                added_at=item.added_at,
                title=title,
                unit_price_usd=price,
                line_total_usd=_money(price * item.quantity),
            )
            for item, title, price, _ in rows
        ]
        subtotal = _money(sum((row.line_total_usd for row in items), ZERO))
        return CartRead(items=items, subtotal_usd=subtotal)

    def add_cart_item(self, user_id: UUID, payload: CartItemCreate) -> CartRead:
        self._catalog_item(payload.item_type, payload.item_id, self._db)
        already_owned = self._db.scalar(
            select(UserEntitlement.id).where(
                UserEntitlement.user_id == user_id,
                UserEntitlement.item_id == payload.item_id,
                UserEntitlement.item_type == payload.item_type,
            )
        )
        if already_owned:
            raise ConflictException(
                "This item is already in your library",
                code="ITEM_ALREADY_OWNED",
            )
        existing = self._db.scalar(
            select(CartItem).where(
                CartItem.user_id == user_id,
                CartItem.item_id == payload.item_id,
                CartItem.item_type == payload.item_type,
            )
        )
        if existing:
            existing.quantity = min(existing.quantity + payload.quantity, 99)
        else:
            self._db.add(
                CartItem(
                    user_id=user_id,
                    item_id=payload.item_id,
                    item_type=payload.item_type,
                    quantity=payload.quantity,
                )
            )
        self._db.commit()
        return self.get_cart(user_id)

    def update_cart_item(self, user_id: UUID, item_id: UUID, payload: CartItemUpdate) -> CartRead:
        item = self._db.scalar(
            select(CartItem).where(CartItem.id == item_id, CartItem.user_id == user_id)
        )
        if item is None:
            raise NotFoundException("Cart item not found", code="CART_ITEM_NOT_FOUND")
        item.quantity = payload.quantity
        self._db.commit()
        return self.get_cart(user_id)

    def remove_cart_item(self, user_id: UUID, item_id: UUID) -> None:
        item = self._db.scalar(
            select(CartItem).where(CartItem.id == item_id, CartItem.user_id == user_id)
        )
        if item is None:
            raise NotFoundException("Cart item not found", code="CART_ITEM_NOT_FOUND")
        self._db.delete(item)
        self._db.commit()

    def _promo_discount(
        self,
        promo_code: str | None,
        subtotal: Decimal,
        *,
        lock: bool,
    ) -> tuple[str | None, Decimal]:
        if not promo_code:
            return None, ZERO
        normalized_code = promo_code.strip().upper()
        statement = select(PromoCode).where(PromoCode.code == normalized_code)
        if lock:
            statement = statement.with_for_update()
        promo = self._db.scalar(statement)
        now = utc_now()
        if (
            promo is None
            or not promo.active
            or (promo.expires_at is not None and _to_utc(promo.expires_at) <= now)
            or (promo.max_uses is not None and promo.used_count >= promo.max_uses)
        ):
            raise ConflictException(
                "Promo code is invalid, expired or exhausted",
                code="PROMO_CODE_INVALID",
            )
        if promo.discount_type == "percent":
            if promo.discount_value <= 0 or promo.discount_value > 100:
                raise ConflictException(
                    "Promo code configuration is invalid",
                    code="PROMO_CODE_INVALID",
                )
            discount = _money(subtotal * promo.discount_value / Decimal("100"))
        elif promo.discount_type == "fixed":
            if promo.discount_value <= 0:
                raise ConflictException(
                    "Promo code configuration is invalid",
                    code="PROMO_CODE_INVALID",
                )
            discount = min(_money(promo.discount_value), subtotal)
        else:
            raise ConflictException(
                "Promo code configuration is invalid",
                code="PROMO_CODE_INVALID",
            )
        return normalized_code, discount

    def _quote(
        self,
        user_id: UUID,
        promo_code: str | None,
        *,
        lock_promo: bool,
    ) -> tuple[list, OrderPreviewRead]:
        rows = self._cart_rows(user_id)
        if not rows:
            raise ConflictException("Cart is empty", code="CART_EMPTY")
        subtotal = _money(sum((price * item.quantity for item, _, price, _ in rows), ZERO))
        code, discount = self._promo_discount(promo_code, subtotal, lock=lock_promo)
        return rows, OrderPreviewRead(
            subtotal_usd=subtotal,
            discount_usd=discount,
            total_usd=_money(subtotal - discount),
            promo_code=code,
        )

    def preview_order(self, user_id: UUID, promo_code: str | None) -> OrderPreviewRead:
        _, quote = self._quote(user_id, promo_code, lock_promo=False)
        return quote

    def _commission_rate(self) -> Decimal:
        setting = self._db.get(PlatformSetting, "commissionRatePercent")
        if setting is None:
            return Decimal("15.00")
        try:
            rate = Decimal(str(setting.value["value"]))
        except (KeyError, TypeError, ValueError):
            raise AppException(
                "Platform commission setting is invalid",
                code="COMMISSION_CONFIG_INVALID",
            ) from None
        if rate < 0 or rate > 100:
            raise AppException(
                "Platform commission setting is invalid",
                code="COMMISSION_CONFIG_INVALID",
            )
        return rate

    @staticmethod
    def _serialize_order(order: CommerceOrder, lines: list[CommerceOrderItem]) -> OrderRead:
        return OrderRead(
            id=order.id,
            subtotal_usd=order.subtotal_usd,
            discount_usd=order.discount_usd,
            total_usd=order.total_usd,
            promo_code=order.promo_code,
            payment_method=order.payment_method,
            status=order.status,
            created_at=order.created_at,
            items=[OrderItemRead.model_validate(line) for line in lines],
        )

    def checkout(self, user_id: UUID, payload: CheckoutRequest) -> OrderRead:
        try:
            rows, quote = self._quote(user_id, payload.promo_code, lock_promo=True)
            profile = self._db.get(Profile, user_id)
            order = CommerceOrder(
                user_id=user_id,
                buyer_name=profile.display_name if profile else None,
                buyer_email=profile.email if profile else None,
                subtotal_usd=quote.subtotal_usd,
                discount_usd=quote.discount_usd,
                total_usd=quote.total_usd,
                promo_code=quote.promo_code,
                payment_method=payload.payment_method,
                status="pending",
            )
            self._db.add(order)
            self._db.flush()
            rate = self._commission_rate()
            lines: list[CommerceOrderItem] = []
            for cart_item, title, unit_price, seller_id in rows:
                gross = _money(unit_price * cart_item.quantity)
                fee = _money(gross * rate / Decimal("100"))
                line = CommerceOrderItem(
                    order_id=order.id,
                    item_id=cart_item.item_id,
                    item_type=cart_item.item_type,
                    title=title,
                    seller_id=seller_id,
                    quantity=cart_item.quantity,
                    price_usd=unit_price,
                    platform_fee_rate=rate,
                    seller_net_usd=_money(gross - fee),
                )
                self._db.add(line)
                lines.append(line)
            for cart_item, _, _, _ in rows:
                self._db.delete(cart_item)
            self._audit.record(
                action="ORDER_CREATED_PENDING",
                actor_id=user_id,
                target_type="order",
                target_id=str(order.id),
                metadata={"total_usd": str(order.total_usd), "item_count": len(lines)},
            )
            self._db.commit()
            self._db.refresh(order)
            for line in lines:
                self._db.refresh(line)
            return self._serialize_order(order, lines)
        except Exception:
            self._db.rollback()
            raise

    def list_my_orders(
        self,
        user_id: UUID,
        *,
        page: int,
        page_size: int,
    ) -> tuple[list[OrderRead], int]:
        statement = select(CommerceOrder).where(CommerceOrder.user_id == user_id)
        total = self._db.scalar(select(func.count()).select_from(statement.subquery())) or 0
        orders = list(
            self._db.scalars(
                statement.order_by(CommerceOrder.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        items: list[OrderRead] = []
        for order in orders:
            lines = list(
                self._db.scalars(
                    select(CommerceOrderItem).where(CommerceOrderItem.order_id == order.id)
                ).all()
            )
            items.append(self._serialize_order(order, lines))
        return items, total
