# -*- coding: utf-8 -*-
from fastapi import APIRouter
from .tables.routes import router as tables_router

router = APIRouter()
router.include_router(tables_router)
