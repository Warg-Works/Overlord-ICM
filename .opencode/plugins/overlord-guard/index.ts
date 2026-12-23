import { execFile } from "node:child_process"
import { isAbsolute, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"
import { Plugin } from "@opencode/plugin"

const run = promisify(execFile)
// On Windows `python3` can be the Store stub (exit 9009), so use the first name that reports Python 3.
let interpreter: Promise<string[]> | undefined
const python = (args: string[]) => {
  interpreter ??= (async () => {
    for (const names of [["python3"], ["python"], ["py", "-3"]]) {
      try {
        const version = await run(names[0], [...names.slice(1), "--version"], { timeout: 5000 })
        if (/Python 3\./.test(String(version.stdout) + String(version.stderr))) return names
      } catch { /* try the next name */ }
    }
    return ["python3"]
  })()
  return interpreter.then((names) => run(names[0], [...names.slice(1), ...args], { timeout: 20000 }))
}
const root = fileURLToPath(new URL("../../../", import.meta.url))
const guard = fileURLToPath(new URL("../../../overlord/tooling/guard.py", import.meta.url))

// Overlord's rules for file changes, held by OpenCode and not only asked of the agent: evidence only work.py writes,
// a task's test untouched while its code is built, a step done by the harness that owns it, nothing after a stop.
export default Plugin.define({
  id: "overlord-guard",
  async setup(ctx) {
    if (typeof ctx.permission.hook !== "function") return  // an OpenCode without permission hooks: the rules stay with the agent
    await ctx.permission.hook("evaluate", async (event) => {
      if (event.action !== "edit" || event.effect === "deny") return
      if (event.metadata?.writer === "work.py") return  // overlord-work asks for what work.py writes, and work.py holds the rules itself
      const named: string[] = event.resources ?? event.patterns ?? []
      const files = named.map((file) => isAbsolute(file) ? file : resolve(root, file))
      if (!files.length) return
      try {
        const { stdout } = await python([guard, "opencode", ...files])
        const { refused } = JSON.parse(String(stdout) || "{}")
        if (refused) {
          event.effect = "deny"
          event.message = "Overlord: " + refused
        }
      } catch { /* a broken record never blocks the user's own work */ }
    })
  },
})
