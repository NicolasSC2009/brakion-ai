import {
  ChevronDown,
  ChevronRight,
  Copy,
  File,
  FilePlus,
  Folder,
  FolderOpen,
  FolderPlus,
  Paperclip,
  Pencil,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import { apiCode } from "../api/cliente";
import type { ItemArvore } from "../api/tipos";
import { BotaoIcone, Menu, Modal } from "../components/ui";
import type { Codigo } from "./useCodigo";

type Avisar = (tipo: "sucesso" | "info" | "aviso" | "erro", texto: string) => void;

interface Pedido {
  tipo: "novo-arquivo" | "nova-pasta" | "renomear";
  base: string; // pasta onde criar, ou o item a renomear
}

/** Explorador de arquivos do projeto: carrega cada pasta só quando você abre. */
export function Explorador({ codigo, avisar }: { codigo: Codigo; avisar: Avisar }) {
  const { workspace, arvore, abertas } = codigo;
  const [menu, setMenu] = useState<{ x: number; y: number; item: ItemArvore | null } | null>(null);
  const [pedido, setPedido] = useState<Pedido | null>(null);
  const [excluir, setExcluir] = useState<ItemArvore | null>(null);
  if (!workspace) return null;

  const executar = async (nome: string) => {
    if (!pedido || !nome.trim()) return setPedido(null);
    const alvo = pedido.base ? `${pedido.base}/${nome.trim()}` : nome.trim();
    try {
      if (pedido.tipo === "renomear") {
        const pai = pedido.base.includes("/") ? pedido.base.slice(0, pedido.base.lastIndexOf("/")) : "";
        await apiCode.renomear(workspace.id, pedido.base, pai ? `${pai}/${nome.trim()}` : nome.trim());
        codigo.recarregarPai(pedido.base);
      } else {
        await apiCode.criar(workspace.id, alvo, pedido.tipo === "nova-pasta" ? "pasta" : "arquivo");
        void codigo.carregarPasta(workspace.id, pedido.base);
        if (pedido.tipo === "novo-arquivo") void codigo.abrirArquivo(alvo);
      }
    } catch (erro) {
      avisar("erro", (erro as Error).message);
    }
    setPedido(null);
  };

  const marcas = new Map(codigo.git?.git ? codigo.git.arquivos.map((a) => [a.caminho, a.tipo]) : []);
  const linha = (item: ItemArvore, nivel: number) => {
    const marca = marcas.get(item.caminho);
    const aberta = abertas.has(item.caminho);
    const anexado = codigo.anexos.includes(item.caminho);
    return (
      <div key={item.caminho}>
        <button
          type="button"
          className={`arvore-item ${codigo.ativa === item.caminho ? "ativo" : ""} ${item.pesada ? "pesada" : ""}`}
          style={{ paddingLeft: 8 + nivel * 14 }}
          title={item.pesada ? `${item.caminho} (pasta pesada: dependências ou build)` : item.caminho}
          onClick={() => (item.tipo === "pasta" ? codigo.alternarPasta(item.caminho) : void codigo.abrirArquivo(item.caminho))}
          onContextMenu={(e) => {
            e.preventDefault();
            setMenu({ x: e.clientX, y: e.clientY, item });
          }}
        >
          {item.tipo === "pasta" ? (
            <>
              {aberta ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              {aberta ? <FolderOpen size={15} className="icone-pasta" /> : <Folder size={15} className="icone-pasta" />}
            </>
          ) : (
            <>
              <span className="espaco-seta" />
              <File size={15} className="icone-arquivo" />
            </>
          )}
          <span className={`arvore-nome ${marca ? `git-${marca}` : ""}`}>{item.nome}</span>
          {anexado && <Paperclip size={12} className="icone-anexo" />}
        </button>
        {item.tipo === "pasta" && aberta && (arvore[item.caminho] ?? []).map((filho) => linha(filho, nivel + 1))}
      </div>
    );
  };

  const pastaDoMenu = (item: ItemArvore | null) =>
    !item ? "" : item.tipo === "pasta" ? item.caminho : item.caminho.split("/").slice(0, -1).join("/");

  return (
    <aside className="explorador" onContextMenu={(e) => e.target === e.currentTarget && (e.preventDefault(), setMenu({ x: e.clientX, y: e.clientY, item: null }))}>
      <div className="painel-topo">
        <span>{workspace.nome}</span>
        <div>
          <BotaoIcone dica="Novo arquivo" onClick={() => setPedido({ tipo: "novo-arquivo", base: "" })}>
            <FilePlus size={15} />
          </BotaoIcone>
          <BotaoIcone dica="Nova pasta" onClick={() => setPedido({ tipo: "nova-pasta", base: "" })}>
            <FolderPlus size={15} />
          </BotaoIcone>
          <BotaoIcone dica="Atualizar" onClick={() => void codigo.carregarPasta(workspace.id, "")}>
            <RefreshCw size={14} />
          </BotaoIcone>
        </div>
      </div>
      <div className="arvore" role="tree">
        {(arvore[""] ?? []).map((item) => linha(item, 0))}
      </div>

      {menu && (
        <Menu
          x={menu.x}
          y={menu.y}
          aoFechar={() => setMenu(null)}
          itens={[
            { rotulo: "Novo arquivo", icone: <FilePlus size={15} />, acao: () => setPedido({ tipo: "novo-arquivo", base: pastaDoMenu(menu.item) }) },
            { rotulo: "Nova pasta", icone: <FolderPlus size={15} />, acao: () => setPedido({ tipo: "nova-pasta", base: pastaDoMenu(menu.item) }) },
            ...(menu.item
              ? [
                  ...(menu.item.tipo === "arquivo"
                    ? [
                        {
                          rotulo: codigo.anexos.includes(menu.item.caminho) ? "Tirar do contexto do chat" : "Anexar ao chat",
                          icone: <Paperclip size={15} />,
                          acao: () => codigo.alternarAnexo(menu.item!.caminho),
                        },
                      ]
                    : []),
                  { rotulo: "Renomear", icone: <Pencil size={15} />, acao: () => setPedido({ tipo: "renomear", base: menu.item!.caminho }) },
                  { rotulo: "Copiar caminho", icone: <Copy size={15} />, acao: () => void navigator.clipboard.writeText(menu.item!.caminho) },
                  { rotulo: "Excluir", icone: <Trash2 size={15} />, perigo: true, acao: () => setExcluir(menu.item) },
                ]
              : []),
          ]}
        />
      )}

      {pedido && (
        <PedirNome
          titulo={pedido.tipo === "renomear" ? "Renomear" : pedido.tipo === "nova-pasta" ? "Nova pasta" : "Novo arquivo"}
          inicial={pedido.tipo === "renomear" ? (pedido.base.split("/").pop() ?? "") : ""}
          onde={pedido.tipo === "renomear" ? "" : pedido.base || workspace.nome}
          aoConfirmar={(nome) => void executar(nome)}
          aoFechar={() => setPedido(null)}
        />
      )}

      {excluir && (
        <Modal
          titulo={`Excluir ${excluir.nome}?`}
          aoFechar={() => setExcluir(null)}
          acoes={
            <>
              <button type="button" className="botao" onClick={() => setExcluir(null)} autoFocus>
                Cancelar
              </button>
              <button
                type="button"
                className="botao perigo"
                onClick={async () => {
                  const alvo = excluir;
                  setExcluir(null);
                  try {
                    await apiCode.excluir(workspace.id, alvo.caminho);
                    codigo.fecharAba(alvo.caminho);
                    codigo.recarregarPai(alvo.caminho);
                    avisar("sucesso", `${alvo.nome} foi para a Lixeira.`);
                  } catch (erro) {
                    avisar("erro", (erro as Error).message);
                  }
                }}
              >
                Mandar para a Lixeira
              </button>
            </>
          }
        >
          <p>
            {excluir.tipo === "pasta" ? "A pasta e tudo dentro dela vão" : "O arquivo vai"} para a Lixeira do Windows; dá para
            restaurar de lá.
          </p>
        </Modal>
      )}
    </aside>
  );
}

function PedirNome({
  titulo,
  inicial,
  onde,
  aoConfirmar,
  aoFechar,
}: {
  titulo: string;
  inicial: string;
  onde: string;
  aoConfirmar: (nome: string) => void;
  aoFechar: () => void;
}) {
  const [nome, setNome] = useState(inicial);
  return (
    <Modal titulo={titulo} aoFechar={aoFechar}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          aoConfirmar(nome);
        }}
      >
        {onde && <p className="pedir-onde">Em: {onde}</p>}
        <input
          className="campo-modal selecionavel"
          value={nome}
          autoFocus
          maxLength={200}
          aria-label="Nome"
          onFocus={(e) => e.currentTarget.select()}
          onChange={(e) => setNome(e.target.value)}
        />
        <div className="modal-acoes">
          <button type="button" className="botao" onClick={aoFechar}>
            Cancelar
          </button>
          <button type="submit" className="botao primario" disabled={!nome.trim()}>
            Confirmar
          </button>
        </div>
      </form>
    </Modal>
  );
}
