import { createElement } from "react";
import { describe, expect, it } from "vitest";
import { atrasoReconexao } from "../api/chat";
import { contarLinhas } from "../code/diff";
import { enderecoLocal } from "../code/endereco";
import { colarNoTerminal, limparComando, registrarTerminal } from "../code/terminalAtivo";
import type { Conversa, Saude } from "../api/tipos";
import { textoDe } from "../components/Markdown";
import { situacao } from "../components/StatusCerebro";
import { filtrarComandos } from "../lib/comandos";
import { grupoDeTempo, horaCurta } from "../lib/tempo";
import { ordenarConversas } from "../lib/useSpike";
import { rotuloDaVoz } from "../lib/useVoz";

const agora = new Date(2026, 11, 1, 15, 0); // 01/12/2026 15:00
const seg = (d: Date) => d.getTime() / 1000;

describe("grupos de tempo da sidebar", () => {
  it("separa hoje, ontem, semana, mês e meses antigos", () => {
    expect(grupoDeTempo(seg(new Date(2026, 11, 1, 8)), agora)).toBe("Hoje");
    expect(grupoDeTempo(seg(new Date(2026, 10, 30, 23)), agora)).toBe("Ontem");
    expect(grupoDeTempo(seg(new Date(2026, 10, 27)), agora)).toBe("Últimos 7 dias");
    expect(grupoDeTempo(seg(new Date(2026, 10, 10)), agora)).toBe("Últimos 30 dias");
    expect(grupoDeTempo(seg(new Date(2026, 7, 5)), agora)).toBe("agosto de 2026");
  });
  it("hora curta: horário se for hoje, data se não", () => {
    expect(horaCurta(seg(new Date(2026, 11, 1, 9, 5)), agora)).toBe("09:05");
    expect(horaCurta(seg(new Date(2026, 10, 12)), agora)).toMatch(/^12 de nov/);
  });
});

describe("ordem das conversas", () => {
  const c = (id: number, atualizada: number, fixada = false): Conversa => ({
    id,
    titulo: `c${id}`,
    criada: 0,
    atualizada,
    fixada,
    arquivada: false,
  });
  it("fixadas primeiro, depois a mais recente", () => {
    const ordem = ordenarConversas([c(1, 10), c(2, 30), c(3, 5, true), c(4, 20)]).map((x) => x.id);
    expect(ordem).toEqual([3, 2, 4, 1]);
  });
});

describe("estado do cérebro na sidebar", () => {
  const saude = (pronto: boolean) => ({ assistente: "Brakion", cerebro: { pronto } }) as unknown as Saude;
  it("não mostra verde sem conexão nem sem cérebro", () => {
    expect(situacao("reconectando", saude(true)).cor).toBe("aviso");
    expect(situacao("conectado", null).cor).toBe("aviso");
    expect(situacao("conectado", saude(false))).toEqual({ cor: "perigo", texto: "Sem cérebro disponível" });
    expect(situacao("conectado", saude(true))).toEqual({ cor: "sucesso", texto: "Brakion pronto" });
  });
});

describe("reconexão", () => {
  it("espera cresce e para em 10 s", () => {
    expect([0, 1, 2, 3, 10].map(atrasoReconexao)).toEqual([500, 1000, 2000, 4000, 10000]);
  });
});

describe("copiar código", () => {
  it("extrai o texto de elementos aninhados", () => {
    const no = createElement("code", null, "x = ", createElement("span", null, "1"), "\n");
    expect(textoDe(no)).toBe("x = 1\n");
  });
});

describe("contagem do diff", () => {
  it("conta linhas acrescentadas e removidas", () => {
    expect(contarLinhas(["a", "b", "c"].join("\n"), ["a", "B", "c", "d"].join("\n"))).toEqual({
      adicionadas: 2,
      removidas: 1,
    });
    expect(contarLinhas("", ["x", "y"].join("\n"))).toEqual({ adicionadas: 2, removidas: 1 });
  });
});

describe("paleta de comandos", () => {
  it("acha sem acento e com palavras em qualquer ordem", () => {
    const lista = [{ nome: "Configurações: Aparência" }, { nome: "Ligar a voz" }];
    expect(filtrarComandos(lista, "aparencia config")).toEqual([lista[0]]);
    expect(filtrarComandos(lista, "")).toHaveLength(2);
    expect(filtrarComandos(lista, "xyz")).toEqual([]);
  });
});

describe("rótulo da voz", () => {
  const voz = {
    situacao: "ligada" as const, atividade: "ocioso", ativacao: "ativo",
    voce: "", resposta: "", aviso: "", erro: "", frase: "Hey Jarvis",
  };
  it("mostra o estado real", () => {
    expect(rotuloDaVoz(null)).toBe("Voz desligada");
    expect(rotuloDaVoz(voz)).toBe('Esperando "Hey Jarvis"');
    expect(rotuloDaVoz({ ...voz, atividade: "ouvindo" })).toBe("Ouvindo você…");
    expect(rotuloDaVoz({ ...voz, ativacao: "dormindo" })).toBe("Descansando");
    expect(rotuloDaVoz({ ...voz, situacao: "erro" })).toBe("A voz não ligou");
  });
});

describe("comandos para o terminal", () => {
  it("nunca leva um Enter junto: quem executa é o usuário", () => {
    expect(limparComando("npm install\r\nrm x\u0003")).toBe("npm install rm x");
    const escritos: string[] = [];
    const soltar = registrarTerminal({ escrever: (t) => escritos.push(t), ler: () => "", focar: () => undefined });
    colarNoTerminal("npm test\n");
    soltar();
    expect(escritos).toEqual(["npm test"]);
  });
});

describe("prévia", () => {
  it("só abre endereços deste PC, e nunca o próprio Brakion", () => {
    expect(enderecoLocal("5173", "47615")).toBe("http://localhost:5173/");
    expect(enderecoLocal("localhost:3000/x", "47615")).toBe("http://localhost:3000/x");
    expect(enderecoLocal("https://exemplo.com", "47615")).toBeNull();
    expect(enderecoLocal("http://localhost.exemplo.com", "47615")).toBeNull();
    expect(enderecoLocal("127.0.0.1:47615", "47615")).toBeNull();
    expect(enderecoLocal("javascript:alert(1)", "47615")).toBeNull();
  });
});
