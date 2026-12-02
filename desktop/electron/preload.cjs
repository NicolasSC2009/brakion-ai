// Ponte mínima entre a página e o Electron. A página NÃO tem acesso ao Node:
// só ao token (entregue apenas à interface do nosso servidor) e aos botões da janela.
const { contextBridge, ipcRenderer } = require("electron");

let token = null;

contextBridge.exposeInMainWorld("spike", {
  token: () => {
    if (token === null) token = ipcRenderer.sendSync("spike:token");
    return token;
  },
  janela: {
    minimizar: () => ipcRenderer.send("spike:minimizar"),
    maximizar: () => ipcRenderer.send("spike:maximizar"),
    fechar: () => ipcRenderer.send("spike:fechar"),
  },
  abrirLink: (url) => ipcRenderer.send("spike:abrirLink", url),
  escolherPasta: () => ipcRenderer.invoke("spike:escolherPasta"),
  tentarDeNovo: () => ipcRenderer.send("spike:tentar"),
});
