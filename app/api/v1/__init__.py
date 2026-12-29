from fastapi import APIRouter, Depends

from app.api.deps import limit_rate
from app.api.v1 import data_status, sponsors

v1_router = APIRouter(prefix="/v1", dependencies=[Depends(limit_rate)])
v1_router.include_router(sponsors.router)
v1_router.include_router(data_status.router)
