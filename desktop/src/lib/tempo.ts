// Rótulos de tempo em pt-BR para a lista de conversas.

const DIA = 86_400_000;

function inicioDoDia(data: Date): number {
  return new Date(data.getFullYear(), data.getMonth(), data.getDate()).getTime();
}

/** "Hoje", "Ontem", "Últimos 7 dias", "Últimos 30 dias" ou "novembro de 2026". */
export function grupoDeTempo(segundos: number, agora = new Date()): string {
  const data = new Date(segundos * 1000);
  const dias = Math.round((inicioDoDia(agora) - inicioDoDia(data)) / DIA);
  if (dias <= 0) return "Hoje";
  if (dias === 1) return "Ontem";
  if (dias < 7) return "Últimos 7 dias";
  if (dias < 30) return "Últimos 30 dias";
  return data.toLocaleDateString("pt-BR", { month: "long", year: "numeric" });
}

/** "14:35" se for hoje; senão "12 de nov.". */
export function horaCurta(segundos: number, agora = new Date()): string {
  const data = new Date(segundos * 1000);
  if (inicioDoDia(data) === inicioDoDia(agora)) {
    return data.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  }
  return data.toLocaleDateString("pt-BR", { day: "numeric", month: "short" });
}
