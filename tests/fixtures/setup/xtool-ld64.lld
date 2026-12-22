#!/bin/sh

set -eu

case "$0" in
    */*) script_path="$0" ;;
    *) script_path="$(command -v "$0")" ;;
esac
case "$script_path" in
    /*) script_dir="${script_path%/*}"; [ -n "$script_dir" ] || script_dir="/" ;;
    */*) script_dir="${script_path%/*}" ;;
    *) script_dir="." ;;
esac
bin_dir="$(CDPATH= cd -P "$script_dir" && pwd -P)"

find_argument_value() {
    argument_name="$1"
    shift

    while [ "$#" -gt 0 ]; do
        if [ "$1" = "$argument_name" ]; then
            shift
            if [ "$#" -gt 0 ]; then
                argument_value="$1"
                return 0
            fi
            return 1
        fi
        shift
    done

    return 1
}

relocatable=
for argument do
    if [ "$argument" = "-r" ]; then
        relocatable=1
    fi
done

if [ -n "$relocatable" ]; then
    missing_argument=

    if find_argument_value -filelist "$@"; then
        filelist="$argument_value"
    else
        missing_argument=1
    fi
    if find_argument_value -dependency_info "$@"; then
        dependency_info="$argument_value"
    else
        missing_argument=1
    fi
    if find_argument_value -o "$@"; then
        output="$argument_value"
    else
        missing_argument=1
    fi

    if [ -n "$missing_argument" ]; then
        echo "ld64.lld trampoline could not process arguments." >&2
        echo "Please file an issue at https://github.com/xtool-org/xtool/issues" >&2
        echo "  Arguments: $@" >&2
        exit 2
    fi

    exec "$bin_dir/llvm-lib" -static         -filelist "$filelist"         -dependency_info "$dependency_info"         -o "$output"
fi

exec "$bin_dir/orig/ld64.lld" "$@"