"use client";
import * as TabsPrimitive from "@radix-ui/react-tabs";
import * as React from "react";
import { cn } from "@/lib/utils";

/** Pestañas de una ficha (Resumen, Laboratorio…). El contenido de cada pestaña es una región con su título. */
export const Tabs = TabsPrimitive.Root;

export function TabsList({ className, ...p }: React.ComponentProps<typeof TabsPrimitive.List>) {
  return (
    <TabsPrimitive.List
      className={cn("flex flex-wrap gap-1 border-b border-border", className)}
      {...p}
    />
  );
}

export function TabsTrigger({ className, ...p }: React.ComponentProps<typeof TabsPrimitive.Trigger>) {
  return (
    <TabsPrimitive.Trigger
      className={cn(
        "-mb-px inline-flex h-9 cursor-pointer items-center gap-2 border-b-2 border-transparent px-3 text-body font-medium text-text-muted hover:text-text data-[state=active]:border-primary data-[state=active]:text-text",
        className,
      )}
      {...p}
    />
  );
}

export function TabsContent({ className, ...p }: React.ComponentProps<typeof TabsPrimitive.Content>) {
  return <TabsPrimitive.Content className={cn("flex flex-col gap-6 pt-6", className)} {...p} />;
}
