# BookBridge Stripe Sandbox Testing

Contributor: Derrick Greene
Date: December 11, 2026

## Requirements

- Python virtual environment
- Dependencies installed from src/app/requirements.txt
- Stripe sandbox secret key configured in .env
- Reservation hold configured for 10 minutes
- Integrated order_manager.py reservation logic

## Running the Tests

From the repository root:

PYTHONPATH=src python tests/manual/payment_sandbox.py

PYTHONPATH=src python tests/manual/payment_cancellation.py

PYTHONPATH=src python tests/manual/cancellation_security.py

## Observed Results

| Scenario | Result |
|---|---|
| Successful $25 sandbox payment | PASS |
| Declined payment preserves reservation | PASS |
| Duplicate sequential payment verification | PASS |
| Simulated reservation expiration | PASS |
| Payment cancellation releases listing | PASS |
| Stripe session expiration on cancellation | PASS |
| GET cancellation page preserves reservation | PASS |
| Missing CSRF token rejected with HTTP 403 | PASS |
| Valid CSRF token permits cancellation | PASS |
| Seller contact returned after successful payment | PASS |

## Test Oracle

Expected behavior is based on P2 UC-03, FR-06, FR-08,
QR-03, and CON-02.

Successful payment changes the order to paid_escrow
and the listing to reserved.

Unsuccessful payment preserves the pending reservation.

Cancellation releases the listing and expires the
Stripe Checkout session.

## Limitations

- Tests use Stripe sandbox, not real money.
- Tests are manual integration checks.
- Reservation expiration was simulated.
- Webhook processing has not been verified.
- Concurrent payment requests have not been tested.
- Late-payment refund and reconciliation are not implemented.
- Full browser callback integration remains unverified.
- Reservation logic depends on Noah's order_manager.py.
- No payment card details are stored by BookBridge.

