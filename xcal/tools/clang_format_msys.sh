#!/usr/bin/env bash
# MSYS does not translate the path embedded in --style=file:/c/... for
# native Windows clang-format. Preserve the pinned formatter and its options.
set -eu
args=()
for argument in "$@"; do
    case "$argument" in
        --style=file:/*) argument="--style=file:$(cygpath -m "${argument#--style=file:}")" ;;
    esac
    args+=("$argument")
done
exec "${XCAL_CLANG_FORMAT_NATIVE:-clang-format-20}" "${args[@]}"
