// Processo principal do Brakion.AI (Electron).
// Sobe o cérebro (python -m jarvis --servidor), espera ele anunciar porta e token, e
// abre a interface servida por ele. Ao fechar, encerra o servidor (sem processos órfãos).
const { app, BrowserWindow, dialog, ipcMain, shell } = require("electron");
const { spawn, execFileSync } = require("node:child_process");
const { randomBytes } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const RAIZ = process.env.SPIKE_RAIZ || path.resolve(__dirname, "..", "..");
const PYTHON = path.join(RAIZ, ".venv", "Scripts", "python.exe");
const TEMPO_LIMITE_MS = 90_000;
// Porta fixa: o que a interface lembra (último projeto, tamanhos) é por endereço. Se
// estiver ocupada, o servidor usa outra e só essa lembrança não aparece.
const PORTA = 47615;
// Mesmo token enquanto o app estiver aberto: se o cérebro reiniciar, a tela reconecta.
const TOKEN = randomBytes(32).toString("base64url");
const MAX_REINICIOS = 2; // por minuto

app.setName("Brakion.AI");
// A pasta continua a mesma de antes da troca de nome: nada do que estava guardado se perde.
app.setPath("userData", path.join(app.getPath("appData"), "Spike.AI"));

let janela = null;
let servidor = null; // { processo, porta, token }
let saindo = false;
let ultimoErro = "";
let reinicios = []; // horários em que o cérebro caiu e foi religado

// ------------------------------------------------------------------ instância única

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!janela) return;
    if (janela.isMinimized()) janela.restore();
    janela.focus();
  });
}

// ------------------------------------------------------------------ janela

const arquivoJanela = () => path.join(app.getPath("userData"), "janela.json");

function lerEstadoJanela() {
  try {
    return JSON.parse(fs.readFileSync(arquivoJanela(), "utf-8"));
  } catch {
    return { width: 1280, height: 820 };
  }
}

function salvarEstadoJanela() {
  if (!janela || janela.isDestroyed()) return;
  const estado = { ...janela.getNormalBounds(), maximizada: janela.isMaximized() };
  try {
    fs.writeFileSync(arquivoJanela(), JSON.stringify(estado));
  } catch {
    /* sem permissão de escrita: só não lembra o tamanho */
  }
}

function paginaDeEstado(titulo, detalhe, comBotao) {
  const html = `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<style>
  html,body{margin:0;height:100%;background:#0B0F17;color:#F1F5F9;font-family:"Segoe UI",system-ui,sans-serif}
  body{display:grid;place-items:center;-webkit-app-region:drag}
  .c{text-align:center;max-width:520px;padding:24px}
  h1{font-size:18px;font-weight:600;margin:20px 0 8px}
  p{color:#94A3B8;font-size:14px;line-height:1.6;margin:0;white-space:pre-wrap}
  .pontos{display:inline-flex;gap:6px}.pontos i{width:8px;height:8px;border-radius:50%;background:#38BDF8;animation:p 1.2s infinite}
  .pontos i:nth-child(2){animation-delay:.15s;background:#6D8EF5}.pontos i:nth-child(3){animation-delay:.3s;background:#6366F1}
  @keyframes p{0%,100%{opacity:.3;transform:scale(.85)}50%{opacity:1;transform:scale(1)}}
  button{-webkit-app-region:no-drag;margin-top:20px;height:36px;padding:0 18px;border:0;border-radius:10px;background:#6366F1;color:#fff;font-size:14px;cursor:pointer}
  code{color:#F87171;font-size:12px}
</style></head><body><div class="c">
<svg width="44" height="44" viewBox="0 0 32 32"><defs><linearGradient id="g" x1="6" y1="29" x2="27" y2="4" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#6366F1"/><stop offset="1" stop-color="#38BDF8"/></linearGradient></defs><path d="M7 4H18.2C22.4 4 25 6.4 25 9.9C25 12.3 23.8 14.1 21.8 15C24.6 15.8 26.2 18 26.2 21C26.2 25.2 23.2 28 18.6 28H7ZM12.2 8.4V13.6H17.6C19.2 13.6 20.1 12.6 20.1 11S19.2 8.4 17.6 8.4ZM12.2 17.8V23.6H18.2C20 23.6 21.1 22.5 21.1 20.7S20 17.8 18.2 17.8ZM6.9 20.6L13.2 14.6V16.6L6.9 22.6Z" fill="url(#g)" fill-rule="evenodd"/></svg>
<h1>${titulo}</h1>
${comBotao ? `<p>${detalhe}</p><button onclick="window.spike.tentarDeNovo()">Tentar de novo</button>` : `<div class="pontos"><i></i><i></i><i></i></div><p style="margin-top:14px">${detalhe}</p>`}
</div></body></html>`;
  return `data:text/html;charset=utf-8,${encodeURIComponent(html)}`;
}

function escapar(texto) {
  return String(texto).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}

