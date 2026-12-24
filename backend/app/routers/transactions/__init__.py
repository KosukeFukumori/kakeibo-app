"""取引エンドポイントパッケージ"""

from fastapi import APIRouter

from . import embeddings, search
from .crud import register_crud_routes
from .listing import register_listing_routes

router = APIRouter(prefix="/transactions", tags=["transactions"])

# 固定パスを先に、可変パス /{transaction_id} を含む crud を最後に登録
router.include_router(embeddings.sub_router)
router.include_router(search.sub_router)

# ルートパス ("") を含むルートは直接 router に登録
register_listing_routes(router)
register_crud_routes(router)
