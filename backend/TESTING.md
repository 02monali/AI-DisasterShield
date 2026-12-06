# Testing Strategy

## Safe default

Run `pytest` from `/app`. The default `pytest.ini` collects only `backend/tests_isolated`.
This suite uses:

- `mongomock-motor` for an in-memory MongoDB-compatible database;
- FastAPI dependency overrides for local Citizen, Rescue Team and Administrator identities;
- local object-storage and AI stream doubles;
- locally generated RSA keys for Clerk claim validation;
- no configured MongoDB, Clerk, managed storage or AI writes.

It covers Operations Dashboard, Incident Triage, Risk Simulator, Access Control,
Evidence Management, retention, MongoDB persistence, API security, role permissions,
incident state transitions and AI streaming contracts.

## Frontend tests

Run `CI=true yarn test --watchAll=false` in `/app/frontend`. Component tests mock API
calls and managed identity hooks; they never write to external services.

## Live integration suite

Legacy tests under `backend/tests` are excluded from default collection and marked
as live integration tests. Even if that directory is targeted, they skip unless
`RUN_LIVE_INTEGRATION=1` is explicitly set. Use them only against an approved staging
environment with staging-only credentials and database.

Never point live integration tests at production data. Never store generated session
tokens or private-auth JSON on disk.