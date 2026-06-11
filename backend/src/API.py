# -*- coding: utf-8 -*-
"""API 根模块"""

from fastapi import APIRouter
from .use_web.API import router as use_web_router

router = APIRouter()
router.include_router(use_web_router)
