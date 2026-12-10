# Grok Bot Factory

Grok Bot Factory keeps reusable AI bot definitions in a version-controlled repository. It helps you create, validate, compare, and package the portable parts of a bot. It does not claim to fully back up or provision a native Grok Bot.

## What is included

- YAML registry and versioned bot definitions
- Python CLI commands: list, create, validate, diff, pack, and push
- Portable Markdown instructions, memory summaries, and Agent Skills
- ZIP packaging with a generated portability checklist
- Explicit notes for Grok account migration and provider-specific setup
- Credential field checks in manifests and exclusion of credential files from packages

## Current limits

Grok Bot templates are partial copies. Account logins, computer state, conversation history, and custom MCP servers or scripts need separate setup. The documented Grok Bot Admin API manages team policies and setup, not individual bot CRUD. See the Grok portability guide.

The included Developer Helper is an example only; it is not an existing or deployed bot.

## Install

Requires Python 3.10 or newer. If you have [pipx](https://pipx.pypa.io/stable/):

~~~sh
pipx install grok-bot-factory
~~~

Run `botfactory --help` to get started, or `pipx upgrade grok-bot-factory` to update.
On macOS or Linux, you can also use the GitHub installer:

~~~sh
curl -fsSL https://github.com/manikanta9176/grok-bot-factory-cli/releases/latest/download/install.sh | sh
~~~

The installer uses a virtual environment in your user directory and puts
`botfactory` in `~/.local/bin` by default. Run `botfactory --help` from any
directory. Re-run the installer to upgrade.

The commands below use the demo registry from a checkout. Clone the repository
and enter it to try the examples:

~~~sh
git clone https://github.com/manikanta9176/grok-bot-factory-cli.git
cd grok-bot-factory-cli
botfactory list
~~~

### Install from source or on Windows

Run the following from that checkout if you prefer a project virtual environment.

~~~sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
~~~

On Windows, activate the virtual environment with .venv\Scripts\activate.

## Use

~~~sh
botfactory list
botfactory validate
botfactory create log-reviewer --name "Log Reviewer" --provider grok
botfactory diff developer-helper --base HEAD
botfactory pack developer-helper --out dist
~~~

The pack command creates a ZIP of the selected bot's manifest and referenced files. The archive is a portable source bundle; it does not create a native bot or carry credentials and account state.

## Add a bot by hand

1. Run botfactory create with an id and display name.
2. Edit the new bots/<id>/bot.yaml and instructions.md.
3. Add skills under the bot folder. Each skill directory needs a SKILL.md.
4. Add setup notes for required integrations. Do not add credentials.
5. Run botfactory validate.
6. Review git diff, then commit the definition.
7. Use botfactory pack before manually importing or recreating it in a provider.

## Registry

registry.yaml is the index of bot definitions. Every entry contains a stable id and a path to its manifest. The manifest and its referenced files are the source of truth for portable configuration.

## Safety

- Keep your real bot definitions and notes in a private repository.
- Never commit API keys, passwords, tokens, or private key files.
- Treat community bot templates and skills like third-party software.
- Keep publishing, production changes, and destructive actions behind explicit human approval.

## Development status

This is an initial personal tool. It has not been connected to a Grok account or used to create a native bot. Provider-specific import and restore automation remains out of scope until a supported API is available and verified.

## Marketing pilot

Run `botfactory pack campaign-editor` and share `dist/campaign-editor.zip`.
The recipient can follow [the handoff guide](examples/campaign-editor/START-HERE.md)
in the extracted folder without installing the CLI. It includes a fictional
campaign brief, draft review criteria, and a place to record the outcome.

## Send a bot to your own GitHub repo

Install Git and the [GitHub CLI](https://cli.github.com/). Sign in as the user
who can write to the destination. For HTTPS, configure Git to use that login.

```sh
gh auth login --hostname github.com
gh auth setup-git --hostname github.com
```

Send the sample to an existing private repository:

```sh
botfactory push campaign-editor --repo YOUR-ACCOUNT/marketing-bots
```

To create a new private repository, add `--create-private` on your first run.
Use the same command without that flag for later updates. The command commits
`bot-bundles/campaign-editor.zip` on the destination's default branch using
your configured Git author identity. You need direct push access to that
branch. Existing public and internal destinations require `--allow-nonprivate`.
Use `--dry-run` to list the bundle files and destination before any GitHub request.
The CLI checks common credential formats. Review the files for private material
and credentials in other formats before sharing.

In GitHub, open the ZIP under `bot-bundles/` and download it. Extract it and
follow the bot's handoff guide to recreate the bot in Grok.
