/** Quantas linhas a proposta acrescenta e remove (o "+N −N" da revisão). */
export function contarLinhas(original: string, novo: string) {
  const a = original.split("\n");
  const b = novo.split("\n");
  const antes = new Set(a);
  const depois = new Set(b);
  return {
    adicionadas: b.filter((l) => !antes.has(l)).length,
    removidas: a.filter((l) => !depois.has(l)).length,
  };
}
