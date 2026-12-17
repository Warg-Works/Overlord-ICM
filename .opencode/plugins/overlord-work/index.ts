import { execFile } from "node:child_process"
import { dirname, isAbsolute, relative, resolve, sep } from "node:path"
import { lstat, readFile, realpath } from "node:fs/promises"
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
const script = resolve(root, "overlord/tooling/work.py")
const previewScript = resolve(dirname(script), "ui_preview.py")
const info = resolve(dirname(script), "info.md")
const defaults = resolve(dirname(script), "stack-defaults.json")
const checkConfig = resolve(root, "overlord/_config/checks.json")
const design = "design-record.md"
const scope = "scope-and-acceptance.md"
const architecture = "overlord/2_architecture_and_planning/2_high_level_architecture/skills.md"
const phaseDocs = {
  testing: "test-results.md",
  validation: "validation-results.md",
  handoff: "handoff.md",
} as const

// Checkpoint phases: 4.1/4.2 test, 4.3 validates, Stage 5 hands off. Stages 2 and 3 have none.
function phaseOf(step: unknown): keyof typeof phaseDocs | undefined {
  const text = String(step)
  return text === "4.3" ? "validation" : text.startsWith("4.") ? "testing" : text.startsWith("5.") ? "handoff" : undefined
}

const afterHandoffCheck = ["overlord/5_handoff_and_deployment/2_verify_target_environment/skills.md", "overlord/5_handoff_and_deployment/3_hand_over/skills.md"]

interface WorkInput {
  action: "resume" | "roadmap" | "propose_stack" | "save_design" | "approve_design" | "check" | "checkpoint" | "gate" | "map" | "compact" | "next_release"
  markdown?: string
  stack_needs?: string[]
  phase?: keyof typeof phaseDocs
  files?: string[]
  outcome?: "passed" | "failed"
  command?: string[]
  cwd?: string
  timeout_seconds?: number
  kind?: "startup" | "behavior"
  check_id?: string
  pin_evidence?: boolean
  id?: string
  signoff?: boolean
  reopen?: boolean
  verify?: boolean
  delegated?: boolean
  approved?: boolean
}

