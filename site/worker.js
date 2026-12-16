// Cloudflare Worker stub for prismhz.dev — implement per site/SITE_BRIEF.md
export default {
  async fetch(request, env) {
    return env.ASSETS.fetch(request);
  },
};
