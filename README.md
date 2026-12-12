# Event Ticketing API

A Django REST Framework backend for selling reserved-seat tickets. Organizers create venues with seat maps and publish events with per-section prices. Attendees hold seats for 10 minutes, check out with a simulated payment and get tickets with QR codes, which organizers scan once at the door. The main design goal is that **two people can never book the same seat**: every write that changes seat availability runs in a database transaction with row locks (`select_for_update`), a unique constraint backs it up, and thread-based tests against PostgreSQL show it holds under concurrent requests.

![Python](https://img.shields.io/badge/python-3.13-blue) ![Django](https://img.shields.io/badge/django-6.1-green)

## Features

- **Accounts and roles**: custom `User` model with `organizer` and `attendee` roles; JWT register, login, refresh and `me` endpoints (SimpleJWT).
- **Venues with seat maps**: create a venue from a compact layout (`sections -> rows x seats per row`); seats are generated in bulk.
- **Events with per-section pricing**: one price per section per event; drafts are only visible to their organizer.
- **Search, filtering, ordering, pagination** on events: category, city, venue, organizer, date range, max price, free-text search.
- **Seat map per event** with live status: `available`, `held`, `sold`, `not_for_sale`.
- **10-minute seat holds**: row-locked so two users can never hold the same seat. Expired holds count as free right away, and a Celery beat task marks them `expired` every minute.
- **Checkout**: turns a hold into an `Order` and one `Ticket` per seat. Payment is simulated (`tok_declined` triggers a decline and the seats stay held).
- **Tickets**: unique 16-character code, PNG QR code endpoint, confirmation email sent by a Celery worker (console backend) only after the order is committed.
- **Check-in**: organizers scan a code once; a second scan gets `409 Conflict`. Only the event's organizer can check its tickets in.
- **Permissions**: organizers manage only their own venues and events; attendees only see their own holds, orders and tickets.
- **OpenAPI docs**: Swagger UI at `/api/docs/`, schema at `/api/schema/` (drf-spectacular, validated in CI with `--fail-on-warn`).
- **Demo data**: `python manage.py seed_demo` creates users, a 74-seat venue and three events (safe to run twice).

## Architecture

```mermaid
flowchart LR
    client["Client<br/>(Swagger UI, curl, QA suite)"] -->|HTTPS + JWT| web["web<br/>Django + DRF<br/>(gunicorn)"]
    web -->|"SQL, row locks"| db[("PostgreSQL")]
    web -->|"queue task after commit"| redis[("Redis<br/>broker")]
    beat["beat<br/>Celery beat"] -->|"every 60 s:<br/>release_expired_holds"| redis
    redis --> worker["worker<br/>Celery worker"]
    worker -->|"mark holds expired"| db
    worker -->|"confirmation email"| mail["Email<br/>(console backend)"]
```

Buying a ticket:

```mermaid
sequenceDiagram
    actor A as Attendee
    participant API as Django API
    participant DB as PostgreSQL
    participant W as Celery worker
    A->>API: POST /api/holds/ {event, seat_ids}
    API->>DB: BEGIN; SELECT seats FOR UPDATE
    API->>DB: any active hold or ticket on these seats?
    API->>DB: INSERT hold (expires in 10 min); COMMIT
    API-->>A: 201 hold
    A->>API: POST /api/holds/{id}/checkout/ {payment_token}
    API->>DB: BEGIN; lock hold + seats; still active and not expired?
    API->>API: simulated payment
    API->>DB: INSERT order + tickets; hold = converted; COMMIT
    API-)W: send_order_confirmation (on commit)
    API-->>A: 201 order with ticket codes + QR links
```

The code is split into four Django apps:

| App | Responsibility |
| --- | --- |
| `accounts` | Custom user, roles, JWT endpoints, shared permission classes |
| `venues` | Venue, Section, Seat and the seat-map generator |
| `events` | Event, EventPrice, filters, seat map endpoint |
| `bookings` | Hold, Order, Ticket, the booking rules in `services.py`, Celery tasks, fake payment gateway |

Views stay thin: the rules for holding, checkout and check-in live in `bookings/services.py`, which makes them easy to test directly and to call from threads in the concurrency tests.

## Tech stack

Python 3.13, Django 6.1, Django REST Framework, SimpleJWT, django-filter, drf-spectacular, PostgreSQL 16 (SQLite fallback), Celery 5 + Redis, qrcode + Pillow, gunicorn, WhiteNoise, Docker Compose, pytest + pytest-django + factory_boy + pytest-cov, ruff, GitHub Actions.

## Quick start

### With Docker Compose

```bash
docker compose up --build
```

This starts PostgreSQL, Redis, the API on <http://localhost:8000>, a Celery worker and Celery beat. The `web` container runs migrations and `seed_demo` on start. Open <http://localhost:8000/api/docs/>.

Confirmation emails are printed in the worker log: `docker compose logs -f worker`.

### Locally (no Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

For the quickest run, edit `.env` to remove the `DATABASE_URL` line (SQLite is used) and set `CELERY_TASK_ALWAYS_EAGER=true` (tasks run inline, so Redis is not needed and emails print in the server console). Then:

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

To run it like production, point `DATABASE_URL` at PostgreSQL, keep `CELERY_TASK_ALWAYS_EAGER=false`, start Redis and run the worker and beat in two more terminals:

```bash
celery -A config worker --loglevel=info
celery -A config beat --loglevel=info
```

### Demo accounts (from `seed_demo`)

| Username | Role | Password |
| --- | --- | --- |
| `organizer` | organizer | `DemoPass123!` |
| `attendee` | attendee | `DemoPass123!` |
| `attendee2` | attendee | `DemoPass123!` |

Events: "Cairo Jazz Night" and "Tech Talks Cairo" (published), "New Year Gala (draft)" (unpublished). The venue "Cairo Demo Arena" has VIP (2x5), Orchestra (4x10) and Balcony (3x8) sections.

## API examples

```bash
API=http://localhost:8000/api

# Log in (returns access + refresh tokens)
TOKEN=$(curl -s -X POST $API/auth/login/ -H 'Content-Type: application/json' \
  -d '{"username":"attendee","password":"DemoPass123!"}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["access"])')

# Register a new user
curl -X POST $API/auth/register/ -H 'Content-Type: application/json' \
  -d '{"username":"sara","email":"sara@example.com","password":"Str0ng-pass!","role":"attendee"}'

# Search and filter events
curl "$API/events/?search=jazz&city=cairo&category=concert&ordering=starts_at&page_size=10"

# Seat map with live status
curl $API/events/1/seats/

# Hold two seats for 10 minutes
curl -X POST $API/holds/ -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"event":1,"seat_ids":[1,2]}'
# -> 201 {"id":1,"status":"active","total":"3000.00","expires_at":"...", ...}
# If another user already holds a seat: 409 {"detail":"...","unavailable_seats":[1]}

# Check out (simulated payment; use "tok_declined" to test a decline -> 402)
curl -X POST $API/holds/1/checkout/ -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"payment_token":"tok_visa"}'
# -> 201 {"id":1,"total":"3000.00","tickets":[{"code":"B599555EDD5D1667","qr_url":"..."}, ...]}

# Release a hold instead of buying
curl -X DELETE $API/holds/1/ -H "Authorization: Bearer $TOKEN"

# My orders and tickets, and a ticket's QR code
curl $API/orders/ -H "Authorization: Bearer $TOKEN"
curl $API/tickets/ -H "Authorization: Bearer $TOKEN"
curl -o ticket.png $API/tickets/B599555EDD5D1667/qr/ -H "Authorization: Bearer $TOKEN"

# Organizer checks the ticket in at the door (second scan -> 409)
ORG=$(curl -s -X POST $API/auth/login/ -H 'Content-Type: application/json' \
  -d '{"username":"organizer","password":"DemoPass123!"}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["access"])')
curl -X POST $API/tickets/check-in/ -H "Authorization: Bearer $ORG" -H 'Content-Type: application/json' \
  -d '{"code":"B599555EDD5D1667"}'

# Organizer creates a venue and an event
curl -X POST $API/venues/ -H "Authorization: Bearer $ORG" -H 'Content-Type: application/json' \
  -d '{"name":"Small Theatre","city":"Giza","layout":[{"name":"Stalls","rows":5,"seats_per_row":12}]}'
curl -X POST $API/events/ -H "Authorization: Bearer $ORG" -H 'Content-Type: application/json' \
  -d '{"title":"Stand-up Night","category":"comedy","venue":2,"starts_at":"2027-03-01T19:00:00Z",
       "is_published":true,"prices":[{"section":4,"price":"250.00"}]}'
```

### Endpoint summary

| Method | Path | Who |
| --- | --- | --- |
| POST | `/api/auth/register/`, `/api/auth/login/`, `/api/auth/refresh/` | anyone |
| GET | `/api/auth/me/` | logged in |
| GET / POST | `/api/venues/` | read: anyone, create: organizer |
| GET / PATCH / DELETE | `/api/venues/{id}/` | write: owner |
| GET / POST | `/api/events/` | read: anyone, create: organizer |
| GET / PATCH / DELETE | `/api/events/{id}/` | write: owner |
| GET | `/api/events/{id}/seats/` | anyone |
| GET / POST | `/api/holds/` | attendee (own holds) |
| GET / DELETE | `/api/holds/{id}/` | attendee (own hold) |
| POST | `/api/holds/{id}/checkout/` | attendee (own hold) |
| GET | `/api/orders/`, `/api/orders/{id}/` | buyer |
| GET | `/api/tickets/`, `/api/tickets/{code}/`, `/api/tickets/{code}/qr/` | buyer or event organizer |
| POST | `/api/tickets/check-in/` | organizer of the ticket's event |

Status codes worth knowing: `409` seat taken / hold not active / ticket already checked in, `402` payment declined, `403` wrong role or not the owner.

## Running the tests

```bash
pytest                                  # SQLite: 60 tests, 4 PostgreSQL-only tests skipped
pytest --cov                            # with a coverage report

# Full suite including the concurrency tests (needs PostgreSQL):
DATABASE_URL=postgres://ticketing:ticketing@localhost:5432/ticketing pytest --cov
```

The suite has 64 tests (99% line coverage on PostgreSQL). `tests/test_concurrency.py` starts several threads at the same moment that try to hold the same seat, check out the same hold twice, or scan the same ticket at two doors, and asserts that exactly one wins. It adds a short pause inside the critical section, so with the `select_for_update` calls removed these tests fail.

CI (`.github/workflows/ci.yml`) runs ruff, `manage.py check`, a missing-migrations check, OpenAPI schema validation and the tests on both PostgreSQL and SQLite.

## Project structure

```
event-ticketing-api/
├── config/              settings (env-driven), urls, celery app, pagination
├── accounts/            User model with roles, JWT auth views, permissions
├── venues/              Venue / Section / Seat models, seat-map generation
├── events/              Event / EventPrice, filters, seat map endpoint
│   └── management/commands/seed_demo.py
├── bookings/
│   ├── models.py        Hold, Order, Ticket (+ unique event/seat constraint)
│   ├── services.py      hold, release, checkout, check-in (locking lives here)
│   ├── tasks.py         Celery: release_expired_holds, send_order_confirmation
│   ├── payments.py      fake payment gateway
│   ├── exceptions.py    409 / 402 API errors
│   └── views.py         holds, orders, tickets, QR, check-in endpoints
├── tests/               pytest + factory_boy tests, including concurrency tests
├── docs/INTERVIEW_NOTES.md
├── Dockerfile, docker-compose.yml, .env.example
└── .github/workflows/ci.yml
```

## Configuration

All settings come from environment variables (see `.env.example`): `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `DATABASE_URL`, `CELERY_BROKER_URL`, `CELERY_TASK_ALWAYS_EAGER`, `EMAIL_BACKEND`, `JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS`, `SEAT_HOLD_MINUTES` (default 10) and `MAX_SEATS_PER_HOLD` (default 10).

## License

MIT, see [LICENSE](LICENSE).
