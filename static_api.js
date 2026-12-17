/* Local JSON adapter for the API calls made by index.html on GitHub Pages. */
(() => {
  const books = new Map();
  const getJson = async path => {
    const response = await fetch(new URL(path, document.baseURI), {cache: 'no-store'});
    if (!response.ok) throw Error(`Could not load ${path} (${response.status})`);
    return response.json();
  };
  const metaPromise = getJson('data/meta.json');
  let keywordIndexPromise;
  const keywordIndex = () => keywordIndexPromise ||= getJson('data/keywords.json');
  const indexPromise = getJson('data/index.json').then(verses => {
    const byNode = new Map(verses.map((entry, pos) => [entry.ref.node, {entry, pos}]));
    const byRef = new Map(verses.map(entry => [`${entry.ref.book}:${entry.ref.chapter}:${entry.ref.verse}`, entry]));
    return {verses, byNode, byRef};
  });
  const bookData = book => {
    if (!books.has(book)) books.set(book, getJson(`data/books/${book}.json`));
    return books.get(book);
  };
  const resolve = (query, index) => {
    if (query.has('node')) {
      const found = index.byNode.get(Number(query.get('node')));
      if (!found) throw Error('Unknown verse node');
      return found.entry;
    }
    const book = (query.get('book') || 'Matthew').replaceAll(' ', '_');
    const chapter = Number(query.get('chapter') || 3);
    const verse = Number(query.get('verse') || 3);
    const found = index.byRef.get(`${book}:${chapter}:${verse}`);
    if (!found) throw Error('Verse not found');
    return found;
  };
  const verse = async (query, index) => {
    const source = resolve(query, index);
    const span = Math.min(Math.max(Number(query.get('span') || 1), 1), 5);
    const start = index.byNode.get(source.ref.node).pos;
    const book = await bookData(source.ref.book);
    const entries = [];
    for (const summary of index.verses.slice(start, start + span)) {
      if (summary.ref.book !== source.ref.book) break;
      entries.push({
        ref: summary.ref, tokens: book[summary.ref.node].tokens, greek: summary.greek,
        keywords: book[summary.ref.node].keywords || [], clusterTerms: book[summary.ref.node].clusterTerms || [],
        english: {edition: 'BSB', text: summary.bsb, error: summary.bsb ? null : 'No BSB text for this verse'}
      });
    }
    return {ref: source.ref, entries,
      previous: start ? index.verses[start - 1].ref : null,
      next: start + 1 < index.verses.length ? index.verses[start + 1].ref : null};
  };
  const keywordLinks = async (query, index) => {
    const source = resolve(query, index);
    const lemma = query.get('lemma') || '';
    const book = await bookData(source.ref.book);
    const sourceKeywords = new Set(book[source.ref.node].keywords || []);
    if (!sourceKeywords.has(lemma)) throw Error('This lemma is not a keyword in the selected verse');
    const inverted = await keywordIndex();
    const candidates = (inverted[lemma] || []).filter(node => node !== source.ref.node);
    const sharedCount = new Map(candidates.map(node => [node, 0]));
    for (const word of sourceKeywords) {
      for (const node of inverted[word] || []) {
        if (sharedCount.has(node)) sharedCount.set(node, sharedCount.get(node) + 1);
      }
    }
    candidates.sort((a, b) => sharedCount.get(b) - sharedCount.get(a) || index.byNode.get(a).pos - index.byNode.get(b).pos);
    const offset = Math.min(Math.max(Number(query.get('offset') || 0), 0), index.verses.length);
    const limit = Math.min(Math.max(Number(query.get('limit') || 24), 1), 100);
    const results = candidates.slice(offset, offset + limit).map(node => {
      const target = index.byNode.get(node).entry;
      return {ref: target.ref, greek: target.greek, bsb: target.bsb,
        sharedKeywords: [...sourceKeywords].filter(word => (inverted[word] || []).includes(node)).sort()};
    });
    return {lemma, total: candidates.length, offset, results};
  };
  const related = async (query, index, meta) => {
    const source = resolve(query, index);
    const selected = (query.get('features') || 'simlex').split(',').filter(name => meta.verseFeatures.some(feature => feature.name === name));
    if (!selected.length) throw Error('Select at least one available verse feature');
    const mode = query.get('mode') || 'any';
    if (!['any', 'all'].includes(mode)) throw Error('Mode must be any or all');
    const weights = Object.fromEntries((query.get('weights') || '').split(',').filter(Boolean).map(item => {
      const [name, raw] = item.split(':');
      return [name, Math.min(Math.max(Number(raw), 0), 5)];
    }));
    const totalWeight = selected.reduce((sum, name) => sum + (weights[name] ?? 1), 0);
    if (totalWeight <= 0) throw Error('At least one weight must be above zero');
    const book = await bookData(source.ref.book);
    const edges = book[source.ref.node].edges;
    const maxima = {};
    const values = new Map();
    for (const name of selected) {
      const links = edges[name] || {};
      maxima[name] = Math.max(0, ...Object.values(links));
      for (const [node, raw] of Object.entries(links)) {
        const key = Number(node);
        if (!values.has(key)) values.set(key, {});
        values.get(key)[name] = raw;
      }
    }
    const overlaps = new Map();
    const scores = new Map();
    for (const [node, rawValues] of values) {
      const target = index.byNode.get(node);
      if (!target) continue;
      const score = selected.reduce((sum, name) => sum + (weights[name] ?? 1) * (maxima[name] ? (rawValues[name] || 0) / maxima[name] : 0), 0) / totalWeight;
      scores.set(node, score);
      const features = selected.filter(name => Object.hasOwn(rawValues, name));
      const key = features.join('|');
      if (!overlaps.has(key)) overlaps.set(key, {features, count: 0, sample: null, span: 1, score: -1, scoreSum: 0, position: Infinity});
      const group = overlaps.get(key);
      group.count++;
      group.scoreSum += score;
      if (score > group.score || (score === group.score && target.pos < group.position)) {
        group.sample = target.entry.ref;
        group.span = Object.hasOwn(rawValues, 'simwindow') ? 5 : 1;
        group.score = score;
        group.position = target.pos;
      }
    }
    const results = [];
    for (const [node, rawValues] of values) {
      if (mode === 'all' && Object.keys(rawValues).length !== selected.length) continue;
      const target = index.byNode.get(node);
      if (!target) continue;
      results.push({ref: target.entry.ref, greek: target.entry.greek, bsb: target.entry.bsb,
        score: Number(scores.get(node).toFixed(4)), values: rawValues, position: target.pos});
    }
    results.sort((a, b) => b.score - a.score || Object.keys(b.values).length - Object.keys(a.values).length || a.position - b.position);
    const limit = Math.min(Math.max(Number(query.get('limit') || 20), 1), 100);
    const groups = [...overlaps.values()].map(({features, count, sample, span, scoreSum}) =>
      ({features, count, sample, span, avgBlend: Number((scoreSum / count).toFixed(4))}))
      .sort((a, b) => b.count - a.count || a.features.join('|').localeCompare(b.features.join('|')));
    return {total: results.length, results: results.slice(0, limit), maxima, selected, mode,
      overlaps: groups, unionTotal: [...overlaps.values()].reduce((sum, group) => sum + group.count, 0)};
  };
  window.staticApi = async path => {
    const url = new URL(path, location.href);
    const query = url.searchParams;
    if (url.pathname === '/api/meta') return metaPromise;
    const index = await indexPromise;
    if (url.pathname === '/api/verse') return verse(query, index);
    if (url.pathname === '/api/keywords') return keywordLinks(query, index);
    const meta = await metaPromise;
    if (url.pathname === '/api/related') return related(query, index, meta);
    if (url.pathname === '/api/books') return {links: meta.bookLinksByBook[query.get('book') || 'Matthew'] || []};
    throw Error('Unknown API request');
  };
})();
