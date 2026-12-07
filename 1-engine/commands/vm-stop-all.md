---
description: "Stop every running CloudLabs lab for the given users. Never starts a lab."
argument-hint: "<job folder> <user numbers, e.g. 01 02 03>"
---

Stop running labs with `vmsetup stop`.

## Input
```
$ARGUMENTS
```

Run `VM_PASS='...' ~/.acceler-vm-setup/venv/bin/vmsetup stop <job> <users> --lanes 6`. A lab that reads `Start - Complete` gets its Stop button clicked and is polled until `Stop - Complete`. The portal text can lag a minute after a stop, so run the command once more for any lab that still reads running, and report the final status per user.
