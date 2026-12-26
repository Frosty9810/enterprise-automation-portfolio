// Hand-authored vectors on three axes: billing, fulfillment, and account access.
const documents = [
  { id: 'refund-policy', vector: [1, 0.2, 0] },
  { id: 'shipping-status', vector: [0.1, 1, 0] },
  { id: 'password-reset', vector: [0, 0, 1] },
];

const positionals = process.argv.slice(2);
const query = positionals.length ? positionals.map(Number) : [0.9, 0.1, 0];
const magnitude = Math.hypot(...query);
if (query.length !== 3 || !Number.isFinite(magnitude) || magnitude === 0) {
  console.error('Supply three finite numbers forming a nonzero vector.');
  process.exit(2);
}

const unitQuery = query.map(value => value / magnitude);
const hits = documents.map(({ id, vector }) => {
  const norm = Math.hypot(...vector);
  const score = vector.reduce((sum, value, axis) => sum + unitQuery[axis] * value / norm, 0);
  return { id, score };
});
console.log(JSON.stringify(hits.sort((a, b) => b.score - a.score).slice(0, 2), null, 2));
