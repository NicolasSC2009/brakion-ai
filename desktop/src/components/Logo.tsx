// Símbolo do Spike.AI: uma "ponta" (spike) em índigo → ciano.
export function Logo({ tamanho = 28 }: { tamanho?: number }) {
  return (
    <svg width={tamanho} height={tamanho} viewBox="0 0 32 32" role="img" aria-label="Spike.AI">
      <defs>
        <linearGradient id="spike-grad" x1="4" y1="28" x2="28" y2="4" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#6366F1" />
          <stop offset="1" stopColor="#38BDF8" />
        </linearGradient>
      </defs>
      <path
        d="M17.6 2.5 6.4 18.2a1 1 0 0 0 .8 1.6h6.6l-2.3 9.2a.6.6 0 0 0 1.1.5l12.6-16.3a1 1 0 0 0-.8-1.6h-6.9l1.8-8.6a.6.6 0 0 0-1.1-.5Z"
        fill="url(#spike-grad)"
      />
    </svg>
  );
}
