"""The local web app: FastAPI around `ifctriage.core`, plus the built frontend.

`routes.build_router` returns a plain ``APIRouter`` so another FastAPI host can
mount the triage API next to its own tools.
"""
