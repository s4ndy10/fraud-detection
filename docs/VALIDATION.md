# Validation Record

Verification on the local Linux workspace, Python 3.14, using synthetic data only. Commands run from the project directory. No production deployment or benchmark is implied.

## Automated Checks

- `python -m pytest -q`: backend checks cover seeded rule categories, threshold boundaries, idempotent/concurrent submissions, conflicting IDs, strict validation, rejected-credential redaction, temporal ordering, statistical baseline, case decisions, rule versions, rollback on audit failure, audit tamper/tail detection, simulations, graph/metrics, authentication and persistence. Artifact tests check documentation links and OpenAPI consistency.
- `python -m compileall -q backend tests scripts`: Python syntax compilation.
- `node --check frontend/app.js`: JavaScript syntax validation.
- `python samples/validate_configs.py`: YAML/JSON parsing, 20 design-rule schema checks, depth-budget rejection, four dashboard structures, topic inventory and Protobuf compilation. This does not validate vendor admission schemas or run PromQL.
- `docker compose config --quiet`: Compose syntax resolution only.
- `python scripts/browser_smoke.py`: Chromium exercised all four scenarios, 26 decision counts, transaction filtering/inspection, rule creation, case resolution, audit verification, entity graph, manual submission and 390px mobile layout. No page JavaScript errors or horizontal overflow observed.

## Reproduce Browser Checks

The smoke test expects an empty database and an unauthenticated localhost test server. Never run it against real or shared data. Install `playwright` separately with pip and run `python -m playwright install chromium`. Start uvicorn with `FRAUD_DB_PATH` set to a **new disposable path**, then run `scripts/browser_smoke.py`. `FRAUD_TEST_URL` optionally changes the URL. The script adds 27 synthetic transactions, one rule and one case resolution; it does not delete anything.

## Limits and Blockers

Docker daemon access is denied at `/var/run/docker.sock` in this environment. No container build/start was verified; do not infer a successful image build from Compose parsing. Kubernetes, Istio, Kafka, Neo4j, Redis, gateway, dashboards and external notifications were not deployed. Real trained-model inference, regulatory conformance, access-role segregation, performance targets and disaster recovery remain unverified designs. Mermaid files are source, not rendered/visually reviewed image exports.

The dependency set emits a Starlette TestClient warning about its httpx integration. Tests pass, but the test-client dependency migration should be reviewed before tightening dependency pins. Dependencies currently use bounded ranges, not a frozen reproducible production lockfile.
