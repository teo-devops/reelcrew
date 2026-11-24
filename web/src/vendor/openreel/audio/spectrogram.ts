/*
 * Copiado de github.com/Augani/openreel-video@b358fabb45ed
 *   packages/core/src/audio/repair/repair-analysis.ts (solo Spectrogram y computeSpectrogram)
 * SPDX-License-Identifier: MIT · Copyright (c) 2024-2026 Augustus Otu and Contributors
 * Extraído: el resto del módulo (hum, clics, sibilancia) no se usa.
 */
import { FFT } from "./fft";

export interface Spectrogram {
  readonly frames: number;
  readonly bins: number;
  readonly sampleRate: number;
  readonly fftSize: number;
  /** frames x bins, row-major; 0 (floor) .. 255 (loudest) over a 90 dB range. */
  readonly data: Uint8Array;
  readonly maxDb: number;
}

export function computeSpectrogram(
  samples: Float32Array,
  sampleRate: number,
  options: { fftSize?: number; maxFrames?: number } = {},
): Spectrogram {
  const fftSize = options.fftSize ?? 2048;
  const maxFrames = options.maxFrames ?? 640;
  const fft = new FFT(fftSize);
  const bins = fftSize / 2;
  const hop = Math.max(fftSize / 4, Math.ceil((samples.length - fftSize) / Math.max(1, maxFrames - 1)));
  const frames = Math.max(1, Math.floor((samples.length - fftSize) / hop) + 1);
  const window = new Float32Array(fftSize);
  for (let i = 0; i < fftSize; i += 1) window[i] = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / fftSize);
  const frame = new Float32Array(fftSize);
  const dbs = new Float32Array(frames * bins);
  let maxDb = -200;
  for (let f = 0; f < frames; f += 1) {
    const at = f * hop;
    for (let i = 0; i < fftSize; i += 1) frame[i] = (samples[at + i] ?? 0) * window[i];
    const { real, imag } = fft.forward(frame);
    for (let k = 0; k < bins; k += 1) {
      const value = 10 * Math.log10((real[k] * real[k] + imag[k] * imag[k]) / (fftSize * fftSize * 0.375) + 1e-14);
      dbs[f * bins + k] = value;
      if (value > maxDb) maxDb = value;
    }
  }
  const data = new Uint8Array(frames * bins);
  for (let i = 0; i < data.length; i += 1) {
    data[i] = Math.max(0, Math.min(255, Math.round(((dbs[i] - (maxDb - 90)) / 90) * 255)));
  }
  return { frames, bins, sampleRate, fftSize, data, maxDb };
}
