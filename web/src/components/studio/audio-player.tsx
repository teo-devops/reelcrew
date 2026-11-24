"use client";
import { Pause, Play } from "lucide-react";
import { memo, useEffect, useRef, useState } from "react";
import { formatClock } from "@/components/ui/file-drop";
import { cn } from "@/lib/utils";
import { computeSpectrogram, type Spectrogram } from "@/vendor/openreel/audio/spectrogram";
import { measureLoudness } from "@/vendor/openreel/audio/loudness-meter";
import { THEME_EVENT } from "@/lib/theme";

/** Solo suena un reproductor a la vez en toda la web (A/B de takes sin solaparse). */
let playing: HTMLAudioElement | null = null;

export interface AudioAnalysis {
  duration: number;
  sampleRate: number;
  channels: number;
  peaks: Float32Array; // 0..1 por columna
  lufs: number;
  truePeak: number;
  spectrogram: Spectrogram;
}

const PEAK_COLUMNS = 480;

/** Pico absoluto por columna (forma de onda) de la mezcla mono. */
function peaksOf(mono: Float32Array, columns = PEAK_COLUMNS): Float32Array {
  const out = new Float32Array(columns);
  const step = Math.max(1, Math.floor(mono.length / columns));
  let max = 0;
  for (let c = 0; c < columns; c++) {
    let p = 0;
    const end = Math.min(mono.length, (c + 1) * step);
    for (let i = c * step; i < end; i++) {
      const a = Math.abs(mono[i]);
      if (a > p) p = a;
    }
    out[c] = p;
    if (p > max) max = p;
  }
  if (max > 0) for (let c = 0; c < columns; c++) out[c] /= max;
  return out;
}

const analysisCache = new Map<string, Promise<AudioAnalysis>>();

/**
 * Decodifica el audio en el navegador y mide forma de onda, loudness (BS.1770, medidor de openreel) y espectro.
 * Es una ayuda visual: el QA que cuenta es el job qa.voice (medido con ffmpeg/whisper en el servidor).
 */
export function analyzeAudio(src: string | Blob, key?: string): Promise<AudioAnalysis> {
  const k = key ?? (typeof src === "string" ? src.split("?")[0] : "");
  const cached = k ? analysisCache.get(k) : undefined;
  if (cached) return cached;
  const p = (async () => {
    const buf = typeof src === "string" ? await (await fetch(src)).arrayBuffer() : await src.arrayBuffer();
    const ctx = new AudioContext();
    try {
      const audio = await ctx.decodeAudioData(buf);
      const channels = Array.from({ length: audio.numberOfChannels }, (_, i) => audio.getChannelData(i));
      const mono = new Float32Array(audio.length);
      for (const ch of channels) for (let i = 0; i < mono.length; i++) mono[i] += ch[i] / channels.length;
      const loud = measureLoudness(channels, audio.sampleRate);
      return {
        duration: audio.duration,
        sampleRate: audio.sampleRate,
        channels: audio.numberOfChannels,
        peaks: peaksOf(mono),
        lufs: loud.integrated,
        truePeak: loud.truePeak,
        spectrogram: computeSpectrogram(mono, audio.sampleRate, { maxFrames: 480 }),
      };
    } finally {
      void ctx.close();
    }
  })();
  if (k) {
    analysisCache.set(k, p);
    p.catch(() => analysisCache.delete(k));
  }
  return p;
}

const token = (el: Element, name: string) => getComputedStyle(el).getPropertyValue(name).trim();

/** Forma de onda en canvas; la parte reproducida con el color de "reproducido". Clic = saltar ahí. */
const Waveform = memo(function Waveform({
  peaks,
  progress,
  onSeek,
  label,
}: {
  peaks: Float32Array | null;
  progress: number;
  onSeek: (fraction: number) => void;
  label: string;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const draw = () => {
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const w = Math.max(40, Math.floor(canvas.clientWidth));
      const h = Math.max(16, Math.floor(canvas.clientHeight));
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const base = token(canvas, "--color-waveform");
      const played = token(canvas, "--color-waveform-played");
      const bars = Math.floor(w / 3);
      for (let b = 0; b < bars; b++) {
        const v = peaks ? peaks[Math.floor((b / bars) * peaks.length)] : 0.08;
        const bh = Math.max(dpr, v * canvas.height * 0.9);
        ctx.fillStyle = b / bars <= progress ? played : base;
        ctx.fillRect(b * 3 * dpr, (canvas.height - bh) / 2, 2 * dpr, bh);
      }
    };
    draw();
    const ro = new ResizeObserver(draw);
    ro.observe(canvas);
    window.addEventListener(THEME_EVENT, draw); // los colores salen de los tokens: repintar al cambiar de tema
    return () => {
      ro.disconnect();
      window.removeEventListener(THEME_EVENT, draw);
    };
  }, [peaks, progress]);
  return (
    <canvas
      ref={ref}
      role="img"
      aria-label={label}
      className="h-12 w-full cursor-pointer"
      onClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        onSeek(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)));
      }}
    />
  );
});

/**
 * Reproductor de audio de la web: botón, forma de onda clicable y tiempo. `onAnalysis` recibe las medidas
 * del navegador (LUFS, pico, espectro) cuando el audio se puede decodificar (CORS del lago permitiendo).
 */
export function AudioPlayer({
  src,
  label,
  compact = false,
  onAnalysis,
  className,
}: {
  src: string;
  label: string;
  compact?: boolean;
  onAnalysis?: (a: AudioAnalysis) => void;
  className?: string;
}) {
  const audio = useRef<HTMLAudioElement>(null);
  const [isPlaying, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [peaks, setPeaks] = useState<Float32Array | null>(null);

  useEffect(() => {
    let alive = true;
    analyzeAudio(src)
      .then((a) => {
        if (!alive) return;
        setPeaks(a.peaks);
        onAnalysis?.(a);
      })
      .catch(() => {
        /* sin CORS o formato no decodificable: se reproduce igual, sin forma de onda */
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src]);

  const toggle = () => {
    const el = audio.current;
    if (!el) return;
    if (el.paused) {
      if (playing && playing !== el) playing.pause();
      playing = el;
      void el.play();
    } else el.pause();
  };

  return (
    <div className={cn("flex items-center gap-3", className)}>
      <button
        type="button"
        onClick={toggle}
        className="grid size-9 shrink-0 cursor-pointer place-items-center rounded-md bg-primary text-on-primary hover:bg-primary-hover"
      >
        {isPlaying ? <Pause className="size-4" aria-hidden /> : <Play className="size-4" aria-hidden />}
        <span className="sr-only">
          {isPlaying ? "Pausar" : "Reproducir"} {label}
        </span>
      </button>
      <div className="min-w-0 flex-1">
        <Waveform
          peaks={peaks}
          progress={duration ? time / duration : 0}
          label={`Forma de onda de ${label}`}
          onSeek={(f) => {
            if (audio.current && duration) audio.current.currentTime = f * duration;
          }}
        />
      </div>
      {!compact && (
        <span className="shrink-0 font-mono text-caption text-text-muted tabular-nums">
          {formatClock(time)} / {formatClock(duration)}
        </span>
      )}
      <audio
        ref={audio}
        src={src}
        preload="metadata"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration)}
      />
    </div>
  );
}
