"""HTTP client for service-to-service calls from cert → identify.

Auth is delegated to ``bolmi_commons.auth.internal_client.make_s2s_headers``,
which picks the right auth header(s) based on ``INTERNAL_AUTH_MODE``:

* ``"both"`` (default): sends both OIDC Bearer and X-Bolmi-Internal-Key.
* ``"oidc-only"``: sends only the OIDC Bearer token.
* ``"apikey-only"``: sends only the API key header.

In local dev the metadata server is unreachable, so Bearer is omitted and only
the API key header is sent (same behavior as before this change).
"""
import logging

import requests

from app.core.config import settings
from bolmi_commons.auth.internal_client import make_s2s_headers

logger = logging.getLogger("identity_client")


class IdentityServiceClient:
    """Client for S2S calls to the Identify Service."""

    @staticmethod
    def _headers(enrollment_token: str | None = None) -> dict:
        extra = {}
        if enrollment_token:
            extra["enrollment-token"] = enrollment_token
        return make_s2s_headers(
            audience=settings.identity_service_url,
            apikey=settings.internal_api_key,
            extra=extra,
        )

    @classmethod
    def authorize(cls, enrollment_token: str, public_key_fingerprint: str) -> dict:
        """POST /internal/auth/enrollment/authorize on Identity."""
        url = f"{settings.identity_service_url}/auth/internal/auth/enrollment/authorize"
        payload = {"public_key_fingerprint": public_key_fingerprint}
        try:
            resp = requests.post(
                url,
                json=payload,
                headers=cls._headers(enrollment_token),
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "success": True,
                    "status": data.get("status"),
                    "dispositivo_id": data.get("dispositivo_id"),
                    "usuario_id": data.get("usuario_id"),
                }
            if resp.status_code in (400, 401, 403, 409):
                data = resp.json()
                return {
                    "success": False,
                    "status_code": resp.status_code,
                    "detail": data.get("detail", "Error reportado por Identity"),
                }
            resp.raise_for_status()
        except requests.RequestException as exc:
            logger.error("s2s_authorize_failed error=%s", exc)
            return {
                "success": False,
                "status_code": 500,
                "detail": "Identity Service AuthZ no responde o falla.",
            }
        return {"success": False, "status_code": 500, "detail": "Unknown error"}

    @classmethod
    def complete(cls, enrollment_token: str, cert_dict: dict) -> dict:
        """POST /internal/auth/enrollment/complete on Identity."""
        url = f"{settings.identity_service_url}/auth/internal/auth/enrollment/complete"
        payload = {
            "serial_number": cert_dict["serial_number"],
            "thumbprint": cert_dict["thumbprint"],
            "public_key_fingerprint": cert_dict["public_key_fingerprint"],
            "subject_dn": cert_dict["subject_dn"],
            "issuer_dn": cert_dict["issuer_dn"],
            "signature_algorithm": cert_dict["signature_algorithm"],
            "not_before": cert_dict["not_before"].isoformat(),
            "not_after": cert_dict["not_after"].isoformat(),
            "certificate_pem": cert_dict["certificate_pem"],
        }
        try:
            resp = requests.post(
                url,
                json=payload,
                headers=cls._headers(enrollment_token),
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "success": True,
                    "status": data.get("status"),
                    "certificado_id": data.get("certificado_id"),
                }
            if resp.status_code in (400, 401, 403, 409):
                data = resp.json()
                return {
                    "success": False,
                    "status_code": resp.status_code,
                    "detail": data.get("detail", "Error completando en Identity"),
                }
            resp.raise_for_status()
        except requests.RequestException as exc:
            logger.error("s2s_complete_failed error=%s", exc)
            return {
                "success": False,
                "status_code": 500,
                "detail": "Identity Service Complete Timeout / Falla Red.",
            }
        return {"success": False, "status_code": 500, "detail": "Unknown error"}

    @classmethod
    def notify_renewal(
        cls, device_id: str, new_cert_dict: dict, old_serial_number: str
    ) -> dict:
        """POST /internal/auth/cert/renewed on Identity (best-effort)."""
        url = f"{settings.identity_service_url}/auth/internal/auth/cert/renewed"
        payload = {
            "device_id": device_id,
            "old_serial_number": old_serial_number,
            "new_serial_number": new_cert_dict["serial_number"],
            "new_thumbprint": new_cert_dict["thumbprint"],
            "new_public_key_fingerprint": new_cert_dict["public_key_fingerprint"],
            "new_not_before": new_cert_dict["not_before"].isoformat(),
            "new_not_after": new_cert_dict["not_after"].isoformat(),
        }
        # notify_renewal has no enrollment-token
        headers = make_s2s_headers(
            audience=settings.identity_service_url,
            apikey=settings.internal_api_key,
        )
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                return {"success": True, "correlation_id": data.get("correlation_id")}
            logger.warning(
                "s2s_notify_renewal_rejected status=%d", resp.status_code
            )
            return {
                "success": False,
                "status_code": resp.status_code,
                "detail": "Identity rechazó la notificación.",
            }
        except requests.RequestException as exc:
            logger.warning("s2s_notify_renewal_failed best_effort error=%s", exc)
            return {
                "success": False,
                "status_code": 0,
                "detail": "Identity no respondió a notify_renewal.",
            }
