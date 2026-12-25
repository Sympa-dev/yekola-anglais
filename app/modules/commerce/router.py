# FastAPI dependencies are intentionally declared through Depends in endpoint signatures.
# ruff: noqa: B008

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.infrastructure.database.session import get_db
from app.infrastructure.supabase.storage import SupabaseStorageClient, get_storage_client
from app.modules.academy.router import get_optional_current_user, is_admin_roles
from app.modules.academy.schemas import SignedUrlRead
from app.modules.commerce.schemas import (
    CartItemCreate,
    CartItemUpdate,
    CartRead,
    CheckoutRequest,
    CommercePage,
    LibraryResourceCreate,
    LibraryResourceRead,
    LibraryResourceStatusUpdate,
    MarketplaceProductCreate,
    MarketplaceProductRead,
    MarketplaceProductStatusUpdate,
    OrderListRead,
    OrderPreviewRead,
    OrderPreviewRequest,
    OrderRead,
    SellerShopRead,
)
from app.modules.commerce.service import CommerceService
from app.modules.identity.dependencies import get_current_user, require_roles
from app.modules.identity.schemas import AuthenticatedUser
from app.shared.enums.identity import RoleCode

router = APIRouter(tags=["Library & Marketplace"])

ADMIN_ROLES = (RoleCode.ADMIN, RoleCode.SUPER_ADMIN)
LIBRARY_SUBMIT_ROLES = (*ADMIN_ROLES, RoleCode.AUTHOR, RoleCode.PUBLISHER)
SELLER_ROLES = (
    *ADMIN_ROLES,
    RoleCode.AUTHOR,
    RoleCode.PUBLISHER,
    RoleCode.SELLER,
)


def _admin(user: AuthenticatedUser | None) -> bool:
    return user is not None and is_admin_roles(user.roles)


