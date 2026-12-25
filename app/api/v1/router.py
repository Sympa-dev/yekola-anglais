from fastapi import APIRouter

from app.modules.academy.router import router as academy_router
from app.modules.audit.router import router as audit_router
from app.modules.certifications.router import router as certifications_router
from app.modules.commerce.router import router as commerce_router
from app.modules.identity.router import router as identity_router
from app.modules.practice.router import router as practice_router
from app.modules.roles.router import router as roles_router
from app.modules.users.router import router as users_router

api_v1_router = APIRouter()
api_v1_router.include_router(identity_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(roles_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(academy_router)
api_v1_router.include_router(commerce_router)
api_v1_router.include_router(practice_router)
api_v1_router.include_router(certifications_router)