const designApproval = /^approve (?:the )?design[.!]?$/i
const moduleApproval = /^approve module(?: M\d+)?[.!]?$/i
const decisionApproval = /^approve decision(?: M\d+(?:\.\d+)*)?[.!]?$/i
const resultsApproval = /^approve (?:the )?results[.!]?$/i
const releaseApproval = /^approve (?:the )?release[.!]?$/i
// What the user says when Overlord should go on and sign modules off for them.
const delegation = /\b(?:without me|(?:don'?t|do not|no need to) wait|auto[- ]?approved?|keep going|going to bed)\b/i
const releaseDocs = ["requirements-and-scope.md", "validation-results.md", "handoff.md", design]
// A checked file can be a folder or a pattern; permissions and paths use the part before the first wildcard.
const fixedPart = (name: string) => name.split("/").slice(0, (name.split("/").findIndex(part => /[*?]/.test(part)) + 1 || Infinity) - 1).join("/") || "."

// Whether the user lets the agent approve a section by itself: the last cell of its row in assignments.md.
async function automatic(...keys: string[]) {  // later keys: its rows before v0.9
  const table = await readFile(resolve(root, "overlord/_config/assignments.md"), "utf8").catch(() => "")
  const rows = table.split("\n").map(line => line.trim().replace(/^\||\|$/g, "").split("|").map(cell => cell.trim()))
  const row = keys.map(key => rows.find(cells => cells[0] === "`" + key + "`")).find(Boolean)
  return row?.length === 5 && row[4].toLowerCase() === "auto"
}

// The default check timeout; work.py owns the maximum and refuses anything above it.
async function defaultTimeout() {
  try {
    const seconds = JSON.parse(await readFile(checkConfig, "utf8")).default_timeout_seconds
    return Number.isInteger(seconds) && seconds > 0 ? seconds as number : 25
  } catch { return 25 }
}

function commandResource(command: string[]) {
  return command.map((arg) => /^[a-zA-Z0-9_./:=@+,%\-]+$/.test(arg)
    ? arg : "'" + arg.replaceAll("'", "'\\''") + "'").join(" ")
}

function fail(error: string, agent_instruction?: string) {
  return { content: JSON.stringify({ error, agent_instruction }) }
}

export default Plugin.define({
  id: "overlord-work",
  async setup(ctx) {
    const stackNeeds = Object.keys(JSON.parse(await readFile(defaults, "utf8")))
    const startupCheck = async (sessionID: string) => {
      const history = await ctx.session.context({ sessionID })
      const messages = Array.isArray(history) ? history : history.data
      // A short startup request can reuse only this turn's actual setup tool result.
      for (const message of messages.slice().reverse()) {
        if (message.type === "user") break
        if (message.type !== "assistant" || message.agent !== "overlord") continue
        for (const part of message.content.slice().reverse()) {
          if (part.type !== "tool" || part.name !== "overlord_setup") continue
          if (part.state.status !== "completed") return
          const result = part.state.content.find(item => item.type === "text")
          if (result?.type !== "text") return
          try {
            const { written, next_tool, arguments: check } = JSON.parse(result.text)
            if (next_tool === "overlord_check" && check?.kind === "startup" && check.cwd === "." &&
                Array.isArray(written) && Array.isArray(check.command) && check.command.length === 2 &&
                written.includes(check.command[1]) && JSON.stringify(written) === JSON.stringify(check.files)) return check
          } catch { return }
          return
        }
      }
    }
    await ctx.session.hook("context", async (request) => {
      const tool = request.tools.overlord_work
      if (request.agent !== "overlord") {
        delete request.tools.overlord_checkpoint
        delete request.tools.overlord_ui_preview
        return
      }
      if (!tool && !request.tools.overlord_file && !request.tools.overlord_checkpoint && !request.tools.overlord_ui_preview) return
      await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [info] })
      let state
      try {
        const { stdout } = await python([resolve(dirname(script), "intake.py"), "resume"], { timeout: 5000 })
        state = JSON.parse(stdout)
      } catch {
        delete request.tools.overlord_file
        delete request.tools.overlord_checkpoint
        delete request.tools.overlord_ui_preview
        return
      }
      if (!/^2\.[1-6]$/.test(String(state.step)) || state.status !== "Active") delete request.tools.overlord_ui_preview
      const phase = phaseOf(state.step)
      const loop = String(state.step).startsWith("3.")
      const setup = state.step === "2.7"
      if (!(phase || loop || setup) || state.status !== "Active") {
        delete request.tools.overlord_file
        delete request.tools.overlord_checkpoint
        return
      }
      // Stage 3 gates roadmap items instead of checkpointing.
      const canCheckpoint = !!phase
      if (!canCheckpoint) delete request.tools.overlord_checkpoint
      if (!tool) return

      // Some providers reject an empty enum, so phase exists only while a phase is active.
      const { stack_needs, phase: _phase, ...properties } = tool.input.properties as Record<string, object>
      request.tools = { ...request.tools, overlord_work: {
        description: canCheckpoint ? "Read the saved step or checkpoint verified work." : loop ? "Read the saved step or gate roadmap items." : "Resume the active step.",
        input: { ...tool.input, properties: { ...properties,
          action: { type: "string", enum: canCheckpoint ? ["resume", "checkpoint", "gate"] : loop ? ["resume", "roadmap", "gate", "map"] : ["resume"] },
          ...(phase ? { phase: { type: "string", enum: [phase], description: "Use on checkpoint." } } : {}),
          markdown: { type: "string", description: "Completed work and evidence. For handoff, include run instructions." },
        } },
      } }
      delete request.tools.overlord_intake
      if (request.messages.at(-1)?.role === "user") {
        if (typeof state.step_file !== "string") return
        const path = await realpath(resolve(root, state.step_file)).catch(() => null)
        const workflow = await realpath(resolve(root, "overlord"))
        if (!path?.startsWith(workflow + sep)) return
        await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [path] })
        let guidance = await readFile(path, "utf8")
        if (setup && request.tools.overlord_setup) guidance += "\nCall overlord_setup to create the launch files, then run its startup check."
        if (phase === "validation") {
          const scopePath = await realpath(resolve(root, "overlord/docs", scope))
          await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [scopePath] })
          const inScope = (await readFile(scopePath, "utf8")).split(/^## In Scope\s*$/m)[1]?.split(/^## /m)[0] || ""
          const criteria = inScope.split("\n").filter(line => /^- [A-Z]+-\d+:/.test(line))
          if (criteria.length) guidance += "\nAccepted criteria\n" + criteria.join("\n")
        }
        const evidence = canCheckpoint ? "With a saved full suite, overlord_check repeat:true runs it in this phase. Use overlord_checkpoint to record the verified result."
          : loop ? "Run overlord_check with id and kind behavior, then use overlord_work gate with the item id." : "Setup requires a passing startup check."
        const a = state.assigned
        // In Stage 3 the saved cursor can lag the roadmap; there only overlord_work resume says who owns the step.
        const who = " You are opencode." + (a?.error ? ` assignments.md: ${a.error}` : "") + (loop ? " Check assigned in overlord_work resume."
          : a ? ` Assigned (${a.key}): ${a.harness}${a.model ? " " + a.model : ""}; if not you, hand off per agent.md.` : "")
        request.system.push({ type: "text", text: `Saved Overlord step ${state.step}${phase ? ` (${phase})` : ""}.${who} Use the saved project. On resume, call overlord_work resume. ${evidence}\n${guidance}` })
      }
    })
    await ctx.tool.transform((tools) => {
      const execute: NonNullable<Parameters<typeof tools.add>[0]["execute"]> = async (input, context) => {
        const {
          action, markdown, stack_needs = [], phase, files = [], outcome,
          command = [], cwd = ".", kind = "behavior", timeout_seconds, check_id, pin_evidence,
          id, signoff, reopen, verify, delegated, approved: gateApproved,
        } = input as WorkInput
        if (action === "check" && (!command.length || !files.length)) {
          return fail("A new check requires command and files.",
            "Write the behavior test first if it is missing. Pass the finite test command as an argument array and list the actual test and source paths in files. To rerun a saved check, use repeat:true alone.")
        }
        if (action === "approve_design" || action === "save_design") {
          const history = await ctx.session.context({ sessionID: context.sessionID })
          const messages = Array.isArray(history) ? history : history.data
          const user = messages?.findLast((message) => message.type === "user")
          const approved = user?.type === "user" && designApproval.test(user.text.trim())
          if (action === "approve_design" && !approved && !await automatic("2.6", "2")) {
            return fail("Link to the design record and wait for the user's 'approve design' reply.")
          }
          if (action === "save_design" && approved) {
            return fail("Call approve_design to accept the saved design. Changing it needs another review.")
          }
        }
        let released = false
        if (action === "checkpoint" && gateApproved && (phase === "validation" || phase === "handoff")) {
          const history = await ctx.session.context({ sessionID: context.sessionID })
          const messages = Array.isArray(history) ? history : history.data
          const user = messages?.findLast((message) => message.type === "user")
          released = user?.type === "user" && (phase === "handoff" ? releaseApproval : resultsApproval).test(user.text.trim())
          if (!released) return fail(`This needs the user's explicit 'approve ${phase === "handoff" ? "release" : "results"}' reply.`)
        }
        const freeModule = action === "gate" && signoff && !gateApproved && await automatic("3.7")
        if (action === "gate" && signoff && !freeModule) {
          const history = await ctx.session.context({ sessionID: context.sessionID })
          const messages = Array.isArray(history) ? history : history.data
          const user = messages?.findLast((message) => message.type === "user")
          const told = delegated && messages?.some((message) => message.type === "user" && delegation.test(message.text))
          if (!told && !(user?.type === "user" && moduleApproval.test(user.text.trim())) || gateApproved !== true) {
            return fail("Module signoff needs the user's explicit 'approve module' reply.", "Ask the user to review the module and reply `approve module`.")
          }
        }
        if (action === "gate" && gateApproved && !signoff) {
          const history = await ctx.session.context({ sessionID: context.sessionID })
          const messages = Array.isArray(history) ? history : history.data
          const user = messages?.findLast((message) => message.type === "user")
          if (!(user?.type === "user" && decisionApproval.test(user.text.trim()))) {
            return fail("An evaluation decision needs the user's explicit 'approve decision' reply.", "Link the report, state the decision in one line and ask the user to reply `approve decision <id>`.")
          }
        }

        const assert = (action: "read" | "edit" | "shell", path: string) => ctx.permission.assert({
          sessionID: context.sessionID,
          agent: context.agent,
          source: { type: "tool", messageID: context.messageID, id: context.id },
          action,
          resources: [path],
          save: [path],
        })
        const assertDoc = async (file: string, edit = false) => {
          const path = await realpath(resolve(root, "overlord/docs", file))
          await assert("read", path)
          if (edit) await assert("edit", path)
        }
        await assert("read", info)
        if (action !== "resume" && action !== "propose_stack" && action !== "roadmap" && action !== "map" && action !== "compact") await assert("edit", info)
        const args = [script, action]
        if (!["checkpoint", "check", "gate", "map", "compact"].includes(action)) {
          await assertDoc(scope)
          await assertDoc(design, action === "save_design" || action === "propose_stack")
        }
        if (action === "resume") await assertDoc(phaseDocs.testing)
        // The standard documents and Overlord's copies of the accepted requirements. Missing ones are asked for too, since they may be made.
        if (["save_design", "approve_design", "next_release"].includes(action)) {
          for (const name of ["docs/specification.md", "docs/specification", "docs/style-guide.md", "docs/style-guide", "docs/style-guide.tokens.json",
            "overlord/docs/specification-reviews.md", "overlord/docs/functional-requirements.md", "overlord/docs/nonfunctional-requirements.md"]) {
            await assert("read", resolve(root, name))
            await assert("edit", resolve(root, name))
          }
          await assertDoc(scope, true)
        }
        if (action === "save_design" || action === "approve_design") {
          for (const artifact of ["ui-ux-plan.md", "ui-ux-preview.png"]) {
            const path = resolve(root, "overlord/docs", artifact)
            const stat = await lstat(path).catch((error: NodeJS.ErrnoException) => {
              if (error.code !== "ENOENT") throw error
            })
            if (stat?.isFile() && !stat.isSymbolicLink()) await assertDoc(artifact)
          }
        }
        if (action === "gate") {
          await assertDoc("roadmap.md", !verify)
          if (id) args.push("--id=" + id)
          if (signoff) args.push("--signoff", ...(freeModule ? [] : ["--approved"]), ...(delegated ? ["--delegated"] : []))
          else if (gateApproved) args.push("--approved")
          if (reopen) args.push("--reopen")
          if (verify) args.push("--verify")
        }
        if ((action === "gate" && !verify) || action === "map") {
          await assert("edit", resolve(root, "overlord/tooling/graph.md"))
          await assert("edit", resolve(root, "overlord/docs/map"))
        }
        if (action === "compact") {
          await assertDoc(phaseDocs.testing, true)
          await assert("edit", resolve(root, "overlord/docs/checks"))
        }
        if (action === "roadmap") await assertDoc("roadmap.md")
        if (action === "next_release") {
          await assertDoc("roadmap.md")
          for (const doc of [scope, phaseDocs.testing, ...releaseDocs]) await assertDoc(doc, true)
          await assert("edit", resolve(root, "overlord/docs/releases"))
        }
        if (action === "check" && id) {
          if (!/^M\d+(?:\.\d+){0,2}$/.test(id)) return fail("Pass the name of a roadmap item, such as M2.1.3.")
          args.push("--id=" + id)
          // Stage 3 evidence is written to the item's module log.
          await assert("edit", resolve(root, "overlord/docs/checks", id.split(".")[0] + ".md"))
        }
        if (action === "approve_design" && !await automatic("2.6", "2")) args.push("--approved")
        if (markdown) args.push("--markdown-stdin")  // a design can exceed the command-line limit
        if (action === "resume" || action === "save_design" || action === "propose_stack") {
          await assert("read", await realpath(defaults))
        }
        if (action === "save_design" || action === "propose_stack") {
          for (const need of stack_needs) args.push("--stack-need=" + need)
        }
        if (action === "checkpoint" && phase) {
          args.push("--phase=" + phase)
          await assertDoc(phaseDocs[phase], true)
          if (phase !== "testing") await assertDoc(phaseDocs.testing)
          if (outcome) args.push("--outcome=" + outcome)
          if (check_id) args.push("--check-id=" + check_id)
          if (pin_evidence) args.push("--pin-evidence")
          if (released) args.push("--approved")
        }
        if (action === "check" || action === "checkpoint") {
          const workspace = await realpath(root)
          for (const file of files) {
            const parts = file.split("/")
            if (isAbsolute(file) || parts.includes("..") || parts.some((part) => part.includes("\\"))) {
              return fail("List existing workspace-relative deliverable files.")
            }
            let path: string
            try {
              path = await realpath(resolve(workspace, fixedPart(file)))
            } catch {
              return fail(
                "Missing deliverable file: " + file,
                "The cursor did not advance. Locate the existing file by name. Retry with its actual path in both files and command. Write a new behavioral test only if the required behavior has no test.",
              )
            }
            const rel = relative(workspace, path)
            if ((!rel && fixedPart(file) === file) || rel === ".." || rel.startsWith(".." + sep) || isAbsolute(rel)) {
              return fail("Deliverables must be inside the workspace.")
            }
            await assert("read", path)
            args.push("--file=" + file)
          }
        }

        const seconds = timeout_seconds ?? await defaultTimeout()
        if (action === "check") {
          await assertDoc(phaseDocs.testing, true)
          if (kind === "startup") {
            await assertDoc(design)
            await assertDoc(scope)
          }
          await assert("shell", commandResource(command))
          if (!Number.isInteger(seconds) || seconds < 1) return fail("Choose a whole number of seconds for the timeout.")
          args.push("--cwd=" + cwd, "--kind=" + kind)
          if (timeout_seconds !== undefined) args.push("--timeout=" + timeout_seconds)
          for (const arg of command) args.push("--command=" + arg)
        }

        let result
        try {
          const { stdout } = await python(args, { signal: context.signal, timeout: action === "check" ? (seconds + 10) * 1000 : 30000, input: markdown || undefined })
          result = JSON.parse(stdout)
        } catch {
          return fail("Could not run the Overlord work helper.")
        }

        if (action === "resume" && result.project) {
          const path = await realpath(resolve(root, architecture))
          await assert("read", path)
          result.architecture_skill = await readFile(path, { encoding: "utf8", signal: context.signal })
        }
        if (result.error && (action === "save_design" || action === "approve_design")) {
          if (result.error.includes("ui-ux-plan.md")) {
            return fail(result.error, "Save the 2.5 UI plan with its required sections and preview link, then retry save_design.")
          }
          if (/ui-ux-preview(?:-narrow)?\.png/.test(result.error)) {
            return fail(result.error, "Render the local mockup with overlord_ui_preview using its HTML path, or capture the native prototype. Inspect the PNG before retrying save_design.")
          }
          return fail(result.error, "Keep the previous record. Correct the complete design with save_design and ask for review before approval.")
        }
        if (result.design_file) {
          const stackNote = result.proposed_stack ? "Proposed stack: " + result.proposed_stack + "\n\n" : ""
          const ui = result.ui_plan_file === "docs/style-guide.md" ? ", the [style guide](docs/style-guide.md) and its [picture](docs/style-guide.png)"
            : result.ui_plan_file ? ", [UI/UX plan](overlord/docs/ui-ux-plan.md), and [rendered preview](overlord/docs/ui-ux-preview.png)" : ""
          const whole = result.specification ? `the [specification](${result.specification}), the [roadmap](overlord/docs/roadmap.md), ` : ""
          result.user_reply = stackNote + "Review " + whole + "the [design record](overlord/docs/design-record.md)" + ui + ". Request edits or reply `approve design`."
        }
        if (result.status === "Active" && !result.draft_file && !result.design_file && result.next_action) {
          result.agent_instruction = "Act before replying. " + result.next_action
          if (result.confirmed_stack && /^(?:2\.7|3\.)/.test(result.step)) result.agent_instruction += " Use confirmed_stack for implementation."
          delete result.next_action
          if (/^[2-5]\./.test(result.step) && result.step_file) {
            let skills = [result.step_file]
            if (action === "check" && result.passed && result.step.startsWith("5.")) {
              skills = afterHandoffCheck
            } else if (action === "check" && result.passed === false && /^4\.[12]$/.test(result.step)) {
              skills = ["overlord/4_finalization/2_fix_and_retest/skills.md"]
            }
            const workflow = await realpath(resolve(root, "overlord"))
            const guidance = []
            for (const skill of skills) {
              const path = await realpath(resolve(root, skill))
              if (!path.startsWith(workflow + sep)) continue
              await assert("read", path)
              guidance.push(await readFile(path, { encoding: "utf8", signal: context.signal }))
            }
            result.step_instructions = guidance.join("\n")
          }
        }
        if (result.step === "1.5" && result.draft_file) {
          result.next_tool = {
            name: "overlord_intake",
            input: { action: "advance", step: "1.5", answer: "approve", requirements: [], constraints: [], approve: true },
          }
          result.next_action = "If the user just approved requirements, call this tool. Otherwise wait for their draft review."
        }
        return { content: JSON.stringify(result) }
      }

      tools.add({
        name: "overlord_ui_preview",
        description: "Render a local HTML mockup to an actual Chromium screenshot for Step 2.5. Pass its project-relative path. The reviewer should inspect the resulting image.",
        options: { codemode: false },
        input: {
          type: "object",
          properties: {
            path: { type: "string", description: "Existing workspace-relative .html mockup." },
            width: { type: "integer", minimum: 240, maximum: 4096, description: "Viewport width. Defaults to 1280, or 400 with narrow:true." },
            height: { type: "integer", minimum: 240, maximum: 4096, description: "Viewport height, default 800." },
            narrow: { type: "boolean", description: "Save a second preview as ui-ux-preview-narrow.png." },
          },
          required: ["path"], additionalProperties: false,
        },
        execute: async (input, context) => {
          const { path, width, height = 800, narrow = false } = input as {
            path: string, width?: number, height?: number, narrow?: boolean
          }
          if (context.agent !== "overlord" || !path || isAbsolute(path) || path.includes("\\") || path.split("/").includes("..")) {
            return fail("Provide an Overlord workspace-relative HTML path.")
          }
          const workspace = await realpath(root)
          const source = resolve(workspace, path)
          if (await realpath(source).catch(() => null) !== source || !source.startsWith(workspace + sep)) {
            return fail("Write a regular HTML mockup inside the project first.")
          }
          const permit = (action: "read" | "edit" | "shell", resources: string[]) => ctx.permission.assert({
            sessionID: context.sessionID, agent: context.agent, action, resources,
            source: { type: "tool", messageID: context.messageID, id: context.id },
          })
          const guide = resolve(workspace, "docs/style-guide.md")
          if (await lstat(guide).catch(() => null)) await permit("read", [guide])
          const standard = await readFile(guide, "utf8").then((text) => text.includes("<!-- overlord:standard-document -->"), () => false)
          const output = standard ? resolve(workspace, "docs", narrow ? "style-guide-narrow.png" : "style-guide.png")
            : resolve(workspace, "overlord/docs", narrow ? "ui-ux-preview-narrow.png" : "ui-ux-preview.png")
          await permit("read", [info, source])
          const cursor = await readFile(info, "utf8")
          if (!/^- Current step and substep: 2\.[1-6]$/m.test(cursor) || !/^- Status: Active$/m.test(cursor)) {
            return fail("Capture a design preview while Step 2 design is active.")
          }
          const args = ["-B", previewScript, `--width=${width ?? (narrow ? 400 : 1280)}`, `--height=${height}`, ...(narrow ? ["--narrow"] : []), "--", path]
          await permit("edit", [output])
          await permit("shell", [commandResource(["python3", ...args])])
          try {
            const { stdout } = await python(args, { signal: context.signal, timeout: 30000 })
            return { content: stdout.trim() }
          } catch (error) {
            const stdout = (error as { stdout?: string }).stdout?.trim()
            return stdout ? { content: stdout } : fail("Could not render the mockup. Capture it with a browser and save the PNG in overlord/docs/.")
          }
        },
      })

      tools.add({
        name: "overlord_work",
        description: "Steps 2.1 onward, after overlord_intake confirms requirements. Save or approve design, gate roadmap items in the development loop, checkpoint finalization work, or start the next release after handoff.",
        options: { codemode: false },
        input: {
          type: "object",
          properties: {
            action: {
              type: "string",
              enum: ["resume", "roadmap", "propose_stack", "save_design", "approve_design", "checkpoint", "gate", "map", "compact", "next_release"],
              description: "Resume reads the cursor. Propose_stack saves defaults without moving Design. Save_design records design for review. Approve_design requires the user's actual 'approve design' reply. Checkpoint records checked work in Stages 4 and 5. Gate ticks or signs off a roadmap item in Stage 3 (id required). Roadmap returns the current module's items and one line per other module. Map rebuilds the component pages from the code; every gate does so too. Compact shortens old check logs without losing a record. Next_release, only when the user asks after handoff, archives the finished scope and reopens intake at requirements.",
            },
            phase: { type: "string", enum: ["testing", "validation", "handoff"], description: "Required for checkpoint. Use the current phase." },
            markdown: { type: "string", description: "For save_design, full design and plan. For checkpoint, concrete completed work and evidence. For handoff, include how to run and use the deliverable." },
            stack_needs: {
              type: "array",
              items: { type: "string", enum: stackNeeds },
              description: "For propose_stack or save_design with no user-chosen stack. Select only needed parts: script, web_ui, desktop_ui, native, backend_api, or relational_db. Omit to keep a saved proposal on revisions.",
            },
            files: {
              type: "array",
              items: { type: "string" },
              description: "Workspace-relative project files or folders changed during the work.",
            },
            outcome: { type: "string", enum: ["passed", "failed"], description: "Actual result for testing, validation, and handoff checkpoints." },
            check_id: { type: "string", description: "Passing ID returned by overlord_check." },
            id: { type: "string", description: "Roadmap item ID for gate." },
            signoff: { type: "boolean", description: "Gate only: sign off a gated module. Needs approved:true and the user's 'approve module' reply." },
            delegated: { type: "boolean", description: "Gate with signoff only: the user said to continue without them. The module stays listed for their review." },
            reopen: { type: "boolean", description: "Gate only: reopen a gated module after user feedback." },
            verify: { type: "boolean", description: "Gate only: report ticked items whose evidence fails." },
            approved: { type: "boolean", description: "True only after the user replied 'approve module' (gate with signoff), 'approve decision <id>' (gate of an evaluation task), 'approve results' (checkpoint validation) or 'approve release' (checkpoint handoff). Leave it out when assigned.approval is auto." },
          },
          required: ["action"],
          additionalProperties: false,
        },
        execute,
      })

      tools.add({
        name: "overlord_checkpoint",
        description: "Record a checked result at the saved step. Use after overlord_check in Stages 4 and 5.",
        options: { codemode: false },
        input: {
          type: "object",
          properties: {
            summary: { type: "string", minLength: 1, description: "What the check verified or why it failed." },
            check_id: { type: "string", description: "Omit normally. Supply an ID only when explicitly comparing it to a particular receipt." },
            approved: { type: "boolean", description: "True only after the user replied 'approve results' (4.3) or 'approve release' (5). Leave it out otherwise." },
          },
          required: ["summary"], additionalProperties: false,
        },
        execute: async (input, context) => {
          const { summary, check_id, approved } = input as { summary: string; check_id?: string; approved?: boolean }
          const error = (message: string) => ({ content: JSON.stringify({ error: message }) })
          if (context.agent !== "overlord" || !summary?.trim()) return error("Overlord needs a checkpoint summary.")
          const saved = await execute({ action: "resume" }, context)
          if (typeof saved.content !== "string") return error("Could not read the current step.")
          const state = JSON.parse(saved.content)
          const phase = phaseOf(state.step)
          if (!phase || state.status !== "Active") return error("Checkpoint an active step from Testing through Handoff.")
          const check = state.latest_check
          if (!check) return error("Run overlord_check in this phase first.")
          if (check_id !== undefined && check_id !== check.check_id) return error("The checkpoint was not saved. Read the latest receipt and retry overlord_checkpoint with just its summary.")
          return execute({
            action: "checkpoint", phase, markdown: summary, files: check.files, check_id: check.check_id,
            outcome: check.passed ? "passed" : "failed", pin_evidence: true, approved: approved === true,
          }, context)
        },
      })

      tools.add({
        name: "overlord_check",
        description: "Run a real check. After overlord_setup use kind:startup alone. For a new check give command and files. Use repeat:true to rerun saved settings.",
        options: { codemode: false },
        input: {
          type: "object",
          properties: {
            repeat: { type: "boolean", description: "Rerun the latest or suggested check with its saved settings. Omit unchanged arguments." },
            command: {
              type: "array",
              items: { type: "string" },
              minItems: 1,
              description: 'Executable and arguments, e.g. ["python3","tests/test_app.py"].',
            },
            files: {
              type: "array",
              items: { type: "string" },
              minItems: 1,
              description: "Workspace-relative paths to the test script and the source it checks. A folder such as src stands for every project file below it; a pattern such as src/**/*.ts for the matching ones.",
            },
            cwd: { type: "string", description: "Workspace-relative working directory. Defaults to the root." },
            timeout_seconds: { type: "integer", minimum: 1, description: "Allow more time for a full suite, a cold build or a benchmark. The default and the maximum come from overlord/_config/checks.json (25 and 300 unless changed)." },
            kind: { type: "string", enum: ["startup", "behavior"], description: "Use startup for launch/import checks. Defaults to behavior." },
            id: { type: "string", description: "Roadmap item ID. Required for checks in the development loop (Stage 3)." },
          },
          additionalProperties: false,
        },
        execute: async (input, context) => {
          const fromSetup = input.kind === "startup" && (!input.command || !input.files) && context.agent === "overlord"
          if (input.repeat !== true && !fromSetup) return execute({ ...input, action: "check" }, context)
          const saved = await execute({ action: "resume" }, context)
          const state = typeof saved.content === "string" ? JSON.parse(saved.content) : {}
          const candidate = input.repeat === true ? state.latest_check ?? state.suggested_check
            : state.step === "2.7" && state.verification_required ? await startupCheck(context.sessionID) : undefined
          if (state.status !== "Active" || !candidate) {
            return { content: JSON.stringify({ error: "No saved check to repeat. Supply command and files." }) }
          }
          const { command, files, cwd, kind, timeout_seconds = input.timeout_seconds ?? 25 } = candidate
          const settings = { command, files, cwd, kind, timeout_seconds }
          for (const [key, expected] of Object.entries(settings)) {
            const given = input[key]
            if (given === undefined) continue
            const encode = (value: unknown) => JSON.stringify(key === "files" && Array.isArray(value) ? [...new Set(value)].sort() : value)
            if (encode(given) !== encode(expected)) {
              return { content: JSON.stringify({ error: "Saved check differs in " + key + ". Use repeat:true alone or omit repeat to run changed settings." }) }
            }
          }
          return execute({ action: "check", ...settings, id: input.id ?? (String(state.step).startsWith("3.") ? state.item : undefined) }, context)
        },
      })
    })
  },
})
