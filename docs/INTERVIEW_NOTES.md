# Interview notes: Event Ticketing API

Notes for explaining this project out loud. Plain English first, file names second.

## 1. How the system works, end to end

1. **Accounts.** A user registers as an `organizer` or an `attendee` (`accounts/models.py`). Logging in returns two JWTs: a short-lived *access* token (30 min) sent as `Authorization: Bearer ...` on every request, and a *refresh* token (7 days) used to get a new access token. No sessions are stored on the server.
2. **Venue and seat map.** An organizer creates a venue with a layout like `[{"name": "VIP", "rows": 2, "seats_per_row": 5}]`. `Venue.add_section()` (`venues/models.py`) generates rows A, B, ... and seats 1..N with one `bulk_create`. The seat map cannot be changed later, because tickets point at those seats.
3. **Event and prices.** The organizer creates an event at a venue with one price per section (`EventPrice`). A section with no price is simply not for sale. Events start as drafts (`is_published=false`) that only their organizer can see.
4. **Browsing.** Anyone can list published events with filters (`events/filters.py`), search, ordering and pagination, and can view an event's seat map (`GET /api/events/{id}/seats/`), where every seat is `available`, `held`, `sold` or `not_for_sale`.
5. **Hold.** An attendee picks seats and calls `POST /api/holds/`. `create_hold()` in `bookings/services.py` locks those seat rows, checks that nobody else holds or owns them, and creates a `Hold` that expires in 10 minutes.
6. **Checkout.** `POST /api/holds/{id}/checkout/` calls `checkout()`: lock the hold and its seats, make sure the hold is still active and not expired, "charge" the card (`bookings/payments.py` is a fake gateway), create an `Order` and one `Ticket` per seat, and mark the hold `converted`. After the transaction commits, a Celery task emails the ticket codes.
7. **Ticket.** Each ticket has a random 16-character code and a QR code endpoint (`/api/tickets/{code}/qr/`) that returns a PNG made with the `qrcode` library.
8. **Check-in.** At the door the organizer scans the QR code and the app calls `POST /api/tickets/check-in/` with the code. `check_in()` locks the ticket row; the first scan saves `checked_in_at`, any later scan gets `409 Conflict`.
9. **Cleanup.** Celery beat runs `release_expired_holds` every minute and marks old holds `expired`. The app never depends on this task being on time: an expired hold is already treated as free when seats are read or held.

## 2. Why each technology

| Choice | Why |
| --- | --- |
| **Django + DRF** | Batteries included (ORM, migrations, admin, auth) and DRF gives serializers, viewsets, permissions, pagination and the browsable API. Fast to build a clean REST API. |
| **SimpleJWT** | Stateless auth that suits an API used by mobile apps or a separate frontend; the standard DRF package for JWT. |
| **PostgreSQL** | Real row-level locks (`SELECT ... FOR UPDATE`), proper transactions and constraints. The whole "no double booking" idea depends on this. |
| **SQLite fallback** | Anyone can clone and run it in one minute without installing a database. The concurrency tests are skipped there. |
| **Celery + Redis** | Sending email or cleaning up holds should not slow down the HTTP request. Celery runs background tasks; Redis is the message broker. Celery beat is the scheduler. |
| **django-filter** | Declarative filters (`EventFilter`) instead of hand-written query parameter parsing. |
| **drf-spectacular** | Generates an OpenAPI 3 schema from the code, plus Swagger UI at `/api/docs/`. Useful for the QA team and frontend developers. |
| **dj-database-url + python-dotenv** | Twelve-factor style config: the same code runs locally, in Docker and in CI, only environment variables change. |
| **pytest + factory_boy** | Short readable tests with fixtures; factories build valid objects without long setup code. |
| **Docker Compose** | One command starts the API, database, Redis, worker and beat exactly as they run together. |
| **WhiteNoise + gunicorn** | gunicorn is a production WSGI server; WhiteNoise serves static files (admin, browsable API) without nginx. |

## 3. The hardest parts, explained simply

### a) Two people must never get the same seat (`bookings/services.py`)

The danger is a *race condition*: user A checks "is seat 5 free?" and gets yes, user B checks at the same moment and also gets yes, then both create a hold. Checking first and writing later is not safe on its own.

The fix: inside `transaction.atomic()`, the first thing `create_hold()` does is `Seat.objects.select_for_update(of=("self",))...order_by("id")`. In PostgreSQL this is `SELECT ... FOR UPDATE`, which locks those rows until the transaction ends. If B asks for the same seat, B's query **waits** until A commits, and then B sees A's hold and gets `409`.

Details worth mentioning:
- `order_by("id")`: everyone locks seats in the same order, so two requests for overlapping seats cannot deadlock (A holds seat 1 and waits for 2 while B holds 2 and waits for 1).
- `of=("self",)`: the query joins section and venue; without this, PostgreSQL would lock those rows too and every hold in the venue would queue up behind each other.
- **Backup at the database level:** `Ticket` has a `UniqueConstraint(event, seat)`, and `Order.hold` is one-to-one. Even if the code had a bug, the database would refuse a second ticket for the same seat. `checkout()` turns that `IntegrityError` into a clean `409`.

### b) Holds that expire (`bookings/models.py`, `bookings/tasks.py`)

A hold has `expires_at`. There are two layers:
- **At read time:** `Hold.objects.active()` only returns holds with `status=active` **and** `expires_at > now`. So the second a hold expires, the seat is free again, even if Celery is down.
- **Background cleanup:** Celery beat runs `release_expired_holds` every 60 seconds and changes the status to `expired`, so the data stays tidy and reports are correct.

