import { createHash } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import { supportDesk } from '../../demo-lab/flagship-decisions.mjs';

export const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

export function validatePassages(passages) {
  if (!Array.isArray(passages) || !passages.length || passages.length > 100) {
    throw new Error('Expected one to 100 passages for the F03 document contract');
  }
  const byId = new Map();
  for (const passage of passages) {
    for (const field of ['id', 'title', 'text', 'source', 'url', 'sha256']) {
      if (typeof passage[field] !== 'string' || !passage[field].trim()) {
        throw new Error(`Missing passage ${field}`);
      }
    }
    if (byId.has(passage.id)) throw new Error(`Duplicate passage: ${passage.id}`);
    if (sha256(passage.text) !== passage.sha256) throw new Error(`Passage digest mismatch: ${passage.id}`);
    byId.set(passage.id, passage);
  }
  return byId;
}

export function validateLabels(labels, passages, seenIds = new Set()) {
  if (!Array.isArray(labels) || !labels.length) throw new Error('Expected a nonempty question set');
  const seenQuestions = new Set();
  const ids = new Set(seenIds);
  for (const label of labels) {
    if (typeof label.id !== 'string' || !label.id.trim() || typeof label.question !== 'string' || !label.question.trim()) {
      throw new Error('Each label needs an ID and question');
    }
    if (ids.has(label.id)) throw new Error(`Duplicate or overlapping question ID: ${label.id}`);
    const question = label.question.trim().toLowerCase();
    if (seenQuestions.has(question)) throw new Error(`Duplicate question: ${label.id}`);
    if (typeof label.answerable !== 'boolean' || !Array.isArray(label.gold_ids) ||
        label.answerable !== (label.gold_ids.length > 0) ||
        new Set(label.gold_ids).size !== label.gold_ids.length) {
      throw new Error(`Invalid gold labels: ${label.id}`);
    }
    for (const id of label.gold_ids) {
      if (!passages.has(id)) throw new Error(`Unknown gold passage: ${id}`);
    }
    ids.add(label.id);
    seenQuestions.add(question);
  }
  return ids;
}

function citation(passage) {
  return { id: passage.id, quote: passage.text, sha256: passage.sha256, url: passage.url };
}

export function f03Retriever(passages) {
  const byId = validatePassages(passages);
  const tenant = 'catalog';
  const documents = passages.map(p => ({
    id: p.id, tenant, approved: true, instructionLike: false,
    topics: [p.title.toLowerCase()], text: p.text,
  }));
  return question => {
    const result = supportDesk({ tenant, query: question, documents });
    if (result.externalActions !== 0) throw new Error('Unexpected external action');
    if (result.status === 'abstain') return { status: 'abstain', citation: null, ranked_ids: null };
    const [evidence] = result.citationEvidence;
    const passage = byId.get(evidence.id);
    if (!passage || result.citations.length !== 1 || result.citations[0] !== passage.id ||
        evidence.quote !== passage.text || evidence.sha256 !== sha256(JSON.stringify(evidence.quote))) {
      throw new Error('F03 returned inconsistent citation evidence');
    }
    return { status: 'answer', citation: { ...citation(passage), f03_evidence_sha256: evidence.sha256 }, ranked_ids: null };
  };
}

export class Bm25Index {
  constructor(passages) {
    this.byId = validatePassages(passages);
    this.db = new DatabaseSync(':memory:');
    try {
      this.db.exec("CREATE VIRTUAL TABLE docs USING fts5(id UNINDEXED, title, body, tokenize='unicode61')");
      const insert = this.db.prepare('INSERT INTO docs (id,title,body) VALUES (?,?,?)');
      for (const p of passages) insert.run(p.id, p.title, p.text);
      this.query = this.db.prepare(`
        SELECT id, -bm25(docs) AS relevance FROM docs WHERE docs MATCH ?
        ORDER BY relevance DESC, id COLLATE BINARY ASC LIMIT 3
      `);
    } catch (error) {
      this.close();
      throw new Error(`Cannot initialize SQLite FTS5: ${error.message}`, { cause: error });
    }
  }

