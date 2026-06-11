# -*- coding: utf-8 -*-
import os
import uvicorn
from fastapi import FastAPI


def run(app: FastAPI) -> None:
    host = os.environ.get('GCTABLE_HOST', '0.0.0.0')
    port = int(os.environ.get('GCTABLE_PORT', '8900'))
    print(f"[GameCharTable] 后端启动: http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)
