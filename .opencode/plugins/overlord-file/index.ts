import { execFile } from "node:child_process"
import { readFile } from "node:fs/promises"
import { isAbsolute, resolve } from "node:path"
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
const root = fileURLToPath(new URL("../../../", import.meta.url))
const writer = resolve(root, "overlord/tooling/focus.py")
const info = resolve(root, "overlord/tooling/info.md")

export default Plugin.define({
  id: "overlord-file",
  async setup(ctx) {
    const selected = new Map<string, string>()
    await ctx.session.hook("context", request => {
      if (request.agent === "overlord" && request.model.providerID === "ollama") {
        selected.set(request.sessionID, request.model.id)
      } else {
        selected.delete(request.sessionID)
        delete request.tools.overlord_file
      }
    })
    await ctx.tool.transform(tools => {
      tools.add({
        name: "overlord_file",
        description: "Write or repair one complete project file with your active local Ollama model. Provide its task and related source paths, then test it.",
        options: { codemode: false },
        input: {
          type: "object",
          properties: {
            path: { type: "string", description: "Workspace-relative deliverable file to create or repair." },
            task: { type: "string", description: "Required behavior or repair, with the relevant failure if any." },
            lines: { type: "string", description: "Only to replace existing lines you just read. Omit for a new file or behavior." },
            function_name: { type: "string", description: "For a focused repair, one existing top-level Python function to replace." },
            references: { type: "array", items: { type: "string" }, description: "Workspace-relative interfaces and dependency manifest needed for this file." },
          },
          required: ["path", "task"],
          additionalProperties: false,
        },
        execute: async (input, context) => {
          const model = selected.get(context.sessionID)
          if (context.agent !== "overlord" || !model) return { content: "This writer requires an active local Ollama session." }
          const { path, task, function_name, lines, references = [] } = input as { path: string; task: string; function_name?: string; lines?: string; references?: string[] }
          for (const name of [path, ...references]) {
            if (!name || isAbsolute(name) || name.includes("\\") || name.split("/").includes("..")) {
              return { content: "Supply workspace-relative file paths." }
            }
          }
          const permit = (action: "read" | "edit", file: string) => ctx.permission.assert({
            sessionID: context.sessionID, agent: context.agent,
            source: { type: "tool", messageID: context.messageID, id: context.id },
            action, resources: [file], save: [file],
          })
          await permit("read", info)
          const cursor = await readFile(info, "utf8")
          if (!/^- Current step and substep: [5-8]\./m.test(cursor) || !/^- Status: Active$/m.test(cursor)) {
            return { content: "The writer is available during active Implementation through Handoff." }
          }
          const reads = new Set(references)
          const approvedBuild = /^- Current step and substep: 5\.2$/m.test(cursor) &&
            /^- Session type: (?:New Project|Next Release)$/m.test(cursor) && /^<!-- overlord:require-checks -->$/m.test(cursor)
          if (approvedBuild) reads.add("overlord/docs/design-record.md")
          for (const name of new Set([path, ...reads])) await permit("read", resolve(root, name))
          await permit("edit", resolve(root, path))
          try {
            const args = [writer, path, task, ...[...reads].flatMap(ref => ["--read", ref])]
            if (function_name) args.push("--function", function_name)
            if (lines) args.push("--lines", lines)
            const result = await python(args, { cwd: root, env: { ...process.env, OVERLORD_OLLAMA_MODEL: model },
              signal: context.signal, timeout: 1450000 })
            return { content: result.stdout.trim() }
          } catch (err) {
            return { content: JSON.stringify({ error: (err as { stderr?: string }).stderr?.trim() || "File generation interrupted. Read the file before retrying." }) }
          }
        },
      })
    })
  },
})
