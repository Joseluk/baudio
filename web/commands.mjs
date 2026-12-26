// Runs in the host, never in the render callback. Use one sender for each worklet port.
let serial = 0;

/** Resolve when the processor has handled all earlier messages sent through this port. */
export function syncCommands(port, timeoutMs = 5000) {
    if (!Number.isFinite(timeoutMs) || timeoutMs <= 0 || timeoutMs > 0x7fffffff) {
        return Promise.reject(new RangeError("Invalid acknowledgement timeout"));
    }
    const id = serial = (serial + 1) >>> 0;
    return new Promise((resolve, reject) => {
        function cleanup() {
            clearTimeout(timer);
            port.removeEventListener("message", received);
        }
        function received(event) {
            if (event.data?.synced !== id) return;
            cleanup();
            resolve();
        }
        const timer = setTimeout(() => {
            cleanup();
            reject(new Error("Timed out waiting for the baudio processor"));
        }, timeoutMs);
        try {
            port.addEventListener("message", received);
            port.start();
            port.postMessage({ op: "sync", id });
        } catch (error) {
            cleanup();
            reject(error);
        }
    });
}
