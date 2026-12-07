# AI DisasterShield — Product Requirements & Delivery Record

## Original Problem Statement
Build a premium, production-quality, full-stack disaster intelligence and emergency response platform for citizens, rescue teams and administrators. The MVP must include a polished public site, secure role-based authentication, citizen and command dashboards, incident reporting with GPS/manual location and photo evidence, an explainable disaster-risk engine, interactive Leaflet/OpenStreetMap mapping, MongoDB persistence, multilingual AI safety guidance, and clearly labelled demonstration data. It must not misrepresent a rule score as trained ML, fake live weather, invent official alerts, or expose non-functional controls.

## Product Decisions
- Authentication: Emergent-managed email/password identity.
- First administrator: verified `ramrute44@gmail.com` on first sign-in.
- Roles: `citizen`, `rescue`, `administrator`; server-derived from MongoDB on every request.
- AI: GPT 5.6 Terra, streamed from the backend in English, Hindi and Marathi.
- Evidence: Emergent managed object storage; only protected object references are stored in MongoDB.
- Weather: realistic, explicitly labelled demonstration records; no live-weather claims.

## User Personas
1. **Citizen** — reviews local risk, nearby incidents and shelters; reports emergencies; tracks personal reports; asks for preparedness guidance.
2. **Rescue Team Member** — reviews assigned incidents, evidence and field resources; updates response status.
3. **Administrator** — monitors the operational picture, verifies/triages incidents, assigns teams, creates explainable assessments and manages roles.
4. **Public Visitor / Judge** — explores the product vision, risk pulse and sample incident grid before creating an account.

## Architecture Decisions
- **Frontend:** React 19, React Router, Clerk components, React Leaflet/OSM, Axios, Sonner, responsive CSS design system.
- **Backend:** FastAPI, Pydantic validation, Clerk JWT verification, centralized role dependencies, Motor/PyMongo, streaming SSE AI responses.
- **Database:** MongoDB collections for users, incidents, risk assessments, weather records, shelters, rescue teams, emergency resources, files and chat messages.
- **Authorization:** deny-by-default RBAC plus record ownership/assignment scopes. Citizens access their own private reports/evidence; rescue members access records assigned to their team; administrators access command resources.
- **Risk engine:** weighted deterministic rule assessment using rainfall, weather, terrain, drainage saturation and historical incident frequency. Displayed factor contributions always sum to the displayed 0–100 score.
- **Storage:** private managed objects under app/user-prefixed UUID paths; files are retrieved through authorized backend routes.
- **Demonstration mode:** seeded records carry `data_origin: sample` and visible disclaimers.

## Core Requirements (Static)
- No broken routes, empty dashboards, fake live data, fake rescue confirmations or non-functional controls.
- Every private API is authenticated; role and record scope are enforced by the backend.
- Incident reports support validated type, severity, description, coordinates, location name and actual image-content validation.
- Each report returns a unique incident ID and exposes status tracking.
- Map distinguishes incidents, shelters and risk zones with working layer controls and responsive navigation.
- AI guidance must be educational, multilingual and explicitly not an official alert or dispatch service.
- All core flows require loading, validation, error and recovery states.

## Implemented — 2026-12-06
- Premium responsive public landing page, managed sign-in/sign-up pages and role gateway.
- Citizen dashboard with demonstration weather, explainable local risk, nearby reports, shelters, personal report status, map and AI assistant.
- Real incident submission with location capture/manual coordinates, managed image upload, unique tracking ID and protected evidence access.
- Administrator command centre with metrics, interactive map, incident triage, status changes, team assignment/unassignment, risk simulator and access control.
- Rescue operations dashboard with assigned queue, status actions, protected evidence and resource inventory.
- MongoDB indexes, realistic labelled sample seed data and API-backed dashboards.
- GPT 5.6 Terra streaming guidance and persistent per-user chat history in English, Hindi and Marathi.
- Recoverable wrong-role/network errors, mobile Map shortcut, strict whitespace/image validation and consistent risk arithmetic.

## Quality & Production-Readiness Pass — 2026-12-06
- Completed full regression across public, Citizen, Rescue Team and Administrator experiences.
- Added bounded full PNG/JPEG/WEBP decoding, explicit coordinate confirmation, privacy-safe map DTOs and Mongo-backed request throttles.
- Added database-aware health readiness, contextual AI history across reloads and duplicate-action prevention.
- Added complete DEMO DATA provenance for weather, risks, shelters/capacity, incidents, rescue teams and inventory.
- Improved sticky map navigation, mobile triage affordance, gateway/directory recovery and pending action feedback.
- Final independent verification: **37/37 backend tests, 15/15 browser groups and production build passed**.

## Security Remediation Pass — 2026-12-06
- Derived evidence object extensions exclusively from decoded image content and validated returned user-scoped paths.
- Pinned Clerk JWTs to the managed issuer and trusted application origin.
- Replaced wildcard CORS with the current-app-only origin allowlist and restricted methods/headers.
- Added Administrator-only audited evidence access deletion and automatic 90-day resolved-incident retention.
- Added a protected, idempotent daily retention webhook and platform schedule.
- Reduced public health output to minimal status while preserving database readiness gating.
- Independent post-fix result: **15/15 backend and 10/10 authenticated UI checks passed**; final audit found no Critical/High/Medium functional vulnerabilities.

