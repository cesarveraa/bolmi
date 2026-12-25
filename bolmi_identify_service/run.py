import os

import pytest

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["JWT_PRIVATE_KEY_PEM"] = "super-secret"
os.environ["JWT_PUBLIC_KEY_PEM"] = "super-secret"
os.environ["BOLMI_INTERNAL_API_KEY"] = "MOCK"

if __name__ == "__main__":
    pytest.main(["-v", "--tb=short", "tests/test_s2s_integration_db.py::test_internal_authorize_success_and_idempotency"])
