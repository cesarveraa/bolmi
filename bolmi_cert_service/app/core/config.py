from pydantic import Field
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_name: str = "Cert Service"
    version: str = "1.0.0"
    
    # Database
    database_url: str = Field(..., alias="DATABASE_URL", description="URL de PostgreSQL")
    
    # Internal S2S Auth
    internal_api_key: str = Field(..., alias="INTERNAL_API_KEY", description="Llave S2S compartida con Identity")
    identity_service_url: str = Field(..., alias="IDENTITY_SERVICE_URL", description="URL base interna del Identify Service")
    
    # JWT Auth from Identity (Fail-Fast: explota si falta)
    jwt_public_key_pem: str = Field(..., alias="JWT_PUBLIC_KEY_PEM", description="Llave publica RS256 de Identity")
    jwt_algorithm: str = "RS256"
    
    # CA Config (Fail-Fast: explota si falta)
    intermediate_ca_key_pem: str = Field(..., alias="INTERMEDIATE_CA_KEY_PEM", description="Llave privada de la CA Intermedia")
    intermediate_ca_cert_pem: str = Field(..., alias="INTERMEDIATE_CA_CERT_PEM", description="Certificado publico de la CA Intermedia")
    
    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
