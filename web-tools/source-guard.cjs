// Parse only. Never build a program, resolve modules, or evaluate project JavaScript.
const fs = require('node:fs');
const acorn = require('acorn');
const filename = process.argv[2];
const comments = [];
let source;
try {
  source = acorn.parse(fs.readFileSync(filename, 'utf8'), {ecmaVersion: 'latest', sourceType: 'module', onComment: comments});
} catch (error) {
  console.error(String(error));
  process.exit(1);
}
const failures = new Set();
for (const comment of comments) {
  const decoded = comment.value.replace(/\\u(?:\{([0-9a-f]+)\}|([0-9a-f]{4}))/gi, (match, wide, narrow) => {
    const point = Number.parseInt(wide || narrow, 16);
    return point <= 0x10ffff ? String.fromCodePoint(point) : match;
  });
  if (/<reference\b|<amd-dependency\b|\bimport\s*\(|@import\b/.test(decoded)) failures.add('Compiler file references are forbidden.');
}
function visit(node) {
  if (node.type === 'ImportDeclaration' || node.type === 'ImportExpression' ||
      ((node.type === 'ExportNamedDeclaration' || node.type === 'ExportAllDeclaration') && node.source)) {
    failures.add('Module dependencies are forbidden in self-contained project JavaScript.');
  }
  if (node.type === 'CallExpression' && node.callee.type === 'Identifier' && node.callee.name === 'require') {
    failures.add('Dynamic imports and require calls are forbidden, including escaped identifiers.');
  }
  for (const value of Object.values(node)) {
    if (Array.isArray(value)) {
      for (const child of value) if (child && typeof child.type === 'string') visit(child);
    } else if (value && typeof value.type === 'string') visit(value);
  }
}
visit(source);
for (const failure of failures) console.error(failure);
process.exit(failures.size ? 1 : 0);
