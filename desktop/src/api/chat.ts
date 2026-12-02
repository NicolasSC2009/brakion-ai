// WebSocket do chat: autentica, reconecta com espera crescente e entrega os eventos.
import { token } from "./cliente";
import type { EstadoConexao, EventoChat } from "./tipos";

type Ouvinte = (evento: EventoChat) => void;
type OuvinteEstado = (estado: EstadoConexao) => void;

export function atrasoReconexao(tentativa: number): number {
  // 0,5 s, 1 s, 2 s, 4 s... até 10 s.
  return Math.min(10_000, 500 * 2 ** tentativa);
}

export class ConexaoChat {
  private ws: WebSocket | null = null;
  private tentativas = 0;
  private encerrada = false;
  private ouvintes = new Set<Ouvinte>();
  private ouvintesEstado = new Set<OuvinteEstado>();
  estado: EstadoConexao = "conectando";

  constructor(private url = ConexaoChat.urlPadrao()) {}

  static urlPadrao(): string {
    const protocolo = location.protocol === "https:" ? "wss:" : "ws:";
    return `${protocolo}//${location.host}/ws/chat`;
  }

  conectar(): void {
    this.encerrada = false;
    const ws = new WebSocket(this.url);
    this.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify({ tipo: "autenticar", token: token() }));
    ws.onmessage = (mensagem) => {
      const evento = JSON.parse(mensagem.data) as EventoChat;
      if (evento.tipo === "pronto") {
        this.tentativas = 0;
        this.mudarEstado("conectado");
      }
      this.ouvintes.forEach((ouvinte) => ouvinte(evento));
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ws = null;
      if (this.encerrada) {
        this.mudarEstado("desconectado");
        return;
      }
      this.mudarEstado("reconectando");
      setTimeout(() => this.conectar(), atrasoReconexao(this.tentativas++));
    };
  }

  enviar(dados: object): boolean {
    if (this.ws?.readyState !== WebSocket.OPEN || this.estado !== "conectado") return false;
    this.ws.send(JSON.stringify(dados));
    return true;
  }

  ouvir(ouvinte: Ouvinte): () => void {
    this.ouvintes.add(ouvinte);
    return () => this.ouvintes.delete(ouvinte);
  }

  ouvirEstado(ouvinte: OuvinteEstado): () => void {
    this.ouvintesEstado.add(ouvinte);
    ouvinte(this.estado);
    return () => this.ouvintesEstado.delete(ouvinte);
  }

  fechar(): void {
    this.encerrada = true;
    this.ws?.close();
  }

  private mudarEstado(estado: EstadoConexao): void {
    this.estado = estado;
    this.ouvintesEstado.forEach((ouvinte) => ouvinte(estado));
  }
}
