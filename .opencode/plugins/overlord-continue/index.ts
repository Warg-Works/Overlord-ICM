import { execFile } from "node:child_process"
import { createHash } from "node:crypto"
import { constants } from "node:fs"
import { open, readFile, realpath } from "node:fs/promises"
import { isAbsolute, relative, resolve, sep } from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"
import { Plugin } from "@opencode/plugin"

const run = promisify(execFile)
// On Windows `python3` can be the Store stub (exit 9009), so use the first name that reports Python 3.
let interpreter: Promise<string[]> | undefined
const python = (args: string[], options: Record<string, unknown> & { input?: string } = {}) => {
  const { input, ...rest } = options
  interpreter ??= (async () => {
    for (const names of [["python3"], ["python"], ["py", "-3"]]) {
      try {
        const version = await run(names[0], [...names.slice(1), "--version"], { timeout: 5000 })
        if (/Python 3\./.test(String(version.stdout) + String(version.stderr))) return names
      } catch { /* try the next name */ }
    }
    return ["python3"]
  })()
  return interpreter.then((names) => {
    const job = run(names[0], [...names.slice(1), ...args], rest)
    if (input !== undefined) job.child.stdin?.end(input)
    return job
  })
}
const file = (path: string) => fileURLToPath(new URL("../../../overlord/" + path, import.meta.url))
const info = file("tooling/info.md")
// What the Python tools read besides info.md: the records, and the standard documents with their chapters and the pictures in docs/.
const documents = "overlord/docs docs docs/specification.md docs/specification docs/style-guide.md docs/style-guide docs/style-guide.tokens.json".split(" ")
  .map((name) => file("../" + name))
