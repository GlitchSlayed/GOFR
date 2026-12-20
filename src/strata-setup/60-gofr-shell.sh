# GOFR interactive conveniences. No login shell changes or system command overrides.
if [ -n "${BASH_VERSION:-}" ]; then
    case "$-" in
        *i*)
            if [ -x /usr/bin/zoxide ]; then
                eval "$(/usr/bin/zoxide init bash)"
            fi
            if [ -x /usr/bin/starship ]; then
                eval "$(/usr/bin/starship init bash)"
            fi
            ;;
    esac
fi
