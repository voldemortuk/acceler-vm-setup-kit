---
description: "Read-only audit of a finished VM setup: starts each lab, checks what a learner would see, stops it again."
argument-hint: "<job folder> <user numbers, e.g. 01 02 03>"
---

Audit the VMs with `vmsetup audit` as step 6 of the `vm-setup` skill.

## Input
```
$ARGUMENTS
```

Run `VM_PASS='...' ~/.acceler-vm-setup/venv/bin/vmsetup audit <job> <users> --lanes 6` with the password the user gave in chat. Report one line per VM that is not clean (reason and screenshot path), open every screenshot listed under `needs_eyes`, and finish with a sweep: every lab must read `Stop - Complete`.
