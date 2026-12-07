# Changelog

## 0.1.0

First version. Generalized from a one-off script that set up 25 CloudLabs Windows VMs.

- Recipe-driven engine: Edge shortcuts, favorites, tabs, desktop icons, custom per-account steps.
- Commands: check, capture, run, audit, stop, status, session, act.
- Parallel lanes with a ticker, a stop sweep after every run, a read-only audit as the definition of done.
- Skill `vm-setup` with a short interview; slash commands `/vm-setup`, `/vm-audit`, `/vm-stop-all`.
