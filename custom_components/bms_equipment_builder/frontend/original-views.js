// Reuse the local operator drawing as a static reference. Never copy source card
// actions, functions, entity bindings or arbitrary HTML into a generated dashboard.
export function originalDrawings(view) {
  const images = new Set();
  function visit(card) {
    if (!card || typeof card !== "object") return;
    const image = card.type === "custom:floorplan-card" ? card.config?.image : undefined;
    if (typeof image === "string" && /^\/local\/[\w/-]+\.svg(?:\?[\w=&.-]+)?$/i.test(image)) {
      images.add(image);
    }
    for (const key of ["cards", "sections"]) {
      if (Array.isArray(card[key])) card[key].forEach(visit);
    }
    if (card.card) visit(card.card);
  }
  visit(view);
  return [...images].map(image => ({
    type: "picture", image, alt_text: "Original site drawing · static reference",
    tap_action: {action:"none"}, hold_action:{action:"none"}, double_tap_action:{action:"none"}
  }));
}

export async function attachOriginalDrawings(preview, records, readConfig) {
  const paths = new Map();
  const cache = new Map();
  for (const record of records) {
    const match = /^\/([\w-]+)\/([\w-]+)$/.exec(record.dashboard_url || "");
    if (!match) continue;
    const [, dashboard, viewPath] = match;
    if (!cache.has(dashboard)) {
      cache.set(dashboard, Promise.resolve().then(() => readConfig(dashboard)).catch(() => null));
    }
    const config = await cache.get(dashboard);
    const view = config?.views?.find((v,i) => v.path === viewPath || String(i) === viewPath);
    if (view) paths.set(record.dashboard_url, originalDrawings(view));
  }
  for (const view of preview.config.views) {
    const stack = view.cards?.[0];
    if (stack?.type !== "vertical-stack") continue;
    stack.cards = stack.cards.flatMap(card => {
      if (card.type !== "markdown") return [card];
      const match = /^\[Open original equipment view\]\((\/[\w/-]+)\)$/.exec(card.content);
      const images = match && paths.get(match[1]);
      if (!images?.length) return [card];
      return [{...card, content: card.content+" · Original drawing (static reference)"}, ...images];
    });
  }
  return preview;
}
