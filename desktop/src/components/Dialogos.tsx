import { CircleAlert, CircleCheck, Info, ShieldAlert, TriangleAlert, X } from "lucide-react";
import type { Aviso, PedidoConfirmacao } from "../lib/useSpike";
import { Modal } from "./ui";
import "./dialogos.css";

/** Ação sensível no computador: só o clique em "Confirmar" autoriza. */
export function ConfirmarAcao({
  pedido,
  aoResponder,
}: {
  pedido: PedidoConfirmacao;
  aoResponder: (sim: boolean) => void;
}) {
  return (
    <Modal
      titulo="Confirmar ação"
      aoFechar={() => aoResponder(false)}
      acoes={
        <>
          <button type="button" className="botao" onClick={() => aoResponder(false)} autoFocus>
            Cancelar
          </button>
          <button type="button" className="botao primario" onClick={() => aoResponder(true)}>
            Confirmar
          </button>
        </>
      }
    >
      <div className="confirmar-corpo">
        <ShieldAlert size={22} className="confirmar-icone" />
        <div>
          <p className="confirmar-pergunta">{pedido.pergunta}</p>
          <p className="confirmar-nota">
            O Brakion pediu para fazer isto no seu computador. Se você não confirmar em 1 minuto, nada é feito.
          </p>
        </div>
      </div>
    </Modal>
  );
}

const ICONES = {
  sucesso: <CircleCheck size={16} />,
  info: <Info size={16} />,
  aviso: <TriangleAlert size={16} />,
  erro: <CircleAlert size={16} />,
};

export function Avisos({ avisos, aoFechar }: { avisos: Aviso[]; aoFechar: (id: number) => void }) {
  return (
    <div className="avisos" role="status" aria-live="polite">
      {avisos.map((aviso) => (
        <div key={aviso.id} className={`aviso ${aviso.tipo}`}>
          {ICONES[aviso.tipo]}
          <span>{aviso.texto}</span>
          <button type="button" aria-label="Fechar aviso" onClick={() => aoFechar(aviso.id)}>
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}
