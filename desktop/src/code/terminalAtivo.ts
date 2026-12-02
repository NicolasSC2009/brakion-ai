// Ponte entre o chat e o terminal aberto. Colar NUNCA executa: quem aperta Enter é você.
interface TerminalAtivo {
  escrever: (texto: string) => void;
  ler: (linhas: number) => string;
  focar: () => void;
}

let ativo: TerminalAtivo | null = null;
let esperando: string | null = null;

/** Uma linha só, sem caracteres de controle (um Enter embutido executaria o comando). */
export function limparComando(comando: string): string {
  // eslint-disable-next-line no-control-regex
  return comando.replace(/[\u0000-\u001f\u007f]+/g, " ").trim().slice(0, 300);
}

export function registrarTerminal(terminal: TerminalAtivo): () => void {
  ativo = terminal;
  if (esperando !== null) {
    const comando = esperando;
    esperando = null;
    // O shell acabou de abrir: espera o prompt dele aparecer.
    setTimeout(() => ativo === terminal && (terminal.escrever(comando), terminal.focar()), 1500);
  }
  return () => {
    if (ativo === terminal) ativo = null;
  };
}

export function colarNoTerminal(comando: string): void {
  const limpo = limparComando(comando);
  if (!limpo) return;
  if (ativo) {
    ativo.escrever(limpo);
    ativo.focar();
  } else {
    esperando = limpo; // o painel vai abrir e registrar o terminal
  }
}

export function lerTerminal(linhas = 80): string {
  return ativo?.ler(linhas) ?? "";
}
