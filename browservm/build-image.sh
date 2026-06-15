#!/bin/sh

set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
IMAGE_NAME="${IMAGE_NAME:-taranis-browservm}"
CONTAINER_NAME="${CONTAINER_NAME:-taranis-browservm-container}"
OUTPUT_DIR="${OUTPUT_DIR:-$ROOT_DIR/browservm/custom-disk-images}"
OUTPUT_IMAGE="${OUTPUT_IMAGE:-$OUTPUT_DIR/taranis-browservm.ext2}"
TMP_EXT2="${TMP_EXT2:-/tmp/taranis-browservm.ext2}"

mkdir -p "$OUTPUT_DIR"

if ! command -v buildah >/dev/null 2>&1; then
  echo "buildah is required to build the CheerpX image" >&2
  exit 1
fi

if ! command -v mkfs.ext2 >/dev/null 2>&1; then
  echo "mkfs.ext2 is required to build the CheerpX image" >&2
  exit 1
fi

"$ROOT_DIR/browservm/prepare-runtime.sh"

buildah build \
  --dns=none \
  --platform linux/386 \
  -t "$IMAGE_NAME" \
  -f "$ROOT_DIR/browservm/Dockerfile.cheerpx" \
  "$ROOT_DIR"

buildah rm "$CONTAINER_NAME" >/dev/null 2>&1 || true
buildah from --name "$CONTAINER_NAME" "$IMAGE_NAME" >/dev/null

buildah unshare sh -eu <<EOF
container="$CONTAINER_NAME"
mnt=\$(buildah mount "\$container")
du -sm "\$mnt" | awk '{print \$1}' > /tmp/taranis-browservm-size.txt
size_mb=\$(cat /tmp/taranis-browservm-size.txt)
padding_mb=256
total_mb=\$((size_mb + padding_mb))
rm -f "$TMP_EXT2"
dd if=/dev/zero of="$TMP_EXT2" bs=1M count="\$total_mb" status=none
mkfs.ext2 -d "\$mnt" "$TMP_EXT2" >/dev/null
buildah unmount "\$container"
EOF

mv "$TMP_EXT2" "$OUTPUT_IMAGE"
buildah rm "$CONTAINER_NAME" >/dev/null

echo "Created $OUTPUT_IMAGE"
