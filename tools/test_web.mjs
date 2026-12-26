// Instantiate the real freestanding module and drive its processor without an audio device.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { MessageChannel } from "node:worker_threads";
import { syncCommands } from "../web/commands.mjs";

const file = process.argv[2] ?? "target/baudio.wasm";
const module = await WebAssembly.compile(await readFile(file));
assert.deepEqual(WebAssembly.Module.imports(module), []);
const api = new WebAssembly.Instance(module, {}).exports;
api.__wasm_call_ctors?.();
const handle = api.baudio_open(2, 48000, 2);
assert.notEqual(handle, 0n);
assert.equal(api.baudio_open(0, 48000, 2), 0n);
assert.equal(api.baudio_play(handle, 0, 1, 1, 0, 1, 0, 0), 0);
const address = api.blood_alloc(32, 16) >>> 0;
assert.ok(address > 0);
const output = () => new Float32Array(api.memory.buffer, address, 8);
output().set([1, 0, -0.5]);
assert.equal(api.baudio_add_f32(handle, 1, 48000, address, 3), 1);
assert.equal(api.baudio_play(handle, 0, 1, 1, 0, 1, 0, 0), 1);
assert.equal(api.baudio_play(handle, 0, 1, 1, 0, 1, 0, 0), 0);
assert.equal(api.baudio_play(handle, 2, 1, 1, 0, 1, 0, 0), 0);
assert.equal(api.baudio_active(handle, 0), 1);
assert.equal(api.baudio_render(handle, address, 3), 0);
assert.deepEqual([...output().slice(0, 3)], [0, 0, 0]);
assert.equal(api.baudio_render(handle, address, 8), 1);
assert.deepEqual([...output()], [1, 1, 0, 0, -0.5, -0.5, 0, 0]);
assert.equal(api.baudio_active(handle, 0), 0);
assert.equal(api.baudio_close(handle), 1);
assert.equal(api.baudio_close(handle), 0);
assert.equal(api.baudio_render(handle, address, 8), 0);
assert.ok(output().every(x => x === 0));
api.blood_free(address, 32);

let Processor;
const rejected = [];
globalThis.sampleRate = 48000;
globalThis.AudioWorkletProcessor = class {
    port = { postMessage: message => rejected.push(message) };
};
globalThis.registerProcessor = (name, cls) => {
    assert.equal(name, "baudio");
    Processor = cls;
};
await import("../web/baudio-worklet.mjs");
const player = new Processor({ processorOptions: {
    module, voices: 2, maxFrames: 256,
    clips: [
        { samples: Float32Array.of(1, 0, -0.5), channels: 1, rate: 48000 },
        { bytes: Uint8Array.of(
            82, 73, 70, 70, 40, 0, 0, 0, 87, 65, 86, 69, 102, 109, 116, 32, 16, 0, 0, 0,
            1, 0, 1, 0, 128, 187, 0, 0, 0, 119, 1, 0, 2, 0, 16, 0, 100, 97, 116, 97,
            4, 0, 0, 0, 0, 128, 0, 64), maxBytes: 8 },
    ],
} });
const send = data => player.port.onmessage({ data });
const pull = frames => {
    const bus = [new Float32Array(frames), new Float32Array(frames)];
    assert.equal(player.process([], [bus]), true);
    return bus.map(plane => [...plane]);
};
assert.deepEqual(pull(1), [[0], [0]]);
send({ op: "play", slot: 0, clip: 1, pan: -1 });
send({ op: "play", slot: 1, clip: 1, pan: 1, delay: 2 });
assert.deepEqual(pull(1), [[1], [0]]);
assert.deepEqual(pull(5), [[0, -0.5, 0, 0, 0], [0, 1, 0, -0.5, 0]]);
send({ op: "play", slot: 0, clip: 1, looping: true });
send({ op: "place", slot: 0, x: 1 });
assert.deepEqual(pull(1), [[Math.fround(0.2)], [1]]);
send({ op: "listener", x: 2 });
send({ op: "fade", slot: 0, end: 0, frames: 2 });
assert.deepEqual(pull(3), [[0, -0.25, 0], [0, Math.fround(-0.05), 0]]);
send({ op: "stop", slot: 0 });
send({ op: "play", slot: 0, clip: 1, looping: true });
send({ op: "fadeOut", slot: 0, frames: 2 });
assert.deepEqual(pull(4), [[1, 0, 0, 0], [1, 0, 0, 0]]);
send({ op: "play", slot: 0, clip: 1 });
assert.deepEqual(pull(3), [[1, 0, -0.5], [1, 0, -0.5]]);
send({ op: "play", clip: 2 });
send({ op: "paused", value: true });
assert.deepEqual(pull(1), [[0], [0]]);
send({ op: "paused", value: false });
send({ op: "volume", value: 0.5 });
send({ op: "pan", value: -1 });
send({ op: "pitch", value: 0.5 });
send({ op: "looping", value: true });
send({ op: "seek", frame: 1 });
send({ op: "place", x: 2 });
send({ op: "unplace" });
assert.deepEqual(pull(2), [[0.25, -0.125], [0, 0]]);
send({ op: "virtual", value: true });
assert.deepEqual(pull(3), [[0, 0, 0], [0, 0, 0]]);
send({ op: "stop" });
const memory = player.api.memory.buffer;
for (let i = 0; i < 128; ++i) assert.ok(pull(128).every(plane => plane.every(x => x === 0)));
assert.equal(memory, player.api.memory.buffer);
assert.deepEqual(rejected, []);
send({ op: "play", slot: 99, clip: 1 });
send({ op: "play", slot: 2 ** 32, clip: 1 });
assert.deepEqual(rejected, [{ rejected: "play", slot: 99 }, { rejected: "play", slot: 2 ** 32 }]);
const { port1, port2 } = new MessageChannel();
port2.onmessage = event => player.command(event.data);
player.port.postMessage = data => port2.postMessage(data);
const failures = [];
port1.onmessage = event => {
    if (event.data.rejected) failures.push(event.data.rejected);
};
port1.postMessage({ op: "play", clip: 1 });
port1.postMessage({ op: "paused", value: true });
await syncCommands(port1);
assert.deepEqual(pull(1), [[0], [0]]);
port1.postMessage({ op: "seek", frame: 2 });
port1.postMessage({ op: "volume", value: 0.5 });
port1.postMessage({ op: "paused", value: false });
port1.postMessage({ op: "invalid" });
await Promise.all([syncCommands(port1), syncCommands(port1)]);
assert.deepEqual(failures, ["invalid"]);
assert.deepEqual(pull(1), [[-0.25], [-0.25]]);
await assert.rejects(syncCommands(port1, 0), RangeError);
port2.onmessage = () => {};
await assert.rejects(syncCommands(port1, 30), /Timed out/);
port1.close();
port2.close();
send({ op: "close" });
assert.equal(player.process([], []), false);
console.log("Freestanding WebAssembly and AudioWorklet callback checks passed.");
