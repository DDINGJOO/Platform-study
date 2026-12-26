// Codex supplies native agents between invocations. Replay the shared workflow
// with their saved responses. No model calls or edits happen during replay.
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { isDeepStrictEqual } from 'node:util'

const read = path => JSON.parse(readFileSync(path, 'utf8'))
const write = (path, data) => writeFileSync(path, JSON.stringify(data, null, 2) + '\n', { mode: 0o600 })

// Only the JSON Schema subset used by harness.js. Never coerce a missing
// check, a string boolean or an unknown severity into a passing response.
function validate(value, schema, path) {
  const fail = () => { throw new Error(`${path}: expected ${schema.enum?.join('|') || schema.type}`) }
  switch (schema.type) {
    case 'object':
      if (!value || typeof value !== 'object' || Array.isArray(value)) fail()
      for (const key of schema.required) {
        validate(value[key], schema.properties[key], `${path}.${key}`)
      }
      for (const key of Object.keys(value)) {
        if (!Object.hasOwn(schema.properties, key)) throw new Error(`${path}: unexpected ${key}`)
      }
      break
    case 'array':
      if (!Array.isArray(value) || value.length < schema.minItems || value.length > schema.maxItems) fail()
      value.forEach((item, i) => validate(item, schema.items, `${path}[${i}]`))
      break
    case 'integer':
      if (!Number.isInteger(value)) fail()
      break
    case 'string':
    case 'boolean':
      if (typeof value !== schema.type || (schema.enum && !schema.enum.includes(value))) fail()
      break
    default: throw new Error(`Unsupported schema at ${path}`)
  }
}

// Like dry-run.mjs, load only the repository's own Workflow script.
const source = readFileSync(new URL('../harness.js', import.meta.url), 'utf8')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const run = new AsyncFunction('agent', 'parallel', 'pipeline', 'log', 'phase', 'args',
  source.replace('export const meta', 'const meta'))
const parallel = tasks => Promise.all(tasks.map(task => task()))
const pipeline = (posts, fn) => Promise.all(posts.map(post => fn(post)))
const noop = () => {}

if (!process.argv[2]) throw new Error('Usage: node codex.mjs <runDir>')
const dir = realpathSync(process.argv[2])
const result = join(dir, 'result.json')
const saved = join(dir, 'codex-input.json')
const original = existsSync(saved) ? read(saved) : null
// Invalidate only reports belonging to this run, including on invalid input.
if (original?.runDir === dir) rmSync(result, { force: true })
else if (existsSync(result)) throw new Error('Existing result.json. Start a fresh run.')
const args = read(join(dir, 'args.json'))
if (args.runDir !== dir || !args.posts?.length || new Set(args.posts.map(p => p.id)).size !== args.posts.length ||
    new Set(args.posts.map(p => p.path)).size !== args.posts.length) {
  throw new Error('Register distinct post IDs and paths with harness.py init')
}
if (!original) write(saved, args)
else if (!isDeepStrictEqual(args, original)) throw new Error('Inputs changed. Start a fresh run.')
const pending = []
const results = await Promise.all(args.posts.map(async post => {
  // Stable opaque paths keep round numbers out of blind reviewers' prompts.
  let step = 0
  const agent = async (prompt, { label, schema }) => {
    const key = createHash('sha256').update(JSON.stringify([post.id, ++step])).digest('hex').slice(0, 20)
    const folder = join(dir, 'jobs', key)
    const request = join(folder, 'request.json')
    const response = join(folder, 'response.json')
    const job = { prompt, schema }
    if (!existsSync(request)) {
      if (existsSync(response)) throw new Error(`${label}: response without request. Start a fresh run.`)
      mkdirSync(folder, { recursive: true, mode: 0o700 })
      write(request, job)
    } else if (!isDeepStrictEqual(read(request), job)) {
      throw new Error(`${label}: request changed. Start a fresh run.`)
    }
    if (!existsSync(response)) {
      pending.push({ label, request, response })
      return null
    }
    const value = read(response)
    validate(value, schema, response)
    return value
  }
  const [report] = await run(agent, parallel, pipeline, noop, noop, { ...args, posts: [post] })
  return report
}))

if (!pending.length) write(result, results)
console.log(JSON.stringify({ pending, result: pending.length ? null : result }, null, 2))
