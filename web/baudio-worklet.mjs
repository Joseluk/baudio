// Supply a compiled baudio.bridge WebAssembly.Module and interleaved Float32Array clips at setup.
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
        for (const { samples, channels, rate } of clips) {
            if (!(samples instanceof Float32Array) || samples.length === 0 ||
                !Number.isInteger(channels) || channels < 1 || channels > 2 ||
                !Number.isInteger(rate) || rate < 1 || rate > 0xffffffff) {
                throw new TypeError("Expected interleaved mono or stereo Float32Array samples and a positive rate");
            }
            const input = api.blood_alloc(samples.byteLength, 16) >>> 0;
            if (!input) throw new Error("Cannot reserve clip memory");
            new Float32Array(api.memory.buffer, input, samples.length).set(samples);
            const id = api.baudio_add_f32(this.handle, channels, rate, input, samples.length);
            api.blood_free(input, samples.byteLength);
            if (!id) throw new Error("Invalid clip format or samples");
        }
        this.output = api.blood_alloc(maxFrames * 8, 16) >>> 0;
        if (!this.output) throw new Error("Cannot reserve output memory");
        this.samples = new Float32Array(api.memory.buffer, this.output, maxFrames * 2);
        this.port.onmessage = event => this.command(event.data);
        for (const command of initial) this.command(command);
    }

    command(message) {
        const { api, handle } = this;
        if (!handle || !message) return;
        const { op, slot = 0, frames = 0, x = 0, y = 0, z = 0 } = message;
        let ok = 0;
        switch (op) {
            case "play":
                ok = api.baudio_play(handle, slot, message.clip, message.volume ?? 1,
                    message.pan ?? 0, message.pitch ?? 1, message.looping ? 1 : 0, message.delay ?? 0);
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
