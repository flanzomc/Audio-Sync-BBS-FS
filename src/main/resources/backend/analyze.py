"""Audio Sync voice engine (local, CPU). Writes a proposed result and never touches your audio.

Pipeline: Silero speech detection -> TitaNet voice fingerprints on short overlapping windows
-> Ward clustering -> time smoothing. Needs: numpy, scipy, soundfile, sherpa-onnx.
"""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import traceback

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"
VAD_MODEL = MODELS / "silero_vad.onnx"
VOICE_MODEL = MODELS / "titanet_small.onnx"
SAMPLE_RATE = 16000
MAX_MINUTES = 90


def load_audio(path):
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly
    info = sf.info(path)
    if info.duration <= 0:
        raise ValueError("The audio file is empty.")
    if info.duration > MAX_MINUTES * 60:
        raise ValueError(f"Analyze audio in sections of {MAX_MINUTES} minutes or less.")
    parts = []
    for block in sf.blocks(path, blocksize=int(info.samplerate * 30), dtype="float32", always_2d=True):
        parts.append(block.mean(axis=1))
    audio = np.concatenate(parts) if parts else np.zeros(0, dtype="float32")
    if not np.isfinite(audio).all():
        raise ValueError("Audio contains invalid sample values.")
    duration = len(audio) / info.samplerate
    if info.samplerate != SAMPLE_RATE:
        factor = math.gcd(int(info.samplerate), SAMPLE_RATE)
        audio = resample_poly(audio, SAMPLE_RATE // factor, int(info.samplerate) // factor).astype("float32")
    return audio, duration


def find_speech(audio):
    import sherpa_onnx
    cfg = sherpa_onnx.VadModelConfig()
    cfg.silero_vad.model = str(VAD_MODEL)
    cfg.silero_vad.threshold = 0.5
    cfg.silero_vad.min_silence_duration = 0.15
    cfg.silero_vad.min_speech_duration = 0.2
    cfg.silero_vad.window_size = 512
    cfg.sample_rate = SAMPLE_RATE
    vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=60)
    regions = []

    def drain():
        while not vad.empty():
            seg = vad.front
            regions.append((seg.start / SAMPLE_RATE, (seg.start + len(seg.samples)) / SAMPLE_RATE))
            vad.pop()

    for i in range(0, len(audio) - 511, 512):
        vad.accept_waveform(audio[i:i + 512])
        drain()
    vad.flush()
    drain()
    return regions


def embed_windows(audio, wins, threads):
    import numpy as np
    import sherpa_onnx
    cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(VOICE_MODEL), num_threads=threads)
    extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
    minimum = int(0.5 * SAMPLE_RATE)
    out = []
    for i, (a, b) in enumerate(wins):
        sample = audio[int(a * SAMPLE_RATE):int(b * SAMPLE_RATE)]
        if len(sample) < minimum:           # very short reply: pad so the model has enough to listen to
            pad = minimum - len(sample)
            sample = np.pad(sample, (pad // 2, pad - pad // 2))
        stream = extractor.create_stream()
        stream.accept_waveform(SAMPLE_RATE, sample)
        stream.input_finished()
        out.append(np.asarray(extractor.compute(stream), dtype=np.float32))
        if i % 200 == 0:
            print(f"Voice windows: {i + 1}/{len(wins)}", flush=True)
    return out


def analyze(args):
    import numpy as np
    from diarization import (speech_windows, estimate_speaker_count, assign_speakers, normalize,
                             build_segments, order_by_speaking_time, palette)
    for model in (VAD_MODEL, VOICE_MODEL):
        if not model.is_file():
            raise FileNotFoundError(f"Missing {model.name}. Run the Audio Sync setup again (Setup-Windows.cmd).")
    print("Reading audio...", flush=True)
    audio, duration = load_audio(args.audio)
    print("Finding speech while keeping source timestamps...", flush=True)
    regions = [(s, min(e, duration)) for s, e in find_speech(audio) if s < duration]
    result = {"schema": 2, "duration": duration, "segments": [], "speakers": [], "warnings": [],
              "requested": args.speakers, "estimated": args.speakers == 0}
    if not regions:
        return result
    wins, sizes = speech_windows(regions)
    threads = args.threads or max(1, min(4, os.cpu_count() or 1))
    embeddings = embed_windows(audio, wins, threads)
    data = np.stack([normalize(e) for e in embeddings])
    if args.speakers:
        count = min(args.speakers, len(data))
        if count < args.speakers:
            result["warnings"].append("There is less speech than the requested number of characters.")
    else:
        print("Estimating how many voices there are...", flush=True)
        count = estimate_speaker_count(data, args.max_speakers)
    print(f"Assigning {count} voice(s)...", flush=True)
    labels, scores = assign_speakers(data, count, sizes)
    segments = build_segments(regions, wins, sizes, labels, scores)
    segments, seconds = order_by_speaking_time(segments)
    colors = palette(len(seconds))
    for s in segments:
        s["color"] = colors[s["speaker"]]
    result["segments"] = segments
    result["speakers"] = [{"id": i, "name": f"Character {i + 1}", "color": colors[i], "seconds": round(sec, 1)}
                          for i, sec in enumerate(seconds)]
    result["found"] = len(seconds)
    flagged = sum(1 for s in segments if s["uncertain"])
    print(f"Done: {len(seconds)} characters, {len(segments)} sections, {flagged} to double-check", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--speakers", type=int, default=0, help="0 = estimate the number of characters")
    parser.add_argument("--max-speakers", type=int, default=10)
    parser.add_argument("--threads", type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.speakers <= 32 or not 2 <= args.max_speakers <= 32:
        parser.error("Invalid speaker settings")
    result = analyze(args)
    Path(args.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
