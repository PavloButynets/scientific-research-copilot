from fastapi import APIRouter

from app.api.v1 import (
    analysis,
    auth,
    collections,
    documents,
    experiments,
    optimization,
    publications,
    system,
)

api_router = APIRouter()
for module in (auth, system, publications, collections, documents, analysis, optimization, experiments):
    api_router.include_router(module.router)
