from fastapi import APIRouter

from app.api.v1 import data_status, sponsors

v1_router = APIRouter(prefix="/v1")
v1_router.include_router(sponsors.router)
v1_router.include_router(data_status.router)
