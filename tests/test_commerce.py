from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.supabase.storage import get_storage_client
from app.modules.commerce.models import (
    CartItem,
    CommerceOrder,
    CommerceOrderItem,
    LibraryResource,
    MarketplaceProduct,
    PromoCode,
    SellerProfile,
    UserEntitlement,
)
from app.shared.enums.identity import RoleCode


class FakeStorageClient:
    def create_signed_url(self, object_path: str, *, expires_in: int = 3600) -> str:
        return f"https://storage.test/{object_path}?expires={expires_in}"


def _auth(make_token, user_id):
    return {"Authorization": f"Bearer {make_token(user_id=user_id)}"}


def test_catalog_visibility_and_seller_submission(
    client: TestClient,
    make_token,
    seed_user_with_role,
) -> None:
    author_id = uuid4()
    seed_user_with_role(author_id, RoleCode.AUTHOR)
    author_headers = _auth(make_token, author_id)

    submitted = client.post(
        "/api/v1/library/resources",
        headers=author_headers,
        json={"title": "Grammar guide", "category": "Grammar", "priceUsd": "4.50"},
    )
    assert submitted.status_code == 201
    resource = submitted.json()
    assert resource["status"] == "pending"
    assert resource["priceUsd"] == "4.50"

    # Pending resources remain private to the submitting author until moderation.
    public_list = client.get("/api/v1/library/resources")
    assert public_list.status_code == 200
    assert public_list.json()["total"] == 0
    author_list = client.get("/api/v1/library/resources", headers=author_headers)
    assert author_list.json()["total"] == 1

    seller_id = uuid4()
    seed_user_with_role(seller_id, RoleCode.SELLER)
    seller_headers = _auth(make_token, seller_id)
    product_res = client.post(
        "/api/v1/marketplace/products",
        headers=seller_headers,
        json={"title": "A1 practice pack", "category": "Practice", "priceUsd": "12.00"},
    )
    assert product_res.status_code == 201
    assert product_res.json()["status"] == "pending"
    assert client.get("/api/v1/marketplace/products").json()["total"] == 0
    assert client.get("/api/v1/marketplace/products", headers=seller_headers).json()["total"] == 1

    learner_headers = _auth(make_token, uuid4())
    forbidden = client.post(
        "/api/v1/marketplace/products",
        headers=learner_headers,
        json={"title": "No role", "category": "Practice", "priceUsd": "1.00"},
    )
    assert forbidden.status_code == 403


def test_cart_reprices_server_side_and_checkout_stays_pending(
    client: TestClient,
    make_token,
    seed_user_with_role,
    test_db_session: Session,
) -> None:
    learner_id = uuid4()
    seed_user_with_role(learner_id, RoleCode.LEARNER)
    seller_user_id = uuid4()
    seed_user_with_role(seller_user_id, RoleCode.SELLER)
    seller = SellerProfile(user_id=seller_user_id, name="Seller", type="seller")
    test_db_session.add(seller)
    test_db_session.flush()

    product = MarketplaceProduct(
        title="Digital workbook",
        category="Grammar",
        seller_id=seller.id,
        type="digital",
        price_usd=Decimal("25.00"),
        status="published",
    )
    test_db_session.add(product)
    test_db_session.add(
        PromoCode(
            code="YEKOLA10",
            discount_type="percent",
            discount_value=Decimal("10.00"),
            active=True,
            used_count=0,
        )
    )
    test_db_session.commit()
    product_id = product.id
    headers = _auth(make_token, learner_id)

    added = client.post(
        "/api/v1/cart/items",
        headers=headers,
        json={"itemId": str(product_id), "itemType": "product", "quantity": 2},
    )
    assert added.status_code == 200
    assert added.json()["subtotalUsd"] == "50.00"

    preview = client.post(
        "/api/v1/orders/preview",
        headers=headers,
        json={"promoCode": "yekola10"},
    )
    assert preview.status_code == 200
    assert preview.json() == {
        "subtotalUsd": "50.00",
        "discountUsd": "5.00",
        "totalUsd": "45.00",
        "promoCode": "YEKOLA10",
    }

    order_res = client.post(
        "/api/v1/orders/checkout",
        headers=headers,
        json={"promoCode": "YEKOLA10", "paymentMethod": "card"},
    )
    assert order_res.status_code == 202
    order_data = order_res.json()
    assert order_data["status"] == "pending"
    assert order_data["totalUsd"] == "45.00"
    assert order_data["items"][0]["platformFeeRate"] == "15.00"
    assert order_data["items"][0]["sellerNetUsd"] == "42.50"

    order = test_db_session.get(CommerceOrder, UUID(order_data["id"]))
    assert order is not None and order.status == "pending"
    assert test_db_session.scalar(select(UserEntitlement.id)) is None
    assert test_db_session.scalar(select(CartItem.id)) is None
    promo = test_db_session.get(PromoCode, "YEKOLA10")
    assert promo is not None and promo.used_count == 0
    assert test_db_session.scalar(select(CommerceOrderItem.id)) is not None

    # A cart item ID is always scoped to the authenticated user.
    another_user = uuid4()
    seed_user_with_role(another_user, RoleCode.LEARNER)
    outsider_remove = client.delete(
        f"/api/v1/cart/items/{uuid4()}",
        headers=_auth(make_token, another_user),
    )
    assert outsider_remove.status_code == 404


def test_resource_download_requires_entitlement(
    client: TestClient,
    make_token,
    seed_user_with_role,
    test_db_session: Session,
) -> None:
    learner_id = uuid4()
    seed_user_with_role(learner_id, RoleCode.LEARNER)
    resource = LibraryResource(
        title="Paid PDF",
        category="Grammar",
        price_usd=Decimal("3.00"),
        format="PDF",
        file_key="library/paid.pdf",
        status="published",
    )
    test_db_session.add(resource)
    test_db_session.commit()
    client.app.dependency_overrides[get_storage_client] = lambda: FakeStorageClient()
    headers = _auth(make_token, learner_id)

    denied = client.get(f"/api/v1/library/resources/{resource.id}/download", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "ENTITLEMENT_REQUIRED"

    # Entitlements reference a real order, so create the required parent row.
    order = CommerceOrder(
        user_id=learner_id,
        subtotal_usd=Decimal("3.00"),
        discount_usd=Decimal("0.00"),
        total_usd=Decimal("3.00"),
        status="paid",
    )
    test_db_session.add(order)
    test_db_session.flush()
    test_db_session.add(
        UserEntitlement(
            user_id=learner_id,
            item_id=str(resource.id),
            item_type="resource",
            order_id=order.id,
        )
    )
    test_db_session.commit()

    allowed = client.get(f"/api/v1/library/resources/{resource.id}/download", headers=headers)
    assert allowed.status_code == 200
    assert allowed.json()["url"].startswith("https://storage.test/library/paid.pdf")

    free_resource = LibraryResource(
        title="Free PDF",
        category="Grammar",
        price_usd=Decimal("0.00"),
        format="PDF",
        file_key="library/free.pdf",
        status="published",
    )
    test_db_session.add(free_resource)
    test_db_session.commit()
    free_download = client.get(
        f"/api/v1/library/resources/{free_resource.id}/download",
        headers=headers,
    )
    assert free_download.status_code == 200