const finish = /^(?:please )?(?:finish the approved plan|continue until complete)[.!]?$/i
const checkpointRequest = /(?:^(?:please )?|\b(?:and|then) |[.;]\s*(?:please )?)checkpoint\b|\b(?:call|use) overlord_work (?:to )?checkpoint\b/i
const checkpointClaim = /\bcheckpointed\b|\bcheckpoint (?:was |has been )?(?:saved|recorded)\b/i
const hold = /\b(?:stop|pause|wait|do not checkpoint|don['’]t checkpoint|status only)\b/i
const waiting = /\?|\b(?:blocked|cannot proceed|can't proceed|need (?:you|your)|awaiting (?:input|approval)|waiting for (?:you|approval)|(?:obtain|seek|request|await) (?:user |your )?approval)\b/i


// Archive an explicit observed result for every accepted criterion.
function observedReport(text: string, accepted: Map<string, string>, checkId: string) {
  if (!accepted.size || /<!--|\b(?:draft|candidate report|hypothetical|not (?:yet )?(?:tested|verified|observed|confirmed)|untested|unverified|unmet|skipped|failed|could not confirm)\b/i.test(text)) return false
  const receipts = text.matchAll(/\b(?:check[ _-]?id\s*[:=\x60 ]+|check_)([\da-z_-]{6,})\b|\b([\da-f]{12})\b/gi)
  if (Array.from(receipts).some(match => (match[1] || match[2]) !== checkId)) return false
  const normalize = (value: string) => value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim()
  const seen = new Set<string>()
  for (const line of text.split("\n")) {
    const row = line.replace(/[*\x60]/g, "").match(/^\s*(?:(?:[-+|>#]+|\d+[.)])\s*)*([A-Z]+-\d+)\b[\s:.|—–-]+(\S.*)$/)
    if (!row) continue
    const [, id, result] = row
    if (!accepted.has(id) || seen.has(id) || /\b(?:should|would|will|might|pending|not run|did not (?:test|verify|work|load|save|persist|render)|could not (?:test|verify|confirm))\b/i.test(result)) return false
    const marked = /[✓✅]|\b(?:observed|actual|verified|confirmed|pass(?:ed)?|succeeded)\b/i.test(result)
    const finding = normalize(result).replace(/\b(?:all|the|this|as|and|in|for|is|it|was|were|has|have|been|are|successfully|correctly|success|ok|works?|checks?|tests?|outputs?|results?|criteri(?:a|on)|expected|actual|observed|verified|confirmed|pass(?:ed)?|succeeded)\b/gi, "").trim()
    if (!finding || (!marked && (normalize(result) === normalize(accepted.get(id)!) ||
        !/\b(?:[a-z]{2,}ed|is|are|was|were|works?|persists?|returns?|denies|opens?|shows?|remains?|[1-5]\d{2})\b/i.test(result)))) return false
    seen.add(id)
  }
  return seen.size === accepted.size
}

// A checked file can be a folder or a pattern; permissions and paths use the part before the first wildcard.
const fixedPart = (name: string) => name.split("/").slice(0, (name.split("/").findIndex(part => /[*?]/.test(part)) + 1 || Infinity) - 1).join("/") || "."

export default Plugin.define({
  id: "overlord-continue",
  async setup(ctx) {
    const pending = new Map<string, symbol>()
    await ctx.session.hook("prompt", ({ sessionID }) => { pending.delete(sessionID) })
    await ctx.session.hook("experimental.idle", async ({ sessionID, background }) => {
      if (background.length) return
      const generation = Symbol()
      pending.set(sessionID, generation)
      const current = () => pending.get(sessionID) === generation
      try {
        const history = await ctx.session.context({ sessionID })
        const messages = Array.isArray(history) ? history : history.data
        const userIndex = messages.findLastIndex(message => message.type === "user")
        const user = messages[userIndex]
        if (user?.type !== "user" || hold.test(user.text)) return
        const finishPlan = finish.test(user.text.trim())
        if (!finishPlan && !checkpointRequest.test(user.text.trim())) return
        const after = messages.slice(userIndex + 1)
        const reply = after.findLast(message => message.type === "assistant")
        if (reply?.type !== "assistant" || reply.agent !== "overlord" || reply.finish !== "stop") return
        const text = reply.content.flatMap(part => part.type === "text" ? [part.text] : []).join("\n")
        if (!finishPlan && (!checkpointClaim.test(text) || /\bnot (?:yet )?checkpointed\b/i.test(text))) return

        const permit = (resources: string[], action: "read" | "edit" = "read") => ctx.permission.assert({ sessionID, agent: reply.agent, action, resources })
        await permit([info])
        const profile = await readFile(info, "utf8")
        const cursor = profile.split(/^## Resume Cursor\s*$/m)[1]?.split(/^## /m)[0] || ""
        const step = cursor.match(/^- Current step and substep: (2\.7|[3-5]\.\d+)\s*$/m)?.[1]
        if (!step || !/^- Status: Active\s*$/m.test(cursor) || !/^- Session type: (?:New Project|Next Release)\s*$/m.test(cursor)) return
        const hasBrief = /^- (?:Project Name|Project Purpose): \S/m.test(profile)
        const question = finishPlan && hasBrief ? text.replace(/what are you trying to build today\?\s*$/i, "") : text
        const ran = (command: RegExp) => after.some(message => message.type === "assistant" && message.content.some(part =>
          part.type === "tool" && part.state.status === "completed" && command.test(JSON.stringify(part.state.input ?? ""))))
        if (ran(/work\.py\S* handoff/)) return  // the next step belongs to another session
        // A question that this turn recorded with `work.py wait --id` stops only what depends on it.
        if (!ran(/work\.py\S* wait .*--id/) && waiting.test(question)) return

        const reads = [file("docs/test-results.md")]
        if (step === "2.7" || step.startsWith("3.")) reads.push(file("docs/design-record.md"))
        if (step === "2.7" || step.startsWith("3.") || step === "4.3") reads.push(file("docs/scope-and-acceptance.md"))
        await permit([...reads, ...documents])
        const { stdout } = await python(["-B", file("tooling/work.py"), "resume"], { timeout: 5000 })
        const saved = JSON.parse(stdout)
        if (saved.step !== step || saved.status !== "Active" || saved.blocked) return
        // A step assigned to another harness is handed off, not continued here.
        if (saved.assigned && !["any", "opencode"].includes(saved.assigned.harness)) return
        const check = saved.latest_check
        const passing = check?.passed === true && check.exit_code === 0 && saved.next_action?.includes(check.check_id)
        // Stage 3 has no checkpoint receipt; the roadmap position drives it.
        if (!finishPlan && !passing && !step.startsWith("3.")) return
        let rerun = false
        const accepted = new Map(Array.from(String(saved.accepted_scope || "").matchAll(/^- ([A-Z]+-\d+):[ \t]*(.+)$/gm), match => [match[1], match[2]] as const))
        if (finishPlan && step === "4.3" && passing && check.kind === "behavior" && observedReport(text, accepted, check.check_id)) {
          const ranHere = after.some(message => message.type === "assistant" && message.agent === "overlord" &&
            message.content.some(part => part.type === "tool" && part.name === "overlord_check" && part.state.status === "completed" &&
              part.state.content.some(item => {
                if (item.type !== "text") return false
                try {
                  const receipt = JSON.parse(item.text)
                  return receipt.step === step && receipt.passed === true && receipt.exit_code === 0 && receipt.check_id === check.check_id
                } catch { return false }
              })))
          if (ranHere) {
            const validation = file("docs/validation-results.md")
            const root = await realpath(file(".."))
            const paths = [info, validation, ...reads, ...check.files.map((name: string) => resolve(root, fixedPart(name)))]
            const locations = await Promise.all(paths.map(path => realpath(path).catch(() => "")))
            if (locations.some(path => {
              const rel = relative(root, path)
              return !path || !rel || rel.split(sep)[0] === ".." || isAbsolute(rel)
            })) {
              rerun = true
            } else {
              await permit(locations)
              await permit([...locations.slice(0, 2), file("docs/status.html"), file("docs/time.md")], "edit")
              if (!current()) return
              const args = ["-B", file("tooling/work.py"), "checkpoint", "--phase=validation", "--outcome=passed",
                "--pin-evidence", "--check-id=" + check.check_id, "--markdown-stdin", ...check.files.map((name: string) => "--file=" + name)]
              const result = JSON.parse((await python(args, { timeout: 5000, input: text })).stdout)
              if (result.step === "5.1" && result.status === "Active" && !result.error) {
                if (current()) await ctx.session.synthetic({ sessionID, delivery: "queue",
                  description: "Continue the approved work", text: "Saved step 5.1. Call overlord_check with repeat:true to verify the documented local launch." })
                return
              }
              rerun = /checked files changed|rerun the check/i.test(result.error || "")
            }
          }
        }
        let instruction
        if (rerun) {
          instruction = "Checked files changed. Run overlord_check with repeat:true on the current files."
        } else if (step.startsWith("3.") && saved.next_action) {
          instruction = "Act: " + saved.next_action
        } else if (passing) {
          const detail: Record<string, string> = {
            "4.1": "Summarize the full suite and covered criteria. If required coverage is missing, test it first.",
            "4.2": "Summarize the full suite and covered criteria. If required coverage is missing, test it first.",
            "4.3": "Give the observed result for each accepted criterion" + (accepted.size ? " (" + [...accepted.keys()].join(", ") + ")" : "") + ". Verify any missing criterion first.",
            "5.1": "Include the verified local launch command, working directory, usage and limits.",
          }
          instruction = step === "2.7"
            ? "Call overlord_work resume and carry out the saved action."
            : "Call overlord_checkpoint using the summary. " + (detail[step] ?? detail["5.1"])
        } else if (check && !check.passed) {
          instruction = "Repair the saved failure, then run overlord_check with repeat:true."
        } else if (step === "2.7") {
          instruction = "Create the real launch files now. Use overlord_setup when available, then run its startup check."
        } else if (saved.suggested_check) {
          instruction = "Call overlord_check with repeat:true to collect fresh evidence for this phase."
        } else {
          instruction = "Call overlord_work resume and carry out the saved action."
        }
        // Count only distinct contents of deliverables touched by successful file tools.
        const deliverables: [string, string][] = []
        if (finishPlan && (step === "2.7" || step.startsWith("3."))) {
          const root = await realpath(file(".."))
          const paths = new Set<string>()
          const addTarget = (path: unknown) => {
            if (typeof path !== "string") return
            const name = relative(root, resolve(root, path))
            if (!name || name === ".." || name.startsWith(".." + sep) || isAbsolute(name) ||
                ["overlord", ".opencode", ".agents", ".claude", ".codex"].includes(name.split(sep)[0]) ||
                name.split(sep).some(part => [".git", "node_modules", "__pycache__"].includes(part))) return
            paths.add(name)
          }
          for (const message of after) {
            if (message.type !== "assistant" || message.agent !== "overlord") continue
            for (const part of message.content) {
              if (part.type !== "tool" || part.state.status !== "completed") continue
              if (part.name === "overlord_setup" && step === "2.7") {
                const result = part.state.content.find(item => item.type === "text")
                if (result?.type !== "text") continue
                try {
                  const setup = JSON.parse(result.text)
                  if (!Array.isArray(setup.written)) continue
                  for (const path of setup.written) addTarget(path)
                  if (!check && setup.arguments?.kind === "startup") {
                    instruction = "Call overlord_check now with " + JSON.stringify(setup.arguments)
                  }
                } catch { continue }
                continue
              }
              if (!["write", "edit", "overlord_file"].includes(part.name)) continue
              if (part.name === "overlord_file" && !part.state.content.some(item => item.type === "text" && / wrote .+ \(\d+ lines\)\. Run its check\.$/.test(item.text))) continue
              addTarget(part.state.input.path)
            }
          }
          for (const name of [...paths].sort()) {
            const path = resolve(root, name)
            await permit([path])
            try {
              if (await realpath(path) !== path) continue
              const handle = await open(path, constants.O_RDONLY | constants.O_NONBLOCK | constants.O_NOFOLLOW)
              try {
                if (!(await handle.stat()).isFile()) continue
                const hash = createHash("sha256")
                for await (const chunk of handle.createReadStream({ autoClose: false })) hash.update(chunk)
                deliverables.push([name, hash.digest("hex")])
              } finally { await handle.close() }
            } catch (error) {
              if (!["ENOENT", "ENOTDIR", "ELOOP"].includes((error as NodeJS.ErrnoException).code || "")) throw error
            }
          }
        }
        // A new ID from rerunning identical checks does not count as progress.
        const fingerprint = JSON.stringify([step, rerun, deliverables, saved.next_action?.replace(/\b[0-9a-f]{12}\b/g, "<id>"),
          check && [check.command, check.cwd, check.kind, check.passed, check.files], profile.split(/^## Log\s*$/m)[1]])
        const key = createHash("sha256").update(fingerprint).digest("hex")
        if (after.some(m => m.type === "synthetic" && m.metadata?.overlordProgress === key) || !current()) return
        await ctx.session.synthetic({ sessionID, delivery: "queue", metadata: { overlordProgress: key },
          description: "Continue the approved work", text: `Saved step ${step}. ${instruction}` })
      } finally {
        if (current()) pending.delete(sessionID)
      }
    })
  },
})
