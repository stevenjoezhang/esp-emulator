#!/bin/zsh
set -eu
umask 077
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
cd "${0:A:h}"
if [[ "${1:-}" != --smoke ]] && pgrep -x NeoBridge >/dev/null; then
    echo 'Close the running NeoBridge window first.'
    exit 1
fi
dir="${TMPDIR:?}/esp-emu-neo-bridge-$UID-1.6.0"
mkdir -p "$dir"
fetch() {
    local file="$dir/$1"
    if [[ ! -f "$file" ]]; then
        curl --fail --location --retry 2 --max-time 180 --output "$file.part" "$2"
        mv "$file.part" "$file"
    fi
    if [[ "$(shasum -a 256 "$file"|cut -d' ' -f1)" != "$3" ]]; then
        echo "Checksum mismatch. Verify the upstream version of $1"
        exit 1
    fi
}
base=https://espressif.github.io/esp-rainmaker-neo-firmware/switch/esp32
fetch emu.tgz https://github.com/espressif/esp-emulator/releases/download/v1.6.0/esp-emu-1.6.0-aarch64-apple-darwin.tar.gz 9d5e3af3ce4b54642f6a4a45957fcae6d0e5628513eaeb01bb72ffd9062169dc
fetch switch-merged.bin "$base/switch-merged.bin" 1ff1d57bfa1e8973e68c05cd9b695d0c531c7a96267410961f8b927ffcf2cc15
fetch switch.elf.gz "$base/switch.elf.gz" 0e3feb1a0432ba81064785ed4b173bb0c30f01a28aef54b0613c499f125eb0b1
tar -xzf "$dir/emu.tgz" -C "$dir" --strip-components 1
gzip -dc "$dir/switch.elf.gz" > "$dir/switch.elf"
[[ -x "$dir/.venv/bin/python" ]] || uv venv --python 3.13 "$dir/.venv"
uv pip install --python "$dir/.venv/bin/python" bumble==0.0.236
sh build.sh "$dir"
if [[ "${1:-}" == --smoke || "${1:-}" == --diagnose ]]; then
    cd "$dir"
    exec .venv/bin/python bridge.py "$1"
fi
: > "$dir/app.log"
open -n --stderr "$dir/app.log" "$dir/NeoBridge.app"
echo "Bluetooth status log $dir/app.log"
