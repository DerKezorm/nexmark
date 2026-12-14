/**
 * The bookmarklet (MARK-14 AC-2, EC-3): a click opens nexmark's small window `/save` with the page's address and
 * title. A page that forbids other windows, or a browser that blocks the window, gets nexmark in a new tab; where even
 * that is refused, the tab itself goes to nexmark and comes back after saving.
 */

/** Where this nexmark answers, as the bookmarklet is made (a proxy's sub-path included). */
export function appAddress(): string {
  const base = (import.meta.env.BASE_URL ?? '/').replace(/\/+$/, '')
  return window.location.origin + base
}

export function bookmarkletCode(address: string = appAddress()): string {
  const target = `${address}/save`
  return (
    'javascript:(function(){' +
    `var b=${JSON.stringify(target)}+'?url='+encodeURIComponent(location.href)+'&title='+encodeURIComponent(document.title),w=null;` +
    "try{w=window.open(b+'&via=popup','nexmark','popup,width=460,height=700')}catch(e){}" +
    "if(!w){try{w=window.open(b+'&via=tab','_blank')}catch(e){}}" +
    "if(!w){location.href=b+'&via=here'}" +
    '})();'
  )
}
