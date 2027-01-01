"""Run with: python -m id_checker"""

import logging
import os

import uvicorn

from id_checker.web import create_app

logging.basicConfig(format="%(message)s")
logging.getLogger("id_checker").setLevel(logging.INFO)

uvicorn.run(
    create_app(),
    host=os.environ.get("HOST", "127.0.0.1"),
    port=int(os.environ.get("PORT", "8000")),
)
