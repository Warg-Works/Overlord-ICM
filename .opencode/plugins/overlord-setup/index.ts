import { execFile } from "node:child_process"
import { lstat, readFile, realpath } from "node:fs/promises"
import { dirname, isAbsolute, relative, resolve, sep } from "node:path"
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
const root = await realpath(fileURLToPath(new URL("../../../", import.meta.url)))
const info = "overlord/tooling/info.md"
const references = ["overlord/docs/design-record.md"]
const journal = "overlord/docs/focus-plans/setup.json"
const task = "Set up only the smallest runnable entry point for the approved local launch. Defer all features and optional services."
const start = /^(?:please )?(?:finish the approved plan|continue until complete|approve (?:the )?design)[.!]?$/i

// New targets can have missing parents. Require every existing ancestor to resolve inside the real workspace.
async function local(name: string) {
  if (!name || isAbsolute(name) || name.includes("\\") || name.split("/").includes("..")) throw new Error("Use workspace-relative files.")
  const target = resolve(root, name)
  const rel = relative(root, target)
  if (!rel || isAbsolute(rel) || rel.split(sep)[0] === "..") throw new Error("Choose a file inside the workspace.")
  let path = target
  while (path !== root) {
    const stat = await lstat(path).catch((err: NodeJS.ErrnoException) => { if (err.code !== "ENOENT") throw err; return null })
    if (stat) {
      if (stat.isSymbolicLink() || await realpath(path) !== path || (path === target ? !stat.isFile() : !stat.isDirectory())) throw new Error("Use regular project files outside symlinks.")
      break
    }
    path = dirname(path)
  }
  return target
}

function active(profile: string) {
  const cursor = profile.split(/^## Resume Cursor\s*$/m)[1]?.split(/^#{1,6} /m)[0] || ""
  return /^- Current step and substep: 2\.7\s*$/m.test(cursor) && /^- Status: Active\s*$/m.test(cursor) &&
    /^- Session type: (?:New Project|Next Release)\s*$/m.test(cursor) && /^<!-- overlord:require-checks -->\s*$/m.test(profile)
}

export default Plugin.define({
  id: "overlord-setup",
  async setup(ctx) {
    const selected = new Map<string, string>()
    await ctx.session.hook("context", async request => {
      selected.delete(request.sessionID)
      if (request.agent === "overlord" && request.model.providerID === "ollama" && request.tools.overlord_setup) {
        const path = await local(info)
        await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [path] })
        if (active(await readFile(path, "utf8"))) {
          selected.set(request.sessionID, request.model.id)
          const history = await ctx.session.context({ sessionID: request.sessionID })
          const messages = Array.isArray(history) ? history : history.data
          const index = messages.findLastIndex(m => m.type === "user")
          const user = messages[index]
          if (user?.type !== "user" || !start.test(user.text.trim())) return
          const actions = messages.slice(index + 1).flatMap(m =>
            m.type === "assistant" && m.agent === "overlord" ? m.content.filter(p => p.type === "tool") : [])
          if (actions.every(p => p.name === "overlord_work" && ["approve_design", "resume"].includes(String(p.state.input?.action)))) {
            const skill = await local("overlord/2_architecture_and_planning/7_set_up_project/skills.md")
            await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [skill] })
            request.tools = { overlord_setup: request.tools.overlord_setup }
            request.system.push({ type: "text", text: (await readFile(skill, "utf8")) +
              "\nThe design is approved. Setup is pending. Call overlord_setup with {} now, before reporting progress." })
          }
          return
        }
      }
      delete request.tools.overlord_setup
    })
    await ctx.tool.transform(tools => tools.add({
      name: "overlord_setup",
      description: "Build the approved Step 2.7 entry point, manifest, launch notes and startup test with your local model. Then run the returned startup check.",
      options: { codemode: false },
      input: { type: "object", properties: {}, additionalProperties: false },
      execute: async (_input, context) => {
        const model = selected.get(context.sessionID)
        if (context.agent !== "overlord" || !model) return { content: "Setup requires Overlord using the active Ollama model at approved new-project Step 2.7." }
        const permit = (action: "read" | "edit", path: string) => ctx.permission.assert({
          sessionID: context.sessionID, agent: context.agent, source: { type: "tool", messageID: context.messageID, id: context.id },
          action, resources: [path], save: [path],
        })
        const profile = await local(info)
        await permit("read", profile)
        if (!active(await readFile(profile, "utf8"))) return { content: "Setup requires an approved new project at active Step 2.7." }
        for (const name of references) await permit("read", await local(name))
        const record = await local(journal)
        await permit("read", record)
        await permit("edit", record)
        const args = ["-B", resolve(root, "overlord/tooling/focus_plan.py"), "--setup", "--name=setup", "--task=" + task, ...references.map(ref => "--read=" + ref)]
        const options = { cwd: root, env: { ...process.env, OVERLORD_OLLAMA_MODEL: model }, signal: context.signal, timeout: 3600000 }
        const invoke = async (flag: string) => {
          try { return { stdout: (await python([...args, flag], options)).stdout } }
          catch (err) { return { error: (err as { stderr?: string }).stderr?.trim() || "Setup interrupted. Retry to resume the saved plan." } }
        }
        const preview = await invoke("--plan-only")
        if (preview.error || !preview.stdout) return { content: JSON.stringify({ error: preview.error }) }
        const plan = JSON.parse(preview.stdout) as { files: string[]; plan_id: string }
        for (const name of plan.files) {
          const path = await local(name)
          await permit("read", path)
          await permit("edit", path)
        }
        const built = await invoke("--pin-plan=" + plan.plan_id)
        if (built.error) return { content: JSON.stringify({ error: built.error }) }
        return { content: built.stdout!.trim().split("\n").at(-1)! }
      },
    }))
  },
})