A subtle bug I avoided: in `checkout()`, the expiry check happens **after** taking the locks. If I checked first, a request could pass the check at 9:59, wait for a lock, and by the time it got the lock someone else might have legally held the expired seats at 10:01. Checking after the lock means the time is checked at the moment we actually own the rows.

### c) Proving it with tests (`tests/test_concurrency.py`)

Unit tests run one request at a time, so they cannot show a race condition. These tests start 3 to 5 threads, use a `threading.Barrier` so they all start at the same moment, and run against real PostgreSQL (`django_db(transaction=True)`, so each thread has its own connection and real commits). They check that exactly one thread wins when:
- several users hold the same seat,
- one hold is checked out twice (a double click),
- one ticket is scanned at two doors at once.

To make sure the tests really catch the bug, they add a 0.2-second pause between the check and the write. I removed the `select_for_update` calls on purpose and confirmed all four tests fail, then put the locks back and they pass. That is the "how do you know your test works?" answer.

### d) Doing work after commit (`checkout()` and `send_order_confirmation`)

If I queued the email task inside the transaction and the transaction then rolled back (for example payment declined), the customer would get an email for an order that does not exist. Also, the worker could start before the commit and not find the order. `transaction.on_commit(...)` queues the task only after the order is saved. In tests, pytest-django's `django_capture_on_commit_callbacks` runs those callbacks so the email can be checked in `mail.outbox`.

## 4. Likely interview questions with short answers

1. **What happens if two users click "hold" on the same seat at the same millisecond?**
   Both requests try to lock the seat row with `SELECT FOR UPDATE`. One gets the lock; the other waits. The winner creates the hold and commits; the loser then sees the hold and gets `409` with the seat IDs. `test_concurrent_holds_on_one_seat_only_one_wins` proves it.

2. **Why not just rely on the unique constraint?**
   The constraint only exists on tickets, not holds, because a seat can have many old expired holds. Locks stop the conflict early with a friendly error; the constraint is a safety net in case of a bug.

3. **Why `select_for_update` and not optimistic locking (a version column)?**
   Seats are a hot spot where conflicts are likely, and a user would rather wait 20 ms than get a "try again" error. Pessimistic locks fit that. Optimistic locking is better when conflicts are rare.

4. **What if Celery beat is down?**
   Nothing breaks. Expired holds are already treated as free in every query through `Hold.objects.active()`. The beat task only updates the status field.

5. **Why is the payment inside the transaction? Is that a problem?**
   Here the payment is fake and instant, so it is fine. With a real gateway I would not hold database locks during a slow network call: I would create the order as `pending`, call the gateway outside the transaction, then confirm it (and handle the webhook and idempotency keys).

6. **How do you stop an organizer from editing another organizer's event?**
   `IsOwnerOrganizerOrReadOnly` (`accounts/permissions.py`): reads are open, creating needs the organizer role, and `has_object_permission` compares `obj.organizer_id` to the user. Tests cover the 403.

7. **How do attendees not see other people's tickets?**
   The queryset is filtered by the user (`Ticket.objects.filter(Q(order__user=user) | Q(event__organizer=user))`), so other tickets return 404, not 403, which also hides whether they exist.

8. **How do you prevent a ticket from being used twice at the door?**
   `check_in()` locks the ticket row, rejects it if `checked_in_at` is already set, otherwise saves the time. Two scanners at once are serialized by the lock.

9. **How did you avoid N+1 queries?**
   `select_related` for foreign keys and `prefetch_related` for lists (`prices__section`, `seats__section`, `tickets__seat__section`) in the viewsets' `get_queryset`. `min_price` is computed with a single `annotate(Min(...))`.

10. **Why put the logic in `services.py` instead of the views or serializers?**
    The rules (locking, checks, payment) are business logic, not HTTP. Keeping them in plain functions makes the views tiny and lets tests and threads call them directly.

11. **How is the project configured for different environments?**
    Everything comes from environment variables (`.env.example`). `DATABASE_URL` picks PostgreSQL or SQLite; `CELERY_TASK_ALWAYS_EAGER=true` runs tasks inline for a quick demo.

12. **How did you test it, and what is the coverage?**
    64 pytest tests (60 run on SQLite, 4 concurrency tests need PostgreSQL), 99% line coverage on PostgreSQL. CI runs them on both databases plus lint, migration checks and OpenAPI schema validation. As a tester, I also wrote negative cases: declined payment, expired hold, double checkout, wrong role, wrong owner, second scan.

## 5. Things I'd improve next

- **Real payments:** Stripe/Paymob with `pending -> paid` orders, webhooks and idempotency keys; move the gateway call outside the locked transaction.
- **Refunds and cancellations** (a ticket `status` and freeing the seat), and an event cancellation flow.
- **Rate limiting** on holds (DRF throttling) so one user cannot hold seats in a loop to block an event.
- **Signed QR payloads** (HMAC or a signed JWT) so a scanner can validate offline, instead of a plain code.
- **Caching the seat map** in Redis for very popular events, invalidated on hold/checkout.
- **Organizer reports:** sales per section, check-in rate.
- **Email:** HTML templates and attaching the QR codes.
- **Observability:** structured logging, Sentry, Celery monitoring (Flower).
- **Load test** with Locust to measure how many holds per second the locking design handles.
