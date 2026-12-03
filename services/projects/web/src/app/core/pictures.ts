/** Pictures kept inside formatted text (help-centre articles and approval notes, which have no ticket files),
 *  and turning formatted text back into plain paragraphs. Shared by the editor. */

export const MAX_PICTURE = 1_400_000;  // characters once shrunk; the server refuses more than 1 500 000
export const MAX_TOTAL = 5_500_000;  // the whole text; the server refuses more than 6 000 000
export const PICTURE_TYPES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];
const MAX_SIDE = 1600;

/** The words of a piece of text as plain paragraphs, one per line, with its pictures kept. */
export function plainBlocks(root: HTMLElement): string {
  const lines: string[] = [];
  let line = '';
  const flush = () => { if (line.trim()) lines.push(`<p>${line.trim()}</p>`); line = ''; };
  const blocks = new Set(['P', 'DIV', 'LI', 'BLOCKQUOTE', 'H1', 'H2', 'H3', 'H4', 'UL', 'OL']);
  const walk = (node: Node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      line += escapeHtml(node.textContent ?? '');
      return;
    }
    if (!(node instanceof HTMLElement)) return;
    if (node.tagName === 'BR') { flush(); return; }
    if (node.tagName === 'IMG') { flush(); lines.push(`<p>${node.outerHTML}</p>`); return; }
    const block = blocks.has(node.tagName);
    if (block) flush();
    node.childNodes.forEach(walk);
    if (block) flush();
  };
  root.childNodes.forEach(walk);
  flush();
  return lines.join('');
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** The picture as data the text can hold: at most MAX_SIDE pixels on its longest side. Photos become JPEG; pictures
 *  with see-through parts stay PNG. A small GIF is kept as it is (it may move). */
export async function shrink(file: File): Promise<string> {
  const original = await readAsData(file);
  if (file.type === 'image/gif' && original.length <= MAX_PICTURE) return original;
  const image = await load(original);
  const scale = Math.min(1, MAX_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
  if (scale === 1 && original.length <= 300_000) return original;
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) return original;
  if (file.type === 'image/png') {
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    const png = canvas.toDataURL('image/png');
    if (png.length <= MAX_PICTURE) return png;
  }
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
  for (const quality of [0.85, 0.7, 0.55]) {
    const jpeg = canvas.toDataURL('image/jpeg', quality);
    if (jpeg.length <= MAX_PICTURE) return jpeg;
  }
  return canvas.toDataURL('image/jpeg', 0.4);
}

function readAsData(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function load(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error('unreadable'));
    image.src = src;
  });
}
