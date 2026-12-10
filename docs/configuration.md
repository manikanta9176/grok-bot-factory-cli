# Configuration format

Each bot definition uses the versioned botfactory/v1 format. It is a portable source description, not an official Grok schema.

~~~yaml
apiVersion: botfactory/v1
kind: Bot
metadata:
  id: log-reviewer
  name: Log Reviewer
  version: 0.1.0
spec:
  provider: grok
  role: Investigate deployment logs and explain likely causes.
  instructions: instructions.md
  skills:
    - skills/log-triage
  integrations:
    - dFlow
  routines: []
  approval_required:
    - Changing infrastructure
    - Contacting customers
~~~

Instructions, memory summaries, knowledge files, and skill folders live beside the manifest. Paths must stay inside the repository. A skill folder must contain SKILL.md.

The provider field identifies the first target. It does not guarantee every field is supported by that provider. Routine triggers, integrations, and approval rules must be mapped and reviewed on the target platform.

Never put passwords, API keys, OAuth tokens, or private key files in this repository. Store only the name of an integration and the manual setup required.

Use the optional `spec.handoff` path for a human setup guide. The pack command includes this file alongside the bot definition.
