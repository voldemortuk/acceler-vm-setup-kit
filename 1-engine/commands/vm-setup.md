---
description: "Set up a batch of CloudLabs Windows VMs the same way: short interview, sample-VM capture, recipe, parallel run, stop sweep, read-only audit."
argument-hint: "<what the VMs should look like, or an existing job folder>"
---

Run the `vm-setup` skill for this request.

## Input
```
$ARGUMENTS
```

If the input names an existing job folder (one that holds `recipe.json`), start at step 3 of the skill with `vmsetup check`. Otherwise start at step 1, the interview. Follow the skill's rules on passwords, lanes and stopping labs.
