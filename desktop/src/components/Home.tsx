import { BookOpen, Brain, Code2, ListChecks } from "lucide-react";
import type { ReactNode, RefObject } from "react";
import { Composer, type ComposerRef } from "./Composer";
import { Logo } from "./Logo";
import "./home.css";

// As sugestões só PREENCHEM a caixa: quem envia é você, e a resposta é real.
const SUGESTOES: { rotulo: string; texto: string; icone: ReactNode }[] = [
  { rotulo: "Analisar um projeto", texto: "Como está o git do projeto ", icone: <Code2 size={15} /> },
  { rotulo: "Organizar minhas tarefas", texto: "Quais são meus lembretes?", icone: <ListChecks size={15} /> },
  { rotulo: "Explicar um código", texto: "Explique este código:\n\n", icone: <BookOpen size={15} /> },
  { rotulo: "Consultar minha memória", texto: "O que você sabe sobre mim?", icone: <Brain size={15} /> },
];

interface Props {
  composer: RefObject<ComposerRef | null>;
  gerando: boolean;
  desativado: boolean;
  aoEnviar: (texto: string) => boolean;
  aoParar: () => void;
}

export function Home({ composer, ...props }: Props) {
  return (
    <div className="home">
      <div className="home-centro">
        <div className="home-logo">
          <Logo tamanho={44} />
        </div>
        <h1>Olá! Como posso ajudar você hoje?</h1>
        <Composer ref={composer} {...props} />
        <div className="sugestoes">
          {SUGESTOES.map((s) => (
            <button
              key={s.rotulo}
              type="button"
              className="sugestao"
              onClick={() => composer.current?.preencher(s.texto)}
            >
              {s.icone}
              {s.rotulo}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
