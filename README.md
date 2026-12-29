# KyaniteLabs `.github`

Shared defaults for Kyanite Labs org repositories (GitHub + Forgejo).

## What’s in this repo

| Path | Job |
| --- | --- |
| [`profile/README.md`](profile/README.md) | Public GitHub org profile |
| [`DESIGN-SYSTEM.md`](DESIGN-SYSTEM.md) | Canonical KyaniteLabs GitHub visual design system |
| `.gitea/workflows/` | Node / Python / Docker CI templates for Forgejo |
| `.github/workflows/` | Agent-law + org CI on GitHub |
| `workflow-templates/` | Reusable GitHub workflow templates |
| `docs/agent-law/` | Shared agent workflow rules |
| `scripts/provision-agent-law.py` | Copy agent-law into target repos |
| [`docs/CI_PROFILES.md`](docs/CI_PROFILES.md) | Qualified project CI profiles and rollout |
| [`scripts/ci_experiment.py`](scripts/ci_experiment.py) | Compare retained CI evidence against a declared budget; [usage](docs/CI_EXPERIMENTS.md) |
| [`scripts/structure_signals.py`](scripts/structure_signals.py) | Layer 6 structure signals (duplication, large files, complex Python functions) reported in CI evidence |
| `.github/pull_request_template.md` | PR template |

Product install paths and feature docs live in each product repository—not here.

<!-- EMPOWER_ORCHESTRATOR:START -->
## Agent-law contribution rule

This repository follows the Empower Orchestrator law in `docs/agent-law/empower-orchestrator.md`.

If a change exposes a repeated task or repeated agent failure, contributors and agents should either ship the smallest durable prevention artifact or explain why this PR is intentionally one-off.

Automation and durable system changes require the scale/severity/reversibility/predictability blast-radius check before dispatch.
<!-- EMPOWER_ORCHESTRATOR:END -->