## Shelter Capacity Tracker — 2026-12-07
- `GET /api/shelters` (any signed-in role): shelters with capacity, occupied, available_spaces, occupancy_percent, availability_status (available / limited <20% / full) and totals; `can_manage` true only for administrators.
- `PATCH /api/shelters/{id}` (administrator only): body `{capacity>=1, 0<=occupied<=capacity}`; available is derived server-side; rate limited (60/5 min); audited in `audit_logs` (resource_type `shelter`, before/after); marks `capacity_source: administrator_update`.
- Citizen dashboard, rescue dashboard and map popups show capacity / occupied / available with status bar; admin command centre has a new "Shelters" tab with inline validated editing.
- Seed uses `$setOnInsert`, so administrator updates persist across restarts. Shelter records themselves remain labelled demo data.

## Shelter Enhancements — 2026-12-07
- Backend module `backend/shelter_routes.py`: registration (`POST /api/shelters`), capacity (`PATCH /api/shelters/{id}`, admin), occupancy (`PATCH /api/shelters/{id}/occupancy`, admin or permitted rescue), team assignment (`PATCH /api/shelters/{id}/assignment`, admin), verification (`PATCH /api/shelters/{id}/verify`, admin), history (`GET /api/shelters/{id}/history`), policy (`GET/PUT /api/shelters/policy`, PUT admin).
- Administrator policy settings (Mongo `settings` doc `shelter_policy`): rescue_update_scope assigned|any (default assigned), registration administrator|administrator_and_rescue (default administrator), alert_mode full_and_near|full_only (default full_and_near; near = >=90%).
- `shelter_history` collection stores registered/baseline/capacity/occupancy points; actor ids are never exposed. Registered shelters use data_origin `registered`, are kept separate from demo records, have a unique normalised name, and rescue-registered ones stay UNVERIFIED until an admin verifies them.
- Dashboards: alert banners (citizen/rescue/admin), shared `ShelterWorkspace` (frontend/src/components/ShelterCapacity.js) with registration form, policy panel, editors and recharts history chart.
- Auth fix: Clerk azp check also trusts the request's own public origin, so sign-in survives preview URL changes (CORS_ORIGINS in backend/.env had gone stale).

## API Surface
### Public
- `GET /api/health`
- `GET /api/public/overview`
- `GET /api/clerk/config`

### Authenticated Shared
- `GET /api/me`
- `GET /api/map-data`
- `GET /api/shelters`
- `POST /api/incidents`
- `GET /api/incidents/{incident_id}`
- `GET /api/files/{file_id}/download`
- `DELETE /api/files/{file_id}` (Administrator)
- `GET /api/assistant/history`
- `POST /api/assistant/chat` (SSE)

### Role Dashboards and Operations
- `GET /api/dashboard/citizen`
- `GET /api/dashboard/rescue`
- `GET /api/dashboard/admin`
- `PATCH /api/incidents/{incident_id}/status`
- `PATCH /api/incidents/{incident_id}/assign`
- `POST /api/risk/assessments`
- `PATCH /api/shelters/{shelter_id}` (Administrator)
- `GET /api/users`
- `PATCH /api/users/{user_id}/role`
- `POST /api/cron/evidence-retention` (private scheduled webhook)

## Working Frontend Routes
- `/` public experience
- `/sign-in/*`, `/sign-up/*` managed identity flows
- `/app` role gateway
- `/citizen`, `/rescue`, `/admin` protected role experiences
- `/report` protected standalone incident-reporting flow

## Verification Record
- Frontend production compilation: successful with no ESLint warnings.
- Saved backend regression suite: **20/20 passed**.
- Confirmed real managed image upload/download, object ownership, assignment isolation, status persistence and explicit unassignment.
- Confirmed 401 anonymous denial, 403 wrong-role denial and 404 unrelated-record concealment.
- Confirmed real GPT 5.6 Terra streaming and persistence in English, Hindi and Marathi.
- Confirmed desktop and 390px mobile layouts, mobile Map access, invalid-input recovery and recoverable wrong-role UI.
- Final quality report: `/app/memory/QUALITY_REPORT.md`.
- Final machine report: `/app/test_reports/iteration_4.json` with no backend, frontend, integration or design defects.
- Post-lint report: `/app/test_reports/iteration_5.json` confirms Ruff, 19/19 focused backend checks, 4/4 browser checks and the production build pass.
- Security verification: `/app/test_reports/iteration_7.json`.
- Security remediation report: `/app/memory/SECURITY_REPORT.md`.

## Remaining Limitations
- Weather records are demonstration data by design and must not be presented as live observations.
- Risk assessments are transparent weighted rules, not trained predictive ML forecasts.
- Shelter/rescue records are realistic demonstration records until connected to an authoritative operational source.
- Clerk can request a new-device email verification challenge during preview password automation; this is expected managed-auth behavior.
- Managed object storage has no supported physical-delete operation; application deletion revokes access and records the retained-object limitation.
- Optional defense-in-depth work remains for global browser security headers and timestamp-bound webhook signatures.

## Prioritized Backlog
### P0 — Before operational field use
- Connect an authoritative weather/rainfall provider and mark provenance/timestamps per record.
- Establish an authority-owned shelter/team data governance and verification process.
- Complete organizational security/privacy review and emergency-communications policy approval.

### P1 — Next Product Phase
- Geospatial radius queries and configurable jurisdiction/ward boundaries.
- Incident timeline comments and administrator-to-rescue field notes.
- Audit-log viewer for status, assignment and role changes.
- Configurable multilingual public safety bulletins with explicit approval workflow.

### P2 — Enhancements
- Offline-first field reporting and delayed upload synchronization.
- Accessibility audit including screen-reader map alternatives.
- Operational analytics exports and incident resolution-time trends.
- Optional authoritative notification channels after policy and provider approval.

## Next Tasks
1. Review the hackathon demo using the owner account and assign at least one test user to each role.
2. Replace demonstration shelter/team records only when authoritative datasets are available.
3. Add jurisdiction-specific live weather integration as the next functional milestone.