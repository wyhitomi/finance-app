#!/usr/bin/env node
// Fails (exit 1) when:
//  - a key used in src/ (t('...') or i18nKey="...") is missing from pt-BR;
//  - a non-default catalog (en) has keys that pt-BR lacks (pt-BR is the source of truth);
// (Backend error messages are localized by the API itself; see backend/tests/unit/test_i18n.py.)
// Missing en keys are only reported: the English catalog may be partial.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'

const root = new URL('..', import.meta.url).pathname
const localesDir = join(root, 'src/locales')
const DEFAULT = 'pt-BR'

function flatten(obj, prefix = '') {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === 'object' ? flatten(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  )
}

function loadCatalog(locale) {
  const dir = join(localesDir, locale)
  const keys = new Set()
  for (const file of readdirSync(dir).filter((f) => f.endsWith('.json'))) {
    const ns = file.replace(/\.json$/, '')
    for (const key of flatten(JSON.parse(readFileSync(join(dir, file), 'utf8')))) {
      keys.add(ns === 'common' ? key : `${ns}:${key}`)
    }
  }
  return keys
}

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return walk(path)
    return /\.(ts|tsx)$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : []
  })
}

const used = new Map()
const patterns = [/\bt\(\s*['"`]([\w.:-]+)['"`]/g, /i18nKey=["']([\w.:-]+)["']/g]
for (const file of walk(join(root, 'src'))) {
  const source = readFileSync(file, 'utf8')
  for (const re of patterns) {
    for (const match of source.matchAll(re)) {
      used.set(match[1], relative(root, file))
    }
  }
}

const base = loadCatalog(DEFAULT)
const problems = []
for (const [key, file] of used) {
  if (!base.has(key)) problems.push(`missing in ${DEFAULT}: "${key}" (used in ${file})`)
}
for (const locale of readdirSync(localesDir).filter(
  (l) => l !== DEFAULT && statSync(join(localesDir, l)).isDirectory(),
)) {
  const keys = loadCatalog(locale)
  for (const key of keys) {
    if (!base.has(key)) problems.push(`${locale} has "${key}", which ${DEFAULT} lacks`)
  }
  const missing = [...base].filter((k) => !keys.has(k))
  if (missing.length) {
    console.log(`note: ${locale} is missing ${missing.length} of ${base.size} keys (allowed)`)
  }
}

if (problems.length) {
  console.error(problems.map((p) => `✖ ${p}`).join('\n'))
  process.exit(1)
}
console.log(`i18n OK: ${used.size} keys used, ${base.size} keys in ${DEFAULT}`)
