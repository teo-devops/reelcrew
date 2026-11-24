"use client";
import * as SliderPrimitive from "@radix-ui/react-slider";
import * as React from "react";
import { cn } from "@/lib/utils";

/** Deslizador de un valor (o de un rango con dos valores). Cada pulgar lleva su nombre accesible. */
export function Slider({
  className,
  thumbLabels,
  ...p
}: React.ComponentProps<typeof SliderPrimitive.Root> & { thumbLabels: string[] }) {
  const count = (p.value ?? p.defaultValue ?? [0]).length;
  return (
    <SliderPrimitive.Root
      className={cn("relative flex h-5 w-full touch-none items-center select-none data-[disabled]:opacity-50", className)}
      {...p}
    >
      <SliderPrimitive.Track className="relative h-1 grow rounded-sm bg-border">
        <SliderPrimitive.Range className="absolute h-full rounded-sm bg-primary" />
      </SliderPrimitive.Track>
      {Array.from({ length: count }, (_, i) => (
        <SliderPrimitive.Thumb
          key={i}
          aria-label={thumbLabels[i] ?? thumbLabels[0]}
          className="block size-4 cursor-grab rounded-lg border-2 border-primary bg-surface active:cursor-grabbing"
        />
      ))}
    </SliderPrimitive.Root>
  );
}
