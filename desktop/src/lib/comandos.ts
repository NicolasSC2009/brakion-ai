const normalizar = (t: string) =>
  t
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();

/** Todas as palavras digitadas precisam aparecer no nome (sem ligar para acentos). */
export function filtrarComandos<T extends { nome: string }>(comandos: T[], termo: string): T[] {
  const palavras = normalizar(termo).split(/\s+/).filter(Boolean);
  return comandos.filter((c) => palavras.every((p) => normalizar(c.nome).includes(p)));
}
