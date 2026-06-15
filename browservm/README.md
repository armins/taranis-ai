# Taranis Browser VM

This directory contains the browser-VM demo scaffold for running a trimmed Taranis stack inside a CheerpX/WebVM-style Linux image.

The target scope is intentionally smaller than local development:

- `core` + `frontend` + `Redis`
- SQLite persistence
- no Docker at runtime
- no tmux
- no live Tailwind or Deno asset rebuild inside the VM
- a collectors-only worker for queue-backed source actions
- no full worker surface beyond that minimal path

## What is here

- `Dockerfile.cheerpx`: image build input for a 32-bit CheerpX-compatible root filesystem
- `build-image.sh`: helper around the CheerpX custom-image workflow
- `prepare-runtime.sh`: prebuilds frontend assets before baking the image
- `run-demo.sh`: launches the browser-VM supervisor
- `supervisor.py`: starts Redis, core, frontend, and a collectors-only worker with readiness checks
- `env/`: browser-demo environment profiles for core and frontend
- `host/`: Taranis-first static host shell that boots CheerpX and swaps to the bridged app URL when available

## Current model

The browser image runs Taranis services entirely inside the VM. The host shell is responsible for the end-user experience:

1. mount the ext2 image with a persistent IndexedDB overlay
2. boot the VM and run `run-demo.sh`
3. show progress and terminal logs
4. switch to the app URL once a host-side bridge exposes the frontend

## Important limitation

This scaffold does **not** assume stock WebVM already forwards VM localhost ports to the outer page. The `host/` app expects an externally reachable `appUrl` that your custom WebVM/CheerpX fork or static host integration exposes.

Until that bridge exists, the shell still boots the VM and shows logs, but the app panel will remain in the "waiting for bridge" state.

## Demo credentials

The browser-demo env uses database auth with preseeded users:

- admin: `admin`
- user: `demo-user`

## Build flow

1. Prebuild frontend assets on the host:

```bash
./browservm/prepare-runtime.sh
```

2. Build the browser image:

```bash
./browservm/build-image.sh
```

3. Serve `browservm/host/` behind a cross-origin-isolated web server and point `host/config.js` at the generated image.

## Local smoke test

You can run the supervisor outside WebVM to validate the trimmed stack:

```bash
./browservm/run-demo.sh
```

This still expects:

- `uv` to be installed
- frontend assets already built
- `redis-server` and `redis-cli` to be available on the host
- the worker environment to be resolvable by `uv` on first launch
