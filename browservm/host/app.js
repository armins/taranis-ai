const config = window.TARANIS_BROWSER_VM_CONFIG;

if (!config) {
  throw new Error("Missing TARANIS_BROWSER_VM_CONFIG. Copy config.example.js to config.js and update it.");
}

const consoleElement = document.getElementById("console");
const startButton = document.getElementById("start-button");
const toggleTerminalButton = document.getElementById("toggle-terminal");
const terminalSurface = document.getElementById("terminal-surface");
const statusText = document.getElementById("status-text");
const statusHint = document.getElementById("status-hint");
const appState = document.getElementById("app-state");
const appFrame = document.getElementById("app-frame");
const placeholder = document.getElementById("placeholder");
const bootSteps = document.getElementById("boot-steps");

let vmStarted = false;

function markStep(step, state) {
  const element = bootSteps.querySelector(`[data-step="${step}"]`);
  if (!element) {
    return;
  }
  element.dataset.state = state;
}

function setStatus(title, hint) {
  statusText.textContent = title;
  statusHint.textContent = hint;
}

function appendConsole(text) {
  consoleElement.textContent += text;
  consoleElement.scrollTop = consoleElement.scrollHeight;
}

function bindConsoleRuntime(cx) {
  cx.setCustomConsole({
    write: (data) => appendConsole(data),
  });
}

async function waitForBridge() {
  if (!config.appUrl) {
    appState.textContent = "Bridge unavailable";
    markStep("bridge", "blocked");
    setStatus("VM booted", "Waiting for a host-side app bridge URL.");
    return;
  }

  const readyUrl = config.appReadyUrl || config.appUrl;
  appState.textContent = "Waiting for bridge";
  setStatus("Services running", "Polling the configured bridge URL.");

  while (true) {
    try {
      const response = await fetch(readyUrl, { method: "GET", cache: "no-store", credentials: "include" });
      if (response.ok) {
        placeholder.hidden = true;
        appFrame.src = config.appUrl;
        appFrame.style.display = "block";
        appState.textContent = "Live";
        markStep("bridge", "done");
        setStatus("Application ready", "Switched to the bridged Taranis UI.");
        return;
      }
    } catch {
      // Keep polling; the host-side bridge might still be coming up.
    }

    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
}

async function startVm() {
  if (vmStarted) {
    return;
  }
  vmStarted = true;
  startButton.disabled = true;

  markStep("image", "active");
  setStatus("Loading image", "Downloading the CheerpX base image.");

  const CheerpX = await import(config.cheerpXPath);
  const blockDevice = await CheerpX.HttpBytesDevice.create(config.diskImageUrl);
  markStep("image", "done");
  markStep("overlay", "active");

  setStatus("Attaching overlay", "Mounting IndexedDB-backed writable storage.");
  const overlay = await CheerpX.IDBDevice.create(config.overlayName);
  const rootFs = await CheerpX.OverlayDevice.create(blockDevice, overlay);
  markStep("overlay", "done");
  markStep("vm", "active");

  setStatus("Starting VM", "Booting Linux userspace.");
  const cx = await CheerpX.Linux.create({
    mounts: [{ type: "ext2", path: "/", dev: rootFs }],
  });
  bindConsoleRuntime(cx);
  markStep("vm", "done");
  markStep("services", "active");

  setStatus("Launching services", "Starting Redis, core, and frontend inside the VM.");
  await cx.run("/bin/sh", ["-lc", config.bootCommand]);
  markStep("services", "done");
  appendConsole("\n[host] VM command exited.\n");
  await waitForBridge();
}

toggleTerminalButton.addEventListener("click", () => {
  const hidden = terminalSurface.dataset.hidden === "true";
  terminalSurface.dataset.hidden = hidden ? "false" : "true";
  toggleTerminalButton.textContent = hidden ? "Hide terminal" : "Show terminal";
});

startButton.addEventListener("click", () => {
  startVm().catch((error) => {
    appendConsole(`\n[host] ${String(error)}\n`);
    setStatus("Boot failed", "See the console output for the failure.");
    startButton.disabled = false;
    vmStarted = false;
  });
});
