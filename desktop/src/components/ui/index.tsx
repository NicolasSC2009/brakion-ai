import { type ReactNode, useEffect, useRef } from "react";
import "./ui.css";

export function BotaoIcone({
  dica,
  lado,
  onClick,
  children,
  desativado,
  className = "",
}: {
  dica: string;
  lado?: "baixo" | "direita";
  onClick?: () => void;
  children: ReactNode;
  desativado?: boolean;
  className?: string;
}) {
  return (
    <button
      type="button"
      className={`botao-icone ${className}`}
      aria-label={dica}
      data-dica={dica}
      data-dica-lado={lado}
      onClick={onClick}
      disabled={desativado}
    >
      {children}
    </button>
  );
}

/** Modal acessível: Esc fecha, foco no botão seguro, clique fora fecha. */
export function Modal({
  titulo,
  children,
  aoFechar,
  acoes,
}: {
  titulo: string;
  children: ReactNode;
  aoFechar: () => void;
  acoes?: ReactNode;
}) {
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && aoFechar();
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [aoFechar]);
  return (
    <div className="modal-fundo" onMouseDown={(e) => e.target === e.currentTarget && aoFechar()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={titulo}>
        <h2>{titulo}</h2>
        {children}
        {acoes && <div className="modal-acoes">{acoes}</div>}
      </div>
    </div>
  );
}

export interface ItemMenu {
  rotulo: string;
  icone?: ReactNode;
  perigo?: boolean;
  acao: () => void;
}

/** Menu de contexto posicionado no ponto do clique; fecha ao clicar fora ou Esc. */
export function Menu({
  x,
  y,
  itens,
  aoFechar,
}: {
  x: number;
  y: number;
  itens: ItemMenu[];
  aoFechar: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const fora = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && aoFechar();
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && aoFechar();
    window.addEventListener("mousedown", fora);
    window.addEventListener("keydown", tecla);
    ref.current?.querySelector("button")?.focus();
    return () => {
      window.removeEventListener("mousedown", fora);
      window.removeEventListener("keydown", tecla);
    };
  }, [aoFechar]);
  const largura = 200;
  const esquerda = Math.min(x, window.innerWidth - largura - 8);
  return (
    <div ref={ref} className="menu" role="menu" style={{ left: esquerda, top: y }}>
      {itens.map((item) => (
        <button
          key={item.rotulo}
          type="button"
          role="menuitem"
          className={item.perigo ? "perigo" : ""}
          onClick={() => {
            aoFechar();
            item.acao();
          }}
        >
          {item.icone}
          {item.rotulo}
        </button>
      ))}
    </div>
  );
}
