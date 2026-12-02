import { useId } from "react";

// Símbolo do Zeus.AI: um raio que desenha a letra Z, índigo → ciano.
// O mesmo desenho está em electron/logo.svg (ícone) e na tela de abertura do main.cjs.
export const RAIO =
  "M6.5 4.5H26V8.2L19.4 13.9H24L12.9 23.4H25.8L23.6 27.7H6V24.1L12.6 18H8.2L19 8.8H6.5Z";

export function Logo({ tamanho = 28 }: { tamanho?: number }) {
  const id = useId();
  return (
    <svg width={tamanho} height={tamanho} viewBox="0 0 32 32" role="img" aria-label="Zeus.AI">
      <defs>
        <linearGradient id={id} x1="6" y1="29" x2="27" y2="4" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#6366F1" />
          <stop offset="1" stopColor="#38BDF8" />
        </linearGradient>
      </defs>
      <path d={RAIO} fill={`url(#${id})`} stroke={`url(#${id})`} strokeWidth="1.4" strokeLinejoin="round" />
    </svg>
  );
}
