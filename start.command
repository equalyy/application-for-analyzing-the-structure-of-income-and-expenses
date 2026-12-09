#!/bin/bash
set -euo pipefail

fail() {
    printf '\nОшибка запуска «Сальдо». %s\n' "$*" >&2
    exit 1
}

cd -- "$(dirname -- "$0")" || fail "Не удалось открыть папку проекта."
for file in requirements.txt run.py saldo/__init__.py saldo/schema.sql examples/demo.csv; do
    [[ -f "$file" ]] || fail "Отсутствует $file. Распакуйте ZIP целиком и запустите start.command из папки проекта."
done

python_ready() {
    [[ -x "$1" ]] && "$1" -I -c 'import ensurepip, sqlite3, ssl, sys, venv; sys.exit(sys.version_info < (3, 12))' >/dev/null 2>&1
}

find_python() {
    local path_python candidate
    path_python="$(type -P python3 || true)"
    # The macOS stub can open an Xcode installation dialog on a clean computer.
    if [[ "$path_python" == /usr/bin/python3 ]] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
        path_python=""
    fi
    for candidate in "$path_python" /opt/homebrew/bin/python3 /usr/local/bin/python3 \
        /Library/Frameworks/Python.framework/Versions/{Current,3.14,3.13,3.12}/bin/python3
    do
        if python_ready "$candidate"; then
            base_python="$candidate"
            return 0
        fi
    done
    return 1
}

install_python() {
    local architecture expected_sha version release archive runtime_root destination
    [[ "$(uname -s)" == Darwin ]] || fail "Установите Python 3.12 или новее."
    # SHA-256 values come from the release's SHA256SUMS file.
    case "$(uname -m)" in
        arm64)
            architecture=aarch64
            expected_sha=fedfd1f2c307105634469cb1985812d54a23341b9a12d363f8877174b0e8cd92
            ;;
        x86_64)
            architecture=x86_64
            expected_sha=d9d4fddea493d03df960400330dd1df8525b0e6c951ad2adf1b3e9dcaeb63bf7
            ;;
        *) fail "Для этой архитектуры не предусмотрена автоматическая установка Python." ;;
    esac
    version=3.13.18
    release=20261208
    archive="cpython-${version}+${release}-${architecture}-apple-darwin-install_only.tar.gz"
    runtime_root="$HOME/Library/Application Support/Saldo/Python"
    destination="$runtime_root/$version-$release-$architecture"
    base_python="$destination/bin/python3"
    python_ready "$base_python" && return 0

    mkdir -p "$runtime_root" || fail "Не удалось создать папку для Python."
    staging_dir="$(mktemp -d "$runtime_root/.download.XXXXXX")" || fail "Не удалось создать временную папку."
    trap 'rm -rf -- "$staging_dir"' EXIT
    printf 'Скачиваю Python %s для macOS…\n' "$version"
    curl --fail --show-error --location --proto '=https' --proto-redir '=https' \
        --retry 2 --connect-timeout 15 --max-time 180 --output "$staging_dir/python.tar.gz" \
        "https://github.com/astral-sh/python-build-standalone/releases/download/$release/$archive" \
        || fail "Не удалось скачать Python. Проверьте доступ к GitHub."
    (cd "$staging_dir" && printf '%s  python.tar.gz\n' "$expected_sha" | shasum -a 256 -c -) \
        || fail "Контрольная сумма архива Python не совпала."
    tar -xzf "$staging_dir/python.tar.gz" -C "$staging_dir" || fail "Не удалось распаковать Python."
    python_ready "$staging_dir/python/bin/python3" || fail "Скачанный Python не запускается на этом Mac."
    # Publish the directory atomically so concurrent starts cannot see a partial runtime.
    if ! "$staging_dir/python/bin/python3" -I -c 'import os, sys; os.rename(sys.argv[1], sys.argv[2])' \
        "$staging_dir/python" "$destination"
    then
        python_ready "$base_python" || fail "Не удалось установить Python в $destination."
    fi
    rm -rf -- "$staging_dir"
    trap - EXIT
}

venv_python=".venv/bin/python"
if ! python_ready "$venv_python"; then
    find_python || install_python
    "$base_python" -m venv .venv || fail "Не удалось создать виртуальное окружение."
fi

"$venv_python" -m pip --disable-pip-version-check install --requirement requirements.txt \
    || fail "Не удалось установить зависимости приложения."
"$venv_python" -m pip --disable-pip-version-check check || fail "Зависимости приложения несовместимы."
exec "$venv_python" run.py --open --port 0
