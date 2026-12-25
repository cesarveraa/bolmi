from __future__ import annotations

import re


CI_RE = re.compile(r"^[0-9]{5,10}(?:-?[A-Z0-9]{1,4})?$")
NAME_RE = re.compile(r"^[A-Za-zÀ-ÿÑñ][A-Za-zÀ-ÿÑñ' -]*$")
PHONE_RE = re.compile(r"^(?:\+?591)?[67][0-9]{7}$")

DEPARTAMENTO_ALIASES = {
    "BENI": "Beni",
    "CHUQUISACA": "Chuquisaca",
    "COCHABAMBA": "Cochabamba",
    "LA PAZ": "La Paz",
    "LAPAZ": "La Paz",
    "ORURO": "Oruro",
    "PANDO": "Pando",
    "POTOSI": "Potosi",
    "POTOSÍ": "Potosi",
    "SANTA CRUZ": "Santa Cruz",
    "SANTACRUZ": "Santa Cruz",
    "TARIJA": "Tarija",
}

SEXO_ALIASES = {
    "M": "MASCULINO",
    "MASCULINO": "MASCULINO",
    "F": "FEMENINO",
    "FEMENINO": "FEMENINO",
    "NO ESPECIFICADO": "NO_ESPECIFICADO",
    "NO_ESPECIFICADO": "NO_ESPECIFICADO",
}

NACIONALIDAD_ALIASES = {
    "BOLIVIA": "Boliviana",
    "BOLIVIANO": "Boliviana",
    "BOLIVIANA": "Boliviana",
    "EXTRANJERO": "Extranjera",
    "EXTRANJERA": "Extranjera",
}


def collapse(value: str) -> str:
    return " ".join(str(value).strip().split())


def normalize_ci(value: str) -> str:
    cleaned = collapse(value).upper().replace(" ", "")
    if not CI_RE.fullmatch(cleaned):
        raise ValueError("CI invalido. Use 5 a 10 digitos y extension opcional.")
    return cleaned


def normalize_name(value: str, field_name: str) -> str:
    cleaned = collapse(value)
    if len(cleaned) < 2:
        raise ValueError(f"{field_name} debe tener al menos 2 caracteres.")
    if not NAME_RE.fullmatch(cleaned):
        raise ValueError(f"{field_name} contiene caracteres no validos.")
    return cleaned


def normalize_required_text(value: str, field_name: str, min_length: int, max_length: int) -> str:
    cleaned = collapse(value)
    if len(cleaned) < min_length:
        raise ValueError(f"{field_name} debe tener al menos {min_length} caracteres.")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} excede {max_length} caracteres.")
    return cleaned


def normalize_phone(value: str) -> str:
    cleaned = collapse(value).replace(" ", "").replace("-", "")
    if not PHONE_RE.fullmatch(cleaned):
        raise ValueError("Telefono invalido. Use un celular boliviano de 8 digitos que inicie en 6 o 7.")
    digits = re.sub(r"\D", "", cleaned)
    if digits.startswith("591"):
        digits = digits[3:]
    return f"+591{digits}"


def normalize_sexo(value: str) -> str:
    key = collapse(value).upper()
    if key not in SEXO_ALIASES:
        raise ValueError("Sexo invalido.")
    return SEXO_ALIASES[key]


def normalize_departamento(value: str) -> str:
    key = collapse(value).upper()
    if key not in DEPARTAMENTO_ALIASES:
        raise ValueError("Departamento invalido.")
    return DEPARTAMENTO_ALIASES[key]


def normalize_nacionalidad(value: str) -> str:
    key = collapse(value).upper()
    if key not in NACIONALIDAD_ALIASES:
        raise ValueError("Nacionalidad invalida.")
    return NACIONALIDAD_ALIASES[key]


def validate_password_policy(value: str) -> str:
    if len(value.encode("utf-8")) > 72:
        raise ValueError("password too long (bcrypt limit is 72 bytes).")
    if len(value) < 8:
        raise ValueError("Password debe tener al menos 8 caracteres.")
    if not re.search(r"[A-Z]", value):
        raise ValueError("Password debe incluir al menos una mayuscula.")
    if not re.search(r"[a-z]", value):
        raise ValueError("Password debe incluir al menos una minuscula.")
    if not re.search(r"\d", value):
        raise ValueError("Password debe incluir al menos un numero.")
    return value
