#!/bin/sh
set -eu

install_botfactory() {
    release="v0.2.1"
    source_url="https://github.com/manikanta9176/grok-bot-factory-cli/archive/refs/tags/$release.tar.gz"
    python=${BOTFACTORY_PYTHON:-python3}
    data_dir=${XDG_DATA_HOME:-"$HOME/.local/share"}/grok-bot-factory-cli
    bin_dir=${BOTFACTORY_BIN_DIR:-"$HOME/.local/bin"}
    entry="$bin_dir/botfactory"
    executable="$data_dir/venv/bin/botfactory"

    if ! command -v "$python" >/dev/null 2>&1 ||
        ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
        printf '%s\n' 'Install Python 3.10 or newer, or set BOTFACTORY_PYTHON to its path.' >&2
        exit 1
    fi

    if [ -e "$entry" ] || [ -L "$entry" ]; then
        if [ ! -L "$entry" ] || [ "$(readlink "$entry")" != "$executable" ]; then
            printf '%s\n' "A different executable already exists at $entry. Set BOTFACTORY_BIN_DIR to another directory." >&2
            exit 1
        fi
    fi

    mkdir -p "$data_dir" "$bin_dir"
    "$python" -m venv "$data_dir/venv"
    "$data_dir/venv/bin/python" -m pip install --upgrade "$source_url"
    if [ ! -L "$entry" ]; then
        ln -s "$executable" "$entry"
    fi

    printf '\n%s\n' "Installed $entry"
    case ":$PATH:" in
        *":$bin_dir:"*) printf '%s\n' 'Run botfactory --help to get started.' ;;
        *) printf '%s\n' "Add $bin_dir to your PATH, or run \"$entry\" --help." ;;
    esac
}

install_botfactory "$@"