function criarJanela() {
  const estado = lerEstadoJanela();
  janela = new BrowserWindow({
    x: estado.x,
    y: estado.y,
    width: estado.width,
    height: estado.height,
    minWidth: 860,
    minHeight: 560,
    frame: false,
    show: false,
    backgroundColor: "#0B0F17",
    title: "Brakion.AI",
    ...(fs.existsSync(path.join(__dirname, "brakion.png")) ? { icon: path.join(__dirname, "brakion.png") } : {}),
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      devTools: Boolean(process.env.SPIKE_DEV),
    },
  });
  if (estado.maximizada) janela.maximize();
  janela.once("ready-to-show", () => janela.show());
  janela.on("close", salvarEstadoJanela);
  janela.on("closed", () => (janela = null));

  // Só a nossa interface usa a área de transferência; a prévia de sites não ganha permissões
  // (câmera, localização, notificações...).
  const permitida = (conteudo, permissao, url) =>
    Boolean(servidor) &&
    conteudo === janela?.webContents &&
    url.startsWith(`http://127.0.0.1:${servidor.porta}`) &&
    ["clipboard-read", "clipboard-sanitized-write"].includes(permissao);
  const sessaoWeb = janela.webContents.session;
  sessaoWeb.setPermissionRequestHandler((conteudo, permissao, responder, detalhes) =>
    responder(permitida(conteudo, permissao, detalhes.requestingUrl || "")),
  );
  sessaoWeb.setPermissionCheckHandler((conteudo, permissao, origem) => permitida(conteudo, permissao, origem));

  // Nada de navegar para fora do app nem abrir janelas novas dentro dele.
  janela.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  janela.webContents.on("will-navigate", (evento, url) => {
    if (!servidor || !url.startsWith(`http://127.0.0.1:${servidor.porta}/`)) evento.preventDefault();
  });

  // Arquivo não salvo no Brakion CODE: pergunta antes de fechar.
  janela.webContents.on("will-prevent-unload", (evento) => {
    const escolha = dialog.showMessageBoxSync(janela, {
      type: "warning",
      title: "Brakion.AI",
      message: "Há arquivos não salvos no Brakion CODE.",
      detail: "Se sair agora, essas edições se perdem.",
      buttons: ["Voltar", "Sair sem salvar"],
      defaultId: 0,
      cancelId: 0,
    });
    if (escolha === 1) evento.preventDefault();
  });

  if (process.env.SPIKE_AUTOTESTE) {
    // Autoteste com roteiro (só com a variável definida; nunca no uso normal):
    // [{ "js": "código na página", "espera": ms, "captura": "arquivo.png" }, ...]
    const passos = JSON.parse(fs.readFileSync(process.env.SPIKE_AUTOTESTE, "utf-8"));
    let rodou = false;
    janela.webContents.on("did-finish-load", async () => {
      if (rodou || !servidor || !janela.webContents.getURL().startsWith("http")) return;
      rodou = true;
      for (const passo of passos) {
        try {
          if (passo.js) {
            const r = await janela.webContents.executeJavaScript(passo.js, true);
            if (r !== undefined) console.log(`[autoteste] ${String(r).slice(0, 400)}`);
          }
        } catch (erro) {
          console.log(`[autoteste] erro: ${erro.message}`);
        }
        await new Promise((ok) => setTimeout(ok, passo.espera || 500));
        if (passo.captura) {
          const imagem = await janela.webContents.capturePage();
          fs.writeFileSync(passo.captura, imagem.toPNG());
        }
      }
      app.quit();
    });
  }

  if (process.env.SPIKE_CAPTURA) {
    // Autoteste: tira um print da interface carregada e fecha (usado nos testes).
    janela.webContents.on("did-finish-load", () => {
      if (!servidor || !janela.webContents.getURL().startsWith("http")) return;
      setTimeout(async () => {
        const imagem = await janela.webContents.capturePage();
        fs.writeFileSync(process.env.SPIKE_CAPTURA, imagem.toPNG());
        app.quit();
      }, Number(process.env.SPIKE_CAPTURA_ESPERA_MS || 2500));
    });
  }
  janela.loadURL(paginaDeEstado("Brakion.AI", "Ligando o cérebro…", false));
}

// ------------------------------------------------------------------ servidor (cérebro)

