#!/usr/bin/env bash
set -euo pipefail

project_dir=$(cd "$(dirname "$0")" && pwd)
build_dir="$project_dir/build"
compiler=${CXX:-g++}

if [[ $# -gt 1 || (${1:-} != "" && ${1:-} != "--test") ]]; then
    printf 'Usage: bash run.sh [--test]\n' >&2
    exit 2
fi

mkdir -p "$build_dir"
"$compiler" -std=c++17 -O2 -Wall -Wextra -Wpedantic \
    "$project_dir/main.cpp" "$project_dir/subvector.cpp" -o "$build_dir/bench"

if [[ ${1:-} == "--test" ]]; then
    "$build_dir/bench" --test
    exit
fi

results_dir="$build_dir/results"
mkdir -p "$results_dir/data" "$results_dir/plots"
cd "$results_dir"
"$build_dir/bench"
python3 "$project_dir/plot.py"