@router.get("/library/resources", response_model=CommercePage)
def list_library_resources(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, alias="pageSize", ge=1, le=100),
    category: str | None = None,
    level: str | None = None,
    resource_format: str | None = Query(default=None, alias="format"),
    search: str | None = None,
    current_user: AuthenticatedUser | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> CommercePage:
    admin = _admin(current_user)
    author_id = (
        current_user.user_id
        if current_user is not None
        and bool({RoleCode.AUTHOR.value, RoleCode.PUBLISHER.value} & set(current_user.roles))
        else None
    )
    items, total = CommerceService(db).list_resources(
        page=page,
        page_size=page_size,
        category=category,
        level=level,
        resource_format=resource_format,
        search=search,
        admin=admin,
        author_id=author_id,
    )
    return CommercePage(
        items=[LibraryResourceRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/library/resources/{resource_id}", response_model=LibraryResourceRead)
def get_library_resource(
    resource_id: UUID,
    current_user: AuthenticatedUser | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> LibraryResourceRead:
    owner_id = (
        current_user.user_id
        if current_user is not None
        and bool({RoleCode.AUTHOR.value, RoleCode.PUBLISHER.value} & set(current_user.roles))
        else None
    )
    resource = CommerceService(db).get_resource(
        resource_id,
        admin=_admin(current_user),
        owner_id=owner_id,
    )
    return LibraryResourceRead.model_validate(resource)


@router.post(
    "/library/resources",
    response_model=LibraryResourceRead,
    status_code=status.HTTP_201_CREATED,
)
def submit_library_resource(
    payload: LibraryResourceCreate,
    current_user: AuthenticatedUser = Depends(require_roles(*LIBRARY_SUBMIT_ROLES)),
    db: Session = Depends(get_db),
) -> LibraryResourceRead:
    resource = CommerceService(db).submit_resource(
        payload,
        actor_id=current_user.user_id,
        admin=is_admin_roles(current_user.roles),
    )
    return LibraryResourceRead.model_validate(resource)


@router.get("/library/resources/{resource_id}/download", response_model=SignedUrlRead)
def download_library_resource(
    resource_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    storage: SupabaseStorageClient = Depends(get_storage_client),
    db: Session = Depends(get_db),
) -> SignedUrlRead:
    url, name = CommerceService(db).get_resource_download_url(
        resource_id,
        user_id=current_user.user_id,
        admin=is_admin_roles(current_user.roles),
        storage=storage,
        expires_in=900,
    )
    return SignedUrlRead(url=url, expires_in=900, file_name=name)


@router.patch("/admin/library/resources/{resource_id}/status", response_model=LibraryResourceRead)
def moderate_library_resource(
    resource_id: UUID,
    payload: LibraryResourceStatusUpdate,
    current_user: AuthenticatedUser = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> LibraryResourceRead:
    resource = CommerceService(db).update_resource_status(
        resource_id,
        payload.status,
        actor_id=current_user.user_id,
    )
    return LibraryResourceRead.model_validate(resource)


@router.get("/marketplace/products", response_model=CommercePage)
def list_marketplace_products(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, alias="pageSize", ge=1, le=100),
    category: str | None = None,
    level: str | None = None,
    search: str | None = None,
    current_user: AuthenticatedUser | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> CommercePage:
    items, total = CommerceService(db).list_products(
        page=page,
        page_size=page_size,
        category=category,
        level=level,
        search=search,
        admin=_admin(current_user),
        seller_user_id=current_user.user_id if current_user else None,
    )
    return CommercePage(
        items=[MarketplaceProductRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/marketplace/products/{product_id}", response_model=MarketplaceProductRead)
def get_marketplace_product(
    product_id: UUID,
    current_user: AuthenticatedUser | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> MarketplaceProductRead:
    product = CommerceService(db).get_product(
        product_id,
        admin=_admin(current_user),
        seller_user_id=current_user.user_id if current_user else None,
    )
    return MarketplaceProductRead.model_validate(product)


@router.post(
    "/marketplace/products",
    response_model=MarketplaceProductRead,
    status_code=status.HTTP_201_CREATED,
)
def submit_marketplace_product(
    payload: MarketplaceProductCreate,
    current_user: AuthenticatedUser = Depends(require_roles(*SELLER_ROLES)),
    db: Session = Depends(get_db),
) -> MarketplaceProductRead:
    product = CommerceService(db).submit_product(payload, actor_id=current_user.user_id)
    return MarketplaceProductRead.model_validate(product)


@router.get("/marketplace/sellers/{seller_id}", response_model=SellerShopRead)
def get_seller_shop(
    seller_id: UUID,
    db: Session = Depends(get_db),
) -> SellerShopRead:
    seller, products = CommerceService(db).get_seller(seller_id)
    return SellerShopRead(
        seller=seller,
        products=[MarketplaceProductRead.model_validate(product) for product in products],
    )


@router.patch("/admin/products/{product_id}/status", response_model=MarketplaceProductRead)
def moderate_marketplace_product(
    product_id: UUID,
    payload: MarketplaceProductStatusUpdate,
    current_user: AuthenticatedUser = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> MarketplaceProductRead:
    product = CommerceService(db).update_product_status(
        product_id,
        payload.status,
        actor_id=current_user.user_id,
    )
    return MarketplaceProductRead.model_validate(product)


@router.get("/cart", response_model=CartRead)
def get_cart(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartRead:
    return CommerceService(db).get_cart(current_user.user_id)


@router.post("/cart/items", response_model=CartRead, status_code=status.HTTP_200_OK)
def add_cart_item(
    payload: CartItemCreate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartRead:
    return CommerceService(db).add_cart_item(current_user.user_id, payload)


@router.patch("/cart/items/{cart_item_id}", response_model=CartRead)
def update_cart_item(
    cart_item_id: UUID,
    payload: CartItemUpdate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartRead:
    return CommerceService(db).update_cart_item(current_user.user_id, cart_item_id, payload)


@router.delete("/cart/items/{cart_item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_cart_item(
    cart_item_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    CommerceService(db).remove_cart_item(current_user.user_id, cart_item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/orders/preview", response_model=OrderPreviewRead)
def preview_order(
    payload: OrderPreviewRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewRead:
    return CommerceService(db).preview_order(current_user.user_id, payload.promo_code)


@router.post("/orders/checkout", response_model=OrderRead, status_code=status.HTTP_202_ACCEPTED)
def checkout(
    payload: CheckoutRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderRead:
    """Create a pending order; fulfillment awaits a verified payment webhook."""
    return CommerceService(db).checkout(current_user.user_id, payload)


@router.get("/orders/my", response_model=OrderListRead)
def my_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, alias="pageSize", ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderListRead:
    items, total = CommerceService(db).list_my_orders(
        current_user.user_id,
        page=page,
        page_size=page_size,
    )
    return OrderListRead(items=items, total=total, page=page, page_size=page_size)
