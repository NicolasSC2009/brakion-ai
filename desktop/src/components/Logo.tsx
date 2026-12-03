import { useId } from "react";

// Símbolo do Brakion.AI: um "B" geométrico com um corte diagonal na haste, índigo → ciano.
// O mesmo desenho está em electron/logo.svg (ícone) e na tela de abertura do main.cjs.
export const LETRA_B =
  "M7 4H18.2C22.4 4 25 6.4 25 9.9C25 12.3 23.8 14.1 21.8 15C24.6 15.8 26.2 18 26.2 21C26.2 25.2 23.2 28 18.6 28H7ZM12.2 8.4V13.6H17.6C19.2 13.6 20.1 12.6 20.1 11S19.2 8.4 17.6 8.4ZM12.2 17.8V23.6H18.2C20 23.6 21.1 22.5 21.1 20.7S20 17.8 18.2 17.8ZM6.9 20.6L13.2 14.6V16.6L6.9 22.6Z";

export function Logo({ tamanho = 28 }: { tamanho?: number }) {
  const id = useId();
  return (
    <svg width={tamanho} height={tamanho} viewBox="0 0 32 32" role="img" aria-label="Brakion.AI">
      <defs>
        <linearGradient id={id} x1="6" y1="29" x2="27" y2="4" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#6366F1" />
          <stop offset="1" stopColor="#38BDF8" />
        </linearGradient>
      </defs>
      <path d={LETRA_B} fill={`url(#${id})`} fillRule="evenodd" />
    </svg>
  );
}
