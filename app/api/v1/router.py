from fastapi import APIRouter

from app.modules.audit.router import router as audit_router
from app.modules.identity.router import router as identity_router
from app.modules.roles.router import router as roles_router
from app.modules.users.router import router as users_router

api_v1_router = APIRouter()
api_v1_router.include_router(identity_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(roles_router)
api_v1_router.include_router(audit_router)

