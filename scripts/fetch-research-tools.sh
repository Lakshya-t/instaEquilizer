#!/bin/sh
# Fetch pinned Debian amd64 Ngspice and optionally the Ciel SKY130A archives.
set -eu

die() { printf '%s\n' "$*" >&2; exit 1; }
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || die "Usage: $0 NEW_DIRECTORY [--with-pdk]"
mode=${2:-}
[ -z "$mode" ] || [ "$mode" = "--with-pdk" ] || die "Unknown option: $mode"
[ "$(uname -m)" = x86_64 ] && [ "$(uname -s)" = Linux ] ||
    die "This binary distribution requires x86-64 Linux"
[ ! -e "$1" ] && [ ! -L "$1" ] || die "Destination already exists: $1"
mkdir -p -- "$(dirname -- "$1")"
parent=$(cd -- "$(dirname -- "$1")" && pwd)
destination="$parent/$(basename -- "$1")"
staging=$(mktemp -d "$parent/.research-tools.XXXXXXXX")
trap 'rm -rf -- "$staging"' EXIT
trap 'exit 1' HUP INT TERM

download() {
    curl --proto '=https' --proto-redir '=https' --fail --silent --show-error --location \
        --retry 2 --max-time 180 --output "$staging/$2" "$1"
    printf '%s  %s\n' "$3" "$2" | (cd "$staging" && sha256sum --check --strict)
}

ngspice=ngspice_44.2+ds-1_amd64.deb
download "https://deb.debian.org/debian/pool/main/n/ngspice/$ngspice" "$ngspice" \
    4d76721dd91416055b1088cfc58626d4db47b91afda7c73258c0968ba6e4d24e
dpkg-deb -x "$staging/$ngspice" "$staging/ngspice"
printf '%s  %s\n' \
    5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84 ngspice/usr/bin/ngspice |
    (cd "$staging" && sha256sum --check --strict)
"$staging/ngspice/usr/bin/ngspice" -n -v

if [ "$mode" = "--with-pdk" ]; then
    release=https://github.com/fossi-foundation/ciel-releases/releases/download/sky130-ff08c23db8359afce3f134c454e7930586d0641c
    download "$release/common.tar.zst" common.tar.zst \
        7f7e8dcbb7b98ab15a5f9ed0acd3bd3f933f1925171724a9af25b18a1cd6f457
    download "$release/sky130_fd_pr.tar.zst" sky130_fd_pr.tar.zst \
        a6bdab2e6ff8f8eeb818898b2b4841d9d53fa3dfef6dd2548380ae32f344eb4f
    for archive in common.tar.zst sky130_fd_pr.tar.zst; do
        tar --zstd -xf "$staging/$archive" -C "$staging" --wildcards 'sky130A/*'
    done
fi
mv -T -- "$staging" "$destination"
printf 'Installed pinned files under %s\n' "$destination"
