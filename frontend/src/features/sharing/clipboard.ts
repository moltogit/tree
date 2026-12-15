/**
 * Copies text to the clipboard using the async Clipboard API and falls back to
 * a temporary selected input + execCommand('copy') when unavailable (http,
 * permissions denied or older browsers).
 */
export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (!text) return false;
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fall through to the legacy path below.
  }
  try {
    const input = document.createElement('textarea');
    input.value = text;
    input.setAttribute('readonly', '');
    input.style.position = 'fixed';
    input.style.top = '0';
    input.style.left = '-9999px';
    input.style.opacity = '0';
    document.body.appendChild(input);
    input.focus();
    input.select();
    const copied =
      typeof document.execCommand === 'function' ? document.execCommand('copy') : false;
    document.body.removeChild(input);
    return copied;
  } catch {
    return false;
  }
}
