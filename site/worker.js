export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (["prismhz.com", "www.prismhz.com", "www.prismhz.dev"].includes(url.hostname)) {
      return Response.redirect("https://prismhz.dev" + url.pathname + url.search, 301);
    }
    if (url.pathname === "/api/health") {
      return Response.json({ ok: true, service: "prismhz.dev", zero_server_llm: true });
    }
    const asset = await env.ASSETS.fetch(request);
    const headers = new Headers(asset.headers);
    if (asset.status === 200) {
      if (url.pathname.endsWith(".md")) {
        headers.set("Content-Type", "text/markdown; charset=utf-8");
      } else if (url.pathname === "/llms.txt" || url.pathname === "/robots.txt") {
        headers.set("Content-Type", "text/plain; charset=utf-8");
      } else if (url.pathname === "/sitemap.xml") {
        headers.set("Content-Type", "application/xml; charset=utf-8");
      }
    }
    headers.set("X-Content-Type-Options", "nosniff");
    headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
    headers.set("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()");
    headers.set("X-Frame-Options", "DENY");
    headers.set("Content-Security-Policy", "default-src 'self'; script-src 'self' 'wasm-unsafe-eval' https://cdn.jsdelivr.net/pyodide/; connect-src 'self' https://cdn.jsdelivr.net/pyodide/; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'");
    return new Response(asset.body, { status: asset.status, statusText: asset.statusText, headers });
  }
};
