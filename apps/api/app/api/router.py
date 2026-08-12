from fastapi import APIRouter

from app.api import auth, companies, enrichment, imports, prompts

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(companies.router)
router.include_router(imports.router)
router.include_router(enrichment.router)
router.include_router(prompts.router)
