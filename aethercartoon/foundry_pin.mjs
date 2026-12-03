// Independent pin integrity check. JSON is data; no engine modules or imported code execute.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';

try {
  const bytes = readFileSync(0);
  if (bytes.length > 2000000) throw Error('definition exceeds 2 MB');
  const value = JSON.parse(new TextDecoder('utf-8', {fatal:true}).decode(bytes));
  let count = 0;
  function canonical(v, depth = 0) {
    if (++count > 20000 || depth > 32) throw Error('definition too complex');
    if (v === null || typeof v === 'boolean') return JSON.stringify(v);
    if (typeof v === 'number') {
      if (!Number.isFinite(v)) throw Error('non-finite number');
      return JSON.stringify(v);
    }
    if (typeof v === 'string') {
      if (v.length > 4096 || /[\u0000-\u001f\u007f\ud800-\udfff]/u.test(v)) throw Error('invalid string');
      return JSON.stringify(v);
    }
    if (Array.isArray(v)) {
      if (v.length > 512) throw Error('array too large');
      return '[' + v.map(x => canonical(x, depth + 1)).join(',') + ']';
    }
    if (typeof v !== 'object') throw Error('JSON data required');
    return '{' + Object.keys(v).sort().map(k => {
      if (['__proto__', 'prototype', 'constructor'].includes(k)) throw Error('unsafe key');
      return canonical(k, depth + 1) + ':' + canonical(v[k], depth + 1);
    }).join(',') + '}';
  }
  process.stdout.write(createHash('sha256').update(canonical(value)).digest('hex') + '\n');
} catch (error) {
  process.stderr.write(String(error.message) + '\n');
  process.exitCode = 2;
}
