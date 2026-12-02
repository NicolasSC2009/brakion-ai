import { Check, Circle, CircleCheck, ListChecks, Play, SquareTerminal, Trash2, Undo2 } from "lucide-react";
import { useState } from "react";
import { Modal } from "../components/ui";
import type { Codigo } from "./useCodigo";

/** Plano do agente: o que falta, e o botão para ele seguir de onde parou. */
export function Plano({ codigo, gerando, aoContinuar }: { codigo: Codigo; gerando: boolean; aoContinuar: () => void }) {
  const { plano } = codigo.rascunho;
  const [aberto, setAberto] = useState(true);
  if (plano.length === 0) return null;
  const feitas = plano.filter((e) => e.feita).length;
  const proxima = plano.findIndex((e) => !e.feita);
  return (
    <section className="plano">
      <header>
        <button type="button" className="plano-titulo" aria-expanded={aberto} onClick={() => setAberto((a) => !a)}>
          <ListChecks size={15} />
          <strong>Plano</strong>
          <span>
            {feitas} de {plano.length}
          </span>
        </button>
        {!gerando && feitas < plano.length && codigo.modo === "assistido" && (
          <button type="button" className="botao" onClick={aoContinuar}>
            <Play size={13} /> Continuar
          </button>
        )}
        {!gerando && (
          <button type="button" className="botao-icone" aria-label="Limpar plano" data-dica="Limpar plano" onClick={() => void codigo.limparPlano()}>
            <Trash2 size={14} />
          </button>
        )}
      </header>
      <progress value={feitas} max={plano.length} aria-label="Andamento do plano" />
      {aberto && (
        <ol>
          {plano.map((etapa, i) => (
            <li key={`${i}-${etapa.texto}`} className={etapa.feita ? "feita" : i === proxima ? "proxima" : ""}>
              {etapa.feita ? <CircleCheck size={14} /> : <Circle size={14} />}
              <span>{etapa.texto}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/** Comandos sugeridos: o botão só COLA no terminal; quem aperta Enter é você. */
export function Comandos({ codigo }: { codigo: Codigo }) {
  const { comandos } = codigo.rascunho;
  if (comandos.length === 0) return null;
  return (
    <section className="comandos">
      <h4>Para você rodar no terminal</h4>
      {comandos.map((c, i) => (
        <div key={`${i}-${c.comando}`} className="comando">
          <div>
            <code className="selecionavel">{c.comando}</code>
            {c.motivo && <small>{c.motivo}</small>}
          </div>
          <button
            type="button"
            className="botao"
            title="Cola no terminal sem executar; confira e aperte Enter"
            onClick={() => codigo.colarComando(c.comando)}
          >
            <SquareTerminal size={14} /> Colar
          </button>
        </div>
      ))}
    </section>
  );
}

/** Resumo das propostas: revisar, aceitar tudo, descartar tudo, desfazer o último aceite. */
export function BarraRascunho({ codigo, aoRevisar }: { codigo: Codigo; aoRevisar: () => void }) {
  const [descartar, setDescartar] = useState(false);
  const [desfazer, setDesfazer] = useState(false);
  const n = codigo.pendentes.length;
  const desfaz = codigo.rascunho.pode_desfazer;
  if (n === 0 && desfaz === 0) return null;
  return (
    <div className="barra-rascunho">
      {n > 0 ? (
        <>
          <button type="button" className="barra-rascunho-info" onClick={aoRevisar}>
            {n} {n === 1 ? "arquivo esperando" : "arquivos esperando"} revisão
          </button>
          <button type="button" className="botao" onClick={() => setDescartar(true)}>
            Descartar
          </button>
          <button type="button" className="botao primario" onClick={() => void codigo.aceitarTodas()}>
            <Check size={14} /> Aceitar tudo
          </button>
        </>
      ) : (
        <button type="button" className="barra-rascunho-info" onClick={() => setDesfazer(true)}>
          <Undo2 size={14} /> Desfazer último aceite ({desfaz})
        </button>
      )}
      {descartar && (
        <Confirmar
          titulo="Descartar o rascunho?"
          texto={`As ${n} propostas pendentes somem. Os arquivos do projeto não mudam.`}
          acao="Descartar"
          aoFechar={() => setDescartar(false)}
          aoConfirmar={() => void codigo.rejeitarTodas()}
        />
      )}
      {desfazer && (
        <Confirmar
          titulo="Desfazer o último aceite?"
          texto={`Até ${desfaz} arquivos voltam a como eram; os criados vão para a Lixeira. Quem mudou depois fica como está.`}
          acao="Desfazer"
          aoFechar={() => setDesfazer(false)}
          aoConfirmar={() => void codigo.desfazerLote()}
        />
      )}
    </div>
  );
}

function Confirmar({
  titulo,
  texto,
  acao,
  aoFechar,
  aoConfirmar,
}: {
  titulo: string;
  texto: string;
  acao: string;
  aoFechar: () => void;
  aoConfirmar: () => void;
}) {
  return (
    <Modal
      titulo={titulo}
      aoFechar={aoFechar}
      acoes={
        <>
          <button type="button" className="botao" onClick={aoFechar} autoFocus>
            Cancelar
          </button>
          <button
            type="button"
            className="botao perigo"
            onClick={() => {
              aoFechar();
              aoConfirmar();
            }}
          >
            {acao}
          </button>
        </>
      }
    >
      <p>{texto}</p>
    </Modal>
  );
}
