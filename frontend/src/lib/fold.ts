/** A text as the server compares it (`services/folding.py` `fold`): lower case, umlauts written out, other accents gone. */
const GERMAN: Record<string, string> = { ä: 'ae', ö: 'oe', ü: 'ue', ß: 'ss' }

export function fold(text: string): string {
  return text
    .normalize('NFC')
    .toLowerCase()
    .replace(/[äöüß]/g, (char) => GERMAN[char] ?? char)
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .normalize('NFC')
}

/** The text with every accent gone and umlauts as their bare letter ("Äpfel" → "apfel"), as `folding.plain`: so a
 * filter typed without umlauts finds them as well. */
export function plain(text: string): string {
  return text.normalize('NFC').toLowerCase().replace(/ß/g, 'ss').normalize('NFKD').replace(/\p{M}/gu, '').normalize('NFC')
}

/** Whether `text` holds `typed`, regardless of case, accents and umlauts written out or not. */
export function holds(text: string, typed: string): boolean {
  return fold(text).includes(fold(typed)) || plain(text).includes(plain(typed))
}
