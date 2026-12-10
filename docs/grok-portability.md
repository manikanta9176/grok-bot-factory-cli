# Grok Bot portability

Grok Bot templates are useful for sharing and rebuilding a bot's portable setup. They are not complete account backups.

| Data or capability | Portable through a template | Follow-up |
|---|---|---|
| Bot identity, description, instructions | Partly | Review the generated copy |
| Eligible skills and selected context | Partly | Review what the template includes |
| First-party plugins | Listed in the template | Reconnect or reinstall when prompted |
| Conversation history | No | Keep any reusable notes in the repository |
| Computer state and signed-in accounts | No | Set up the target account again |
| Custom MCP servers, scripts, and code | No | Reinstall and review separately |
| Routines and approval behavior | Do not assume exact transfer | Recreate and verify in the target account |

Current official references:

- [Grok Bot templates](https://grok.com/guides/bot/templates-for-grok-bot)
- [Create and manage Bots](https://docs.grok.com/grok-bot/bots)
- [Grok Bot Team Bots](https://docs.grok.com/grok-bot/team-bots)
- [Grok Bot Admin API](https://docs.grok.com/build/agents-window/account/teams/admin-api)

The public Team Admin API documents team-level capabilities, rules, access, network policy, and setup manifests. Do not treat it as an API for creating or exporting individual Bot profiles.

## Suggested restore checklist

1. Read the definition and review its diff from the last known version.
2. Create or import a native Grok Bot from the portable instructions.
3. Inspect the template contents before adding it.
4. Reconnect approved integrations and recreate custom MCP servers separately.
5. Restore secrets through the provider's secure settings, never from this repository.
6. Recreate routines and approval rules, then run a read-only sample task.
7. Record which items were restored, changed, or left unsupported.
