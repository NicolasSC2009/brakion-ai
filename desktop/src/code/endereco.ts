/** Só http(s) em localhost/127.0.0.1, e nunca o servidor do próprio Brakion. */
export function enderecoLocal(texto: string, portaDoApp = globalThis.location?.port): string | null {
  const completo = /^\d{2,5}$/.test(texto.trim()) ? `http://localhost:${texto.trim()}` : texto.trim();
  try {
    const url = new URL(/^https?:\/\//i.test(completo) ? completo : `http://${completo}`);
    if (!["localhost", "127.0.0.1"].includes(url.hostname)) return null;
    if (url.port && url.port === portaDoApp) return null;
    return url.href;
  } catch {
    return null;
  }
}
