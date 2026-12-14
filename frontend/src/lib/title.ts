import { useEffect } from 'react'

/** The browser tab says where one is: "Ideen · nexmark" instead of "nexmark" on every page. */
export function pageTitle(text: string | null | undefined): string {
  const name = (text ?? '').trim()
  return name ? `${name} · nexmark` : 'nexmark'
}

export function useTitle(text: string | null | undefined): void {
  useEffect(() => {
    document.title = pageTitle(text)
  }, [text])
}