  rank(question) {
    const tokens = [...new Set(question.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [])];
    if (!tokens.length) return [];
    const expression = tokens.map(token => '"' + token + '"').join(' OR ');
    return this.query.all(expression);
  }

  decide(ranked, threshold) {
    const top = ranked[0];
    const evidence = top && top.relevance >= threshold ? citation(this.byId.get(top.id)) : null;
    return { status: evidence ? 'answer' : 'abstain', citation: evidence, ranked_ids: ranked.map(row => row.id) };
  }

  close() { this.db.close(); }
}

function ratio(numerator, denominator) {
  return denominator ? numerator / denominator : null;
}

export function summarize(cases, method, byId) {
  let answerable = 0, unsupported = 0, answers = 0, top1 = 0, falseAnswers = 0, supported = 0, recallSum = 0;
  for (const row of cases) {
    const result = row.methods[method];
    const evidence = result.citation;
    const answered = result.status === 'answer';
    if (!['answer', 'abstain'].includes(result.status) || answered !== Boolean(evidence)) {
      throw new Error(`Invalid decision: ${row.id}`);
    }
    if (row.answerable) answerable++;
    else unsupported++;
    if (answered) {
      answers++;
      if (!row.answerable) falseAnswers++;
      const p = byId.get(evidence.id);
      if (!p || evidence.quote !== p.text || evidence.sha256 !== p.sha256 ||
          evidence.url !== p.url || (method === 'f03' && evidence.f03_evidence_sha256 !== sha256(JSON.stringify(p.text)))) {
        throw new Error(`Citation integrity failure: ${row.id}`);
      }
      if (row.gold_ids.includes(evidence.id)) {
        top1++;
        supported++;
      }
    }
    if (method === 'bm25') {
      if (!Array.isArray(result.ranked_ids) || result.ranked_ids.length > 3 ||
          new Set(result.ranked_ids).size !== result.ranked_ids.length ||
          result.ranked_ids.some(id => !byId.has(id)) ||
          (answered && result.ranked_ids[0] !== evidence.id)) {
        throw new Error(`Invalid BM25 candidate list: ${row.id}`);
      }
    }
    if (method === 'bm25' && row.answerable) {
      const retrieved = new Set(result.ranked_ids);
      recallSum += row.gold_ids.filter(id => retrieved.has(id)).length / row.gold_ids.length;
    }
  }
  return {
    answerable, unsupported, answers, top1_hits: top1, false_answers: falseAnswers, supported_citations: supported,
    first_citation_hit_rate: ratio(top1, answerable),
    unsupported_answer_rate: ratio(falseAnswers, unsupported),
    citation_precision: ratio(supported, answers),
    ...(method === 'bm25' ? { macro_recall_at_3: ratio(recallSum, answerable) } : {}),
  };
}

export function calibrate(index, labels, candidates) {
  const ordered = labels.map(label => ({ label, ranked: index.rank(label.question) }));
  const trials = candidates.map(threshold => {
    const cases = ordered.map(({ label, ranked }) => ({ ...label, methods: { bm25: index.decide(ranked, threshold) } }));
    const m = summarize(cases, 'bm25', index.byId);
    if (!m.answerable || !m.unsupported) throw new Error('Calibration needs both development classes');
    return { threshold, balanced_correctness: (m.supported_citations / m.answerable + 1 - m.false_answers / m.unsupported) / 2,
      false_answers: m.false_answers, supported_citations: m.supported_citations };
  });
  const [winner] = [...trials].sort((a, b) =>
    b.balanced_correctness - a.balanced_correctness || a.false_answers - b.false_answers || b.threshold - a.threshold);
  return { threshold: winner.threshold, trials };
}
