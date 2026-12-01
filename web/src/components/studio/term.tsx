import { Tooltip } from "@/components/ui/tooltip";

/**
 * Un término del oficio con su explicación a mano (al pasar o enfocar). La palabra se ve subrayada con puntos y
 * es enfocable con el teclado; la explicación es breve y no guarda nada que no esté en la página.
 */
export function Term({ children, explain }: { children: React.ReactNode; explain: string }) {
  return (
    <Tooltip content={explain}>
      {/* La palabra es el nombre; la explicación la anuncia el tooltip como descripción (una sola vez) */}
      <button type="button" className="cursor-help underline decoration-text-muted decoration-dotted underline-offset-4">
        {children}
      </button>
    </Tooltip>
  );
}
