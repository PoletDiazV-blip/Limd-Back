# LIMD — Backend (FastAPI + PostgreSQL)

API del Laboratorio Interactivo de Matemáticas Discretas: autenticación por rol, estructura académica,
prácticas, intentos, eventos de interacción y métricas (individuales y por grupo).

## Puesta en marcha

```bash
cp .env.example .env            # edita TODOS los valores (JWT_SECRET, contraseñas)
docker compose up -d db         # PostgreSQL 16 (solo en 127.0.0.1)
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.init_db --demo    # crea tablas + admin (ADMIN_EMAIL/ADMIN_PASSWORD) + datos demo
uvicorn app.main:app --reload   # http://localhost:8000/docs
```

- `--demo` crea `docente@limd.edu.mx` y `estudiante@limd.edu.mx` (contraseña con `--demo-password`,
  por defecto `Limd2026!`), un grupo y una práctica. **Solo para desarrollo.**
- `JWT_SECRET` debe tener ≥ 32 caracteres; la app no arranca si no se define.
- Pruebas: `pip install -r requirements-dev.txt && pytest` (usan SQLite en memoria).

## Autenticación
`POST /auth/login` → `{access_token}`. Enviar `Authorization: Bearer <token>`. La app web y la de
escritorio usan el mismo token y las mismas reglas de rol (RF-12). El rol se lee de la BD en cada
petición, así que una baja lógica surte efecto de inmediato.

## Endpoints principales
| Área | Endpoints | Roles |
|---|---|---|
| Auth | `POST /auth/login`, `GET /auth/me` | todos |
| Usuarios (RF-02) | `POST/GET/PATCH/DELETE /users` (DELETE = baja lógica) | admin |
| Estructura (RF-03/04) | `/subjects`, `/periods`, `/groups`, `/groups/{id}/students` | admin escribe; docente lee sus grupos |
| Prácticas (RF-05) | `POST/GET/PATCH /practices`, `POST /practices/{id}/assignments`, `GET /assignments` | docente/admin; estudiante lee las suyas |
| Intentos (RF-06) | `POST /attempts/start`, `POST /attempts/{id}/submit`, `GET /attempts` | estudiante ejecuta; docente consulta |
| Eventos (RF-07) | `POST /events`, `POST /events/batch`, `GET /events` | autenticados (solo propios; docente ve sus grupos) |
| Métricas (RF-08/09) | `GET /metrics/students/{id}`, `GET /metrics/groups/{id}` | docente/admin (estudiante: solo las suyas) |

Las métricas se calculan **solo a partir de intentos y eventos reales** guardados por la API.
Eventos generados automáticamente: `acceso` (login), `practica_inicio`, `envio`, `practica_fin`.
El cliente de escritorio debe enviar `operacion`, `ejecucion`, `error`, `sesion_*`, `asistencia`.

## Reglas de negocio
- Un intento por actividad queda "en progreso" hasta enviarse; iniciar de nuevo lo reanuda.
- `max_attempts` y `due_date` se validan en servidor. `score ≤ max_score`.
- Éxito = `score ≥ PASS_RATIO × max_score` (0.6 por defecto).
- El docente solo accede a sus grupos, sus prácticas y a los estudiantes de sus grupos.

## Pendiente / limitaciones conocidas
- La puntuación la reporta el cliente; para blindarla, el servidor debería re-ejecutar la validación.
- Sin límite de intentos de login ni migraciones Alembic (se usa `create_all`).
- Sin Dockerfile/despliegue de la API ni integración con ONNX todavía.
- Probado con SQLite; falta una corrida de pruebas contra PostgreSQL real.