function iniciarServidor() {
  return new Promise((resolve, reject) => {
    if (!fs.existsSync(PYTHON)) {
      reject(new Error(`Não achei o Python do Jarvis em:\n${PYTHON}\n\nRode "uv sync" na pasta do projeto.`));
      return;
    }
    const processo = spawn(PYTHON, ["-m", "jarvis", "--servidor", "--porta", String(PORTA)], {
      cwd: RAIZ,
      windowsHide: true,
      env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1", SPIKE_TOKEN_SERVIDOR: TOKEN },
    });
    let saida = "";
    let erros = "";
    const limite = setTimeout(() => {
      reject(new Error("O cérebro demorou demais para ligar (mais de 90 s)."));
      encerrarServidor(processo);
    }, TEMPO_LIMITE_MS);

    processo.stdout.setEncoding("utf-8");
    processo.stdout.on("data", (pedaco) => {
      saida += pedaco;
      let fim;
      while ((fim = saida.indexOf("\n")) >= 0) {
        const linha = saida.slice(0, fim).trim();
        saida = saida.slice(fim + 1);
        try {
          const info = JSON.parse(linha);
          if (info.spike === "pronto") {
            clearTimeout(limite);
            resolve({ processo, porta: info.porta, token: info.token });
          }
        } catch {
          /* linha que não é o anúncio: ignora */
        }
      }
    });
    processo.stderr.setEncoding("utf-8");
    processo.stderr.on("data", (pedaco) => {
      erros = (erros + pedaco).slice(-4000);
      ultimoErro = erros;
    });
    processo.on("exit", (codigo) => {
      clearTimeout(limite);
      reject(new Error(`O cérebro fechou ao ligar (código ${codigo}).`));
      if (servidor && servidor.processo === processo) {
        servidor = null;
        const agora = Date.now();
        reinicios = reinicios.filter((t) => agora - t < 60_000);
        if (!saindo && janela && reinicios.length < MAX_REINICIOS) {
          reinicios.push(agora);
          religar();
        } else if (!saindo && janela) {
          janela.loadURL(
            paginaDeEstado("O cérebro parou", escapar(`O servidor do Brakion fechou (código ${codigo}).\n${ultimoLinhas()}`), true),
          );
        }
      }
    });
  });
}

function ultimoLinhas() {
  return ultimoErro.trim().split("\n").slice(-4).join("\n");
}

function encerrarServidor(processo) {
  if (!processo || processo.exitCode !== null) return;
  try {
    // /T: leva junto os filhos; sem isso o Python poderia ficar órfão.
    execFileSync("taskkill", ["/PID", String(processo.pid), "/T", "/F"], { windowsHide: true, stdio: "ignore" });
  } catch {
    processo.kill();
  }
}

/** O cérebro caiu: liga outro sem trocar a página (as edições abertas não se perdem). */
async function religar() {
  try {
    servidor = await iniciarServidor();
    if (janela && servidor.porta !== PORTA) await janela.loadURL(`http://127.0.0.1:${servidor.porta}/`);
  } catch (erro) {
    if (janela && !saindo) {
      janela.loadURL(paginaDeEstado("O cérebro parou", escapar(`${erro.message}\n\n${ultimoLinhas()}`), true));
    }
  }
}

async function ligar() {
  if (janela) janela.loadURL(paginaDeEstado("Brakion.AI", "Ligando o cérebro…", false));
  try {
    servidor = await iniciarServidor();
    if (janela) await janela.loadURL(`http://127.0.0.1:${servidor.porta}/`);
  } catch (erro) {
    if (janela) {
      const detalhe = `${erro.message}${ultimoErro ? `\n\n${ultimoLinhas()}` : ""}`;
      janela.loadURL(paginaDeEstado("Não consegui ligar o cérebro", escapar(detalhe), true));
    }
  }
}

// ------------------------------------------------------------------ ponte com a página

function daNossaPagina(evento) {
  const url = evento.senderFrame?.url || "";
  return Boolean(servidor) && url.startsWith(`http://127.0.0.1:${servidor.porta}/`);
}

ipcMain.on("spike:token", (evento) => {
  // O token só vai para a interface servida pelo nosso próprio servidor.
  evento.returnValue = daNossaPagina(evento) ? servidor.token : "";
});
ipcMain.on("spike:minimizar", () => janela?.minimize());
ipcMain.on("spike:maximizar", () => (janela?.isMaximized() ? janela.unmaximize() : janela?.maximize()));
ipcMain.on("spike:fechar", () => janela?.close());
ipcMain.on("spike:abrirLink", (_evento, url) => {
  if (typeof url === "string" && /^https?:\/\//i.test(url)) shell.openExternal(url);
});
ipcMain.handle("spike:escolherPasta", async (evento) => {
  // Só a nossa interface pode abrir o seletor; quem escolhe a pasta é você.
  if (!daNossaPagina(evento) || !janela) return null;
  const resultado = await dialog.showOpenDialog(janela, {
    title: "Abrir projeto no Brakion CODE",
    properties: ["openDirectory"],
  });
  return resultado.canceled ? null : resultado.filePaths[0];
});
ipcMain.on("spike:tentar", () => {
  if (servidor) encerrarServidor(servidor.processo);
  servidor = null;
  ligar();
});

// ------------------------------------------------------------------ ciclo de vida

app.whenReady().then(() => {
  app.setAppUserModelId("ai.spike.desktop");
  criarJanela();
  ligar();
});

app.on("before-quit", () => {
  saindo = true;
  if (servidor) encerrarServidor(servidor.processo);
});

app.on("window-all-closed", () => app.quit());
