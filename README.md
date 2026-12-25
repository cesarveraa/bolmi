# Bolmi

Pago del pasaje en minibús por Bluetooth, **sin conexión a internet**, para el transporte público de La Paz y El Alto.

> 🚧 **Estamos trabajando en nuevas apps, que saldrán pronto.** Este repositorio contiene el backend de la primera versión de Bolmi (2025-2026), que ya no está en línea.

Las apps, el módulo de Bluetooth y los datos de rutas no están incluidos. Sitio web: [bolmi.app](https://www.bolmi.app)

## La primera versión

| Pagar (pasajero) | Cobrar (conductor) | Historial |
| --- | --- | --- |
| <img src="docs/capturas/pago.png" alt="Selección de tarifa y pago" width="200"> | <img src="docs/capturas/cobro.png" alt="Ingresos del día y cobro activado" width="200"> | <img src="docs/capturas/historial.png" alt="Historial de cobros" width="200"> |

![Panel web con viajes por día y estado de pagos, con datos de ejemplo](docs/capturas/panel.png)

- **App del pasajero:** elegir la tarifa y pagar desde el teléfono.
- **App del conductor:** recibir cobros, ver los ingresos del día y revisar el historial. Se publicó en Google Play.
- **Panel web:** rutas, vehículos, viajes y reportes para los sindicatos.
- **App y panel de terminales:** caja, cobros y venta de boletos.

Llegó a un entorno de pruebas con el flujo completo de pago.

## Cómo funcionaba un pago

```mermaid
sequenceDiagram
  participant P as App del pasajero
  participant C as App del conductor
  participant S as Backend
  P->>S: Registra el teléfono
  S-->>P: Entrega un token de pago firmado
  C-->>P: Se anuncia por Bluetooth
  P->>C: Envía el pago firmado, sin internet
  C->>C: Comprueba la firma y lo guarda
  C->>S: Sincroniza al volver la conexión
```

## Servicios

| Carpeta | Función |
| --- | --- |
| [`bolmi_identify_service`](bolmi_identify_service) | Inicio de sesión, JWT y registro de teléfonos |
| [`bolmi_cert_service`](bolmi_cert_service) | Alta, recuperación y renovación de certificados |
| [`bolmi_pagos_service`](bolmi_pagos_service) | Tokens de pago, recibos y cobros |
| [`bolmi_usuarios_service`](bolmi_usuarios_service) | Usuarios, roles y membresías |
| [`bolmi_sindicato_service`](bolmi_sindicato_service) | Sindicatos |
| [`bolmi_vehiculo_service`](bolmi_vehiculo_service) | Vehículos y permisos |
| [`bolmi_rutas_service`](bolmi_rutas_service) | Rutas, esquinas y recorridos |
| [`bolmi_viajes_service`](bolmi_viajes_service) | Viajes, seguimiento, desvíos y alertas |
| [`bolmi_incidencias_service`](bolmi_incidencias_service) | Incidencias durante el viaje |
| [`bolmi_terminal_service`](bolmi_terminal_service) | Terminales de buses, empresas y taquillas |
| [`bolmi_ticketing_service`](bolmi_ticketing_service) | Boletos, cajas y órdenes de cobro |
| [`packages/bolmi_commons`](packages/bolmi_commons) | Código compartido: seguridad, base de datos y registros |

## Qué mirar primero

- **Pagos:** [`payment_tokens.py`](bolmi_pagos_service/app/services/payment_tokens.py) emite cada token, comprueba el pago y evita que se cobre dos veces.
- **Certificados:** [`enroll_service.py`](bolmi_cert_service/app/services/enroll_service.py) da a cada teléfono su propia identidad.
- **Desvíos:** [`desvio_detector.py`](bolmi_viajes_service/app/services/desvio_detector.py) compara la posición con el recorrido.
- **Registros:** [`log_redactor.py`](packages/bolmi_commons/bolmi_commons/log_redactor.py) oculta claves y datos personales.

## Qué se aprendió

El backend empezó separado en once servicios, pero casi todos compartían la base de datos: era un monolito distribuido. Por eso la nueva versión es un solo backend dividido en módulos.

## Tecnología

Python 3.11, FastAPI, SQLAlchemy, Alembic, PostgreSQL, JWT RS256 y Docker.

## Pruebas

Con [uv](https://docs.astral.sh/uv/):

```bash
uv sync --all-packages --all-extras
cd bolmi_pagos_service
uv run --no-sync pytest
```

Pagos, terminales, boletos y `bolmi_commons` se prueban así, sin configurar nada. En otros servicios las pruebas piden claves propias y algunas quedaron desactualizadas.

El código se publica como muestra: no incluye la configuración ni los datos para levantar el sistema completo.

## De dónde viene

Bolmi es el siguiente paso de [ChaskiRoute](https://github.com/cesarveraa/chaskiroute), un planificador de viajes que obtuvo el tercer lugar en el Premio Nacional a la Innovación Tecnológica (ADSIB, 2025).

## Contacto

Cesar Vera: [LinkedIn](https://www.linkedin.com/in/cesar-mateo-vera) o [cesar.vera.andrade@gmail.com](mailto:cesar.vera.andrade@gmail.com).
