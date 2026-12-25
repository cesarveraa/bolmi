from fastapi import APIRouter

router = APIRouter(tags=["Health"])

def _health_payload():
    return {"status": "ok"}


@router.get("/health")
def health():
    return _health_payload()


@router.get("/healthz")
def healthz():
    return _health_payload()
