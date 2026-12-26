// Supply a compiled baudio.bridge WebAssembly.Module and clips at setup, before starting audio.
const uint32 = value => Number.isInteger(value) && value >= 0 && value <= 0xffffffff;

class BaudioProcessor extends AudioWorkletProcessor {
    constructor({ processorOptions: { module, clips = [], initial = [], voices = 32, maxFrames = 2048 } }) {
        super();
        if (!Number.isInteger(voices) || voices < 1 || voices > 65536) {
            throw new RangeError("Invalid voice capacity");
        }
        if (!Number.isInteger(maxFrames) || maxFrames < 1 || maxFrames > 65536) {
            throw new RangeError("Invalid maximum render quantum");
        }
        const api = new WebAssembly.Instance(module, {}).exports;
        api.__wasm_call_ctors?.();
        this.api = api;
        this.handle = api.baudio_open(2, sampleRate, voices);
        if (!this.handle) throw new Error("Cannot create the stereo mixer");
        this.maxFrames = maxFrames;
        for (const clip of clips) this.load(clip);
        this.output = api.blood_alloc(maxFrames * 8, 16) >>> 0;
        if (!this.output) throw new Error("Cannot reserve output memory");
        this.samples = new Float32Array(api.memory.buffer, this.output, maxFrames * 2);
        this.port.onmessage = event => this.command(event.data);
        for (const command of initial) this.command(command);
    }

    load({ samples, channels, rate, bytes, maxBytes }) {
        const encoded = bytes instanceof Uint8Array;
        if (encoded) {
            if (!uint32(maxBytes) || maxBytes === 0) throw new RangeError("Set the decoded byte limit");
        } else if (!(samples instanceof Float32Array) || ![1, 2].includes(channels) ||
                   !uint32(rate) || rate === 0) {
            throw new TypeError("Expected interleaved mono or stereo floats and a positive rate");
        }
        const data = encoded ? bytes : samples;
        if (!data.byteLength || data.byteLength > 268435456) throw new RangeError("Invalid input length");
        const api = this.api;
        const input = api.blood_alloc(data.byteLength, 16) >>> 0;
        if (!input) throw new Error("Cannot reserve clip memory");
        try {
            const view = encoded ? Uint8Array : Float32Array;
            new view(api.memory.buffer, input, data.length).set(data);
            const id = encoded ? api.baudio_add_encoded(this.handle, input, data.length, maxBytes)
                : api.baudio_add_f32(this.handle, channels, rate, input, data.length);
            if (!id) throw new Error("Invalid or oversized clip");
        } finally {
            api.blood_free(input, data.byteLength);
        }
    }

    command(message) {
        const { api, handle } = this;
        if (!handle || !message) return;
        const { op, slot = 0, frames = 0, x = 0, y = 0, z = 0 } = message;
        if (!uint32(slot) || !uint32(frames)) {
            this.port.postMessage({ rejected: op, slot });
            return;
        }
        let ok = 0;
        switch (op) {
            case "sync":
                if (!uint32(message.id)) break;
                this.port.postMessage({ synced: message.id });
                return;
            case "play":
                if (!uint32(message.clip) || !uint32(message.delay ?? 0)) break;
                ok = api.baudio_play(handle, slot, message.clip, message.volume ?? 1,
                    message.pan ?? 0, message.pitch ?? 1, message.looping ? 1 : 0, message.delay ?? 0);
                break;
            case "volume":
                ok = api.baudio_set_volume(handle, slot, message.value);
                break;
            case "pan":
                ok = api.baudio_set_pan(handle, slot, message.value, message.transfer ? 1 : 0);
                break;
            case "pitch":
                ok = api.baudio_set_pitch(handle, slot, message.value);
                break;
            case "paused":
                if (typeof message.value === "boolean") ok = api.baudio_set_paused(handle, slot, Number(message.value));
                break;
            case "looping":
                if (typeof message.value === "boolean") ok = api.baudio_set_looping(handle, slot, Number(message.value));
                break;
            case "virtual":
                if (typeof message.value === "boolean") ok = api.baudio_set_virtual(handle, slot, Number(message.value));
                break;
            case "seek":
                if (Number.isSafeInteger(message.frame) && message.frame >= 0) {
                    ok = api.baudio_seek(handle, slot, BigInt(message.frame));
                }
                break;
            case "stop":
                ok = api.baudio_stop(handle, slot);
                break;
            case "fade":
                ok = api.baudio_fade(handle, slot, message.end, frames);
                break;
            case "fadeOut":
                ok = api.baudio_fade_out(handle, slot, frames);
                break;
            case "place":
                ok = api.baudio_place(handle, slot, x, y, z, frames);
                break;
            case "unplace":
                ok = api.baudio_unplace(handle, slot);
                break;
            case "listener":
                ok = api.baudio_listener(handle, x, y, z, message.dx ?? 0, message.dy ?? 0, message.dz ?? -1, frames);
                break;
            case "close":
                api.blood_free(this.output, this.maxFrames * 8);
                ok = api.baudio_close(handle);
                this.handle = 0n;
                break;
        }
        if (!ok) this.port.postMessage({ rejected: op, slot });
    }

    process(_inputs, outputs) {
        if (!this.handle) return false;
        const bus = outputs[0];
        if (!bus) return true;
        if (bus.length !== 2) {
            for (let i = 0; i < bus.length; ++i) bus[i].fill(0);
            return true;
        }
        const frames = bus[0].length;
        if (frames > this.maxFrames || bus[1].length !== frames ||
            !this.api.baudio_render(this.handle, this.output, frames * 2)) {
            bus[0].fill(0);
            bus[1].fill(0);
            return true;
        }
        for (let i = 0; i < frames; ++i) {
            bus[0][i] = this.samples[2 * i];
            bus[1][i] = this.samples[2 * i + 1];
        }
        return true;
    }
}

registerProcessor("baudio", BaudioProcessor);
