# Scripts

Bash scripts run on the panel Pi. Conventions (from Jeff's terminal standards):

- Start with `clear`, a START banner with script name and time, and an END banner with elapsed `mm:ss`.
- Colors: cyan info, green success, yellow warning (continue), red fatal (`exit 1`).
- Soft error handling: warn and continue unless the failure is fatal.
- Anything destructive lists what it will change and waits for a typed `yes`, then verifies.
- Never echo or log secret values; read them with hidden prompts into root-only files.
