# data/

Populated by **B-2 (R3)** — see `docs/superpowers/plans/12-revival-spec.md`.

Files expected here (R3 task):
- `occ_locations.csv` — ServiceHub location codes to region mapping
- `partner_contacts.csv` — partner contact details
- `service_zones.csv` — service zone definitions

This directory ships empty from the repo. The `.gitkeep` file ensures `COPY data/ data/`
in the Dockerfile succeeds from a clean checkout. The CSVs are a separate R3 data-load
task and are NOT committed to source control (they contain operational data).
