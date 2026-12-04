"""cockpit — the operator layer of the Trading Cockpit (markets.digantdc.com).

One command-line entry point (`bin/cockpit`) over the existing pipeline: status,
notifications, the run ledger, the pipeline map, the data warehouse and the
platform atlas. The pipeline scripts in pipeline/ keep working on their own;
this package wraps them, it never replaces them in place.

Plan and state: PLATFORM_BACKEND_STATE.md (repo root).
"""
