import { execFile } from "node:child_process"
import { readFile, realpath } from "node:fs/promises"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"
import { Plugin } from "@opencode/plugin"

const reviewReply = (file = "overlord/docs/requirements-and-scope.md") => `Review the [${file.startsWith("docs/") ? "specification" : "requirements and scope"}](${file}). Request edits or reply \`approve requirements\`.`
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
const script = fileURLToPath(new URL("../../../overlord/tooling/intake.py", import.meta.url))
const info = fileURLToPath(new URL("../../../overlord/tooling/info.md", import.meta.url))

const stepSkill = fileURLToPath(new URL("../../../overlord/1_intake/1_determine_project_status/skills.md", import.meta.url))
const newIntent = /\b(?:new project|(?:i(?:’|')d like|i want|we want|please|can you|could you|let(?:’|')s) (?:to )?(?:build|create|make|develop)|^(?:build|create|make|develop)\s)/i
const establishedIntent = /\b(?:existing|established|already built) (?:project|app|site|website|codebase)|^established[.!]?$/i
const pauseIntent = /^(?:stop|pause|wait|status only)\b|\b(?:do not|don't|don’t) (?:start|build|implement|change|make)|\b(?:discuss|brainstorm) (?:first|only)\b/i
function intakeIntent(text: string) {
  if (!text || pauseIntent.test(text)) return null
  if (establishedIntent.test(text)) return "established"
  if (newIntent.test(text)) return "new"
  return null
}

const scopeIntent = /\b(?:defer(?:red)?|postpone|out of scope|in scope|in the first release|in the first version)\b/i
const changeIntent = /\b(?:add|change|clarify|correction|edit|edits|include|make (?:it|sure)|remove|replace|revise|update|must|should)\b/i
const reviewApproval = /^approve (?:the )?(?:draft|requirements)[.!]?$/i
const designChange = /\b(?:revise|correct|update|change|fix|replace|rewrite|add|remove|clarify|edit)\b/i
function wantsRevision(text: string) {
  return designChange.test(text) && !pauseIntent.test(text) && !text.endsWith("?") &&
    !/\b(?:do not|don't|don’t|never)\s+(?:revise|correct|update|change|fix|replace|rewrite|add|remove|clarify|edit)\b/i.test(text)
}
const designFormat = "Return one concise project design in markdown. Start with three plain lines: Entry point: `relative file`, Working directory: `relative directory`, Launch command: `exact local command`. Then give the chosen modules and filenames, flows and access rules, concrete interfaces and persistence, and build/test order. Honor all accepted scope, including access restrictions. Write project decisions only. Omit workflow instructions, source material, repeated content and placeholders."
const designApproval = /^approve (?:the )?design[.!]?$/i
const designFile = fileURLToPath(new URL("../../../overlord/docs/design-record.md", import.meta.url))
const work = fileURLToPath(new URL("../../../overlord/tooling/work.py", import.meta.url))
const functional = fileURLToPath(new URL("../../../overlord/docs/functional-requirements.md", import.meta.url))
const nonfunctional = fileURLToPath(new URL("../../../overlord/docs/nonfunctional-requirements.md", import.meta.url))
const draft = fileURLToPath(new URL("../../../overlord/docs/requirements-and-scope.md", import.meta.url))
const specification = fileURLToPath(new URL("../../../docs/specification.md", import.meta.url))
// A project may have a file of its own with this name. Overlord's has a mark.
// `mayRead` asks for the permission, and only when there is a file.
type MayRead = (path: string) => Promise<unknown>
const hasSpecification = async (mayRead: MayRead) => {
  if (!await realpath(specification).catch(() => "")) return false
  await mayRead(specification)
  return readFile(specification, "utf8").then((text) => text.includes("<!-- overlord:standard-document -->"), () => false)
}
// Projects that began with v0.10 get one with the first answer. Whoever asks may read info.md already.
const usesSpecification = async (mayRead: MayRead) => (await readFile(info, "utf8")).includes("<!-- overlord:require-specification -->") || await hasSpecification(mayRead)
const scope = fileURLToPath(new URL("../../../overlord/docs/scope-and-acceptance.md", import.meta.url))
const architecture = fileURLToPath(new URL("../../../overlord/2_architecture_and_planning/2_high_level_architecture/skills.md", import.meta.url))
const stackDefaults = fileURLToPath(new URL("../../../overlord/tooling/stack-defaults.json", import.meta.url))
const workflowSteps: Record<string, URL> = {
  "1.2": new URL("../../../overlord/1_intake/2_project_brief/skills.md", import.meta.url),
  "1.3": new URL("../../../overlord/1_intake/3_functional_requirements/skills.md", import.meta.url),
  "1.4": new URL("../../../overlord/1_intake/4_nonfunctional_requirements/skills.md", import.meta.url),
  "1.5": new URL("../../../overlord/1_intake/5_confirm_scope/skills.md", import.meta.url),
  "2.1": new URL("../../../overlord/2_architecture_and_planning/1_user_flows/skills.md", import.meta.url),
}

const briefFields = {
  name: { type: "string", description: "The user's explicit project name, if given." },
  audience: { type: "string", description: "Who the user says the project is for, if given." },
  purpose: { type: "string", description: "What the user is trying to build." },
  stack: { type: "string", description: "Only technology names quoted from the user's brief. Omit when unspecified. Defaults are proposed later in Design." },
} as const

interface IntakeInput {
  action: "resume" | "advance"
  step?: string
  answer?: string
  requirements?: string[]
  constraints?: string[]
  skip_constraints?: boolean
  scope_all?: boolean
  approve?: boolean
  replace_requirements?: boolean
  replace_constraints?: boolean
  in_scope?: string[]
  name?: string
  audience?: string
  purpose?: string
  stack?: string
}

export default Plugin.define({
  id: "overlord-intake",
  async setup(ctx) {
    const cursor = async (sessionID: string, agent: string) => {
      await ctx.permission.assert({ sessionID, agent, action: "read", resources: [info] })
      const { stdout } = await python([script, "resume"], { timeout: 5000 })
      return JSON.parse(stdout)
    }
    const design = async (sessionID: string, agent: string) => {
      await ctx.permission.assert({ sessionID, agent, action: "read", resources: [info, scope, designFile, stackDefaults] })
      const { stdout } = await python([work, "resume"], { timeout: 5000 })
      return JSON.parse(stdout)
    }
    const pending = new Set<string>()
    await ctx.session.hook("prompt", ({ sessionID }) => { pending.delete(sessionID) })
    await ctx.session.hook("experimental.idle", async ({ sessionID, background }) => {
      if (background.length || pending.has(sessionID)) return
      pending.add(sessionID)
      try {
        const history = await ctx.session.context({ sessionID })
        const messages = Array.isArray(history) ? history : history.data
        const i = messages.findLastIndex(m => m.type === "user")
        const user = messages[i]
        if (user?.type !== "user") return
        const body = user.text.trim()
        const approved = reviewApproval.test(body)
        const acceptDesign = designApproval.test(body)
        const brief = intakeIntent(body)
        const revision = wantsRevision(body)
        if (!approved && !acceptDesign && !brief && !revision) return
        const later = messages.slice(i + 1)
        const reply = later.findLast(m => m.type === "assistant")
        if (reply?.type !== "assistant" || reply.agent !== "overlord" || reply.finish !== "stop") return
        const state = await cursor(sessionID, reply.agent)
        if (state.status !== "Active") return
        let action, text
        if (brief && state.step === "1.1") {
          action = "brief"
          text = "The original project brief above is still unsaved. Call overlord_intake using the user's stated project, requirements and constraints. Show the returned question or review link."
        } else if (approved && state.step === "1.5" && state.draft_file) {
          action = "requirements"
          text = "Explicit approval is unsaved at 1.5. Call overlord_intake with action advance, step 1.5, answer approve, approve:true, requirements:[] and constraints:[]. Follow the next action."
        } else if (approved && state.step === "2.1") {
          const answer = reply.content.flatMap(p => p.type === "text" ? [p.text] : []).join(" ")
          const question = answer.replace(/what are you trying to build today\?\s*$/i, "")
          if (/\?|\b(?:blocked|awaiting|cannot proceed|need your)\b/i.test(question)) return
          const saved = await design(sessionID, reply.agent)
          action = saved.stack_defaults ? "propose_stack" : "save_design"
          text = saved.stack_defaults
            ? "Call overlord_work propose_stack now. Select every relevant stack_needs category from the approved scope, including the user interface when applicable."
            : "Finish the design for the accepted scope. For visual interfaces, write the 2.5 plan and mockup, capture it with overlord_ui_preview or the native browser, then call overlord_work save_design. Link the actual preview for review."
        } else if (revision && state.step === "2.6" && !later.some(m => m.type === "assistant" && m.finish === "tool-calls")) {
          const answer = reply.content.flatMap(p => p.type === "text" ? [p.text] : []).join(" ")
          if (/\?|\b(?:blocked|awaiting|cannot proceed|need your)\b/i.test(answer)) return
          action = "revise_design"
          text = "The user's design revisions are unsaved. Call overlord_work save_design with the corrected complete plan. Wait for a separate approval."
        } else if (acceptDesign && state.step === "2.6" && (await design(sessionID, reply.agent)).design_file) {
          action = "approve_design"
          text = "The user explicitly approved the saved design. Call overlord_work approve_design now, then follow its returned setup action."
        } else return
        if (!pending.has(sessionID) || later.some(m => m.type === "synthetic" && m.metadata?.overlordIntakeRetry === action)) return
        await ctx.session.synthetic({ sessionID, delivery: "queue", metadata: { overlordIntakeRetry: action },
          description: "Continue the current project step", text })
      } finally {
        pending.delete(sessionID)
      }
    })
    await ctx.session.hook("context", async (request) => {
      if (request.agent !== "overlord") return
      const latest = request.messages.at(-1)
      if (request.tools.overlord_intake) {
        const state = await cursor(request.sessionID, request.agent)
        const greeted = request.messages.some(m => m.role === "assistant" &&
          (typeof m.content === "string" ? m.content.startsWith("Hello, I am Overlord") :
            m.content.some(p => p.type === "text" && p.text.startsWith("Hello, I am Overlord"))))
        if (greeted) {
          for (const part of request.system) {
            if (part.type !== "text" || !part.text.includes("# Overlord ICM")) continue
            part.text = part.text.replace(/^Begin your first visible reply with .+$/m, "Use the saved step. Omit the one-time greeting and startup question.")
          }
        }
        if (state.status === "Active" && ["2.1", "2.6"].includes(state.step) && request.tools.overlord_work) {
          const history = await ctx.session.context({ sessionID: request.sessionID })
          const messages = Array.isArray(history) ? history : history.data
          const user = messages.findLast(m => m.type === "user")
          const body = user?.type === "user" ? user.text.trim() : ""
          const accepted = state.step === "2.6" && designApproval.test(body)
          const revision = state.step === "2.6" && latest?.role === "user" && wantsRevision(body)
          if (accepted || revision || (state.step === "2.1" && reviewApproval.test(body))) {
            const saved = await design(request.sessionID, request.agent)
            if (accepted && !saved.design_file) return
            const action = accepted ? "approve_design" : saved.stack_defaults ? "propose_stack" : "save_design"
            const tool = request.tools.overlord_work
            const fields = { ...tool.input.properties as Record<string, object> }
            if (action === "save_design") fields.markdown = { type: "string", description: designFormat }
            const parameter = action === "propose_stack" ? "stack_needs" : action === "save_design" ? "markdown" : ""
            const designTools = action === "save_design"
              ? Object.fromEntries(Object.entries(request.tools).filter(([name]) => !name.startsWith("overlord_") || name === "overlord_ui_preview"))
              : {}
            request.tools = { ...designTools, overlord_work: { ...tool, input: { ...tool.input, properties: {
              action: { type: "string", enum: [action] }, ...(parameter ? { [parameter]: fields[parameter] } : {}),
            }, required: parameter ? ["action", parameter] : ["action"] } } }
            if (action === "save_design") {
              const guide = new URL("../../../overlord/2_architecture_and_planning/skills.md", import.meta.url)
              const index = await realpath(fileURLToPath(guide))
              await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [index] })
              const steps = await readFile(index, "utf8")
              const links = Array.from(steps.matchAll(/\]\((\.\/[1-7]_[a-z_]+\/skills\.md)\)/g), match => new URL(match[1], guide))
              const paths = await Promise.all([...links, new URL("../tooling/graph.md", guide)].map(url => realpath(fileURLToPath(url))))
              await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: paths })
              const sources = await Promise.all(paths.map(path => readFile(path, "utf8")))
              const requirements = (await readFile(scope, "utf8")).split(/^## Deferred/m)[0]
                .split("\n").filter(line => /^- [A-Z]+-\d+:/.test(line))
              let previous = revision ? await readFile(designFile, "utf8") : ""
              if (revision) {
                const start = request.messages.findLastIndex(m => m.role === "user" &&
                  (typeof m.content === "string" ? m.content.trim() === body : m.content.some(p => p.type === "text" && p.text.trim() === body)))
                // Keep the user's earlier decisions, replacing stale model drafts with the saved design.
                if (start > 0) request.messages.splice(0, start, ...request.messages.slice(0, start).filter(m => m.role === "user"))
                if (/\b(?:launch|start(?:up)?|entry point|working directory)\b/i.test(body)) {
                  previous = previous.split("\n").filter(line =>
                    !/^(?:entry point|working directory|launch command):|\b(?:launch path|starts with the command)\b/i.test(line)
                  ).join("\n")
                }
              }
              const context = { project: saved.project, proposed_stack: saved.proposed_stack, requirements,
                prior_design: previous, reference_skills_and_graph: sources }
              const instruction = "For a visual interface, write the 2.5 plan and mockup first. Call overlord_ui_preview with the local HTML path, or use a native browser capture. Do not call save_design until the plan and preview exist. Set Interface: visual and link the actual capture for review. " +
                "Then call overlord_work save_design. " + designFormat +
                " Run from the stated directory, without a second cd. For a single-server UI and API, name the server entry file and start it to serve the built UI. Honor explicit deployment choices. Include concrete interface paths."
              request.system.push({ type: "text", text: `${instruction}\nReference only: ${JSON.stringify(context)}\nUser request: ${body}` })
            } else {
              request.system.push({ type: "text", text: `Execute overlord_work ${action} now. Use the saved project below.\n${JSON.stringify(saved)}` })
            }
          }
        }
        const intakeStep = /^(?:1\.|established$)/.test(state.step || "")
        if (intakeStep && state.status === "Active") {
          delete request.tools.overlord_work
          delete request.tools.overlord_check
          delete request.tools.overlord_checkpoint
          delete request.tools.overlord_file
          if (latest?.role === "user" && (state.step === "1.1" || state.draft_file)) {
            const history = await ctx.session.context({ sessionID: request.sessionID })
            const messages = Array.isArray(history) ? history : history.data
            const user = messages.findLast(m => m.type === "user")
            if (user?.type !== "user") return
            const route = state.step === "1.1" && intakeIntent(user.text)
            if (route) {
              await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [stepSkill] })
              const skill = (await readFile(stepSkill, "utf8")).replace(/Ask “[^”]+” only when no project brief is present\.\s*/, "")
              const tool = request.tools.overlord_intake
              const properties = tool.input.properties as Record<string, object>
              request.tools = { overlord_intake: { ...tool, input: { ...tool.input, properties: {
                action: { type: "string", enum: ["advance"] }, step: { type: "string", enum: ["1.1"] },
                answer: { type: "string", enum: [route] }, name: properties.name, audience: properties.audience,
                purpose: properties.purpose, stack: properties.stack, requirements: properties.requirements, constraints: properties.constraints,
              } } } }
              request.system.push({ type: "text", text: `The user supplied a project brief. Your next response is an overlord_intake tool call. Use action advance, step 1.1, answer ${route}, and the user's supplied name, purpose, requirements and constraints. Save the brief before replying. Omit an unspecified stack.
${skill}` })
            } else if (state.draft_file && (changeIntent.test(user.text) || scopeIntent.test(user.text) || reviewApproval.test(user.text.trim()))) {
              const current = await hasSpecification((path) => ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [path] })) ? specification : draft
              await ctx.permission.assert({ sessionID: request.sessionID, agent: request.agent, action: "read", resources: [current] })
              const savedDraft = await readFile(current, "utf8")
              const approved = reviewApproval.test(user.text.trim())
              if (!approved && current === specification) {
                // The specification is edited as a file, so the tools for files and the shell stay.
                request.system.push({ type: "text", text: "The user requested changes. Edit docs/specification.md itself and keep everything else in it. " +
                  "Then run python3 overlord/tooling/work.py spec, correct what it names as open, and show the review link again. Approve nothing." })
                return
              }
              const tool = request.tools.overlord_intake
              const properties = tool.input.properties as Record<string, object>
              request.tools = { overlord_intake: { ...tool, input: { ...tool.input, properties: {
                action: { type: "string", enum: ["advance"] }, step: { type: "string", enum: ["1.5"] },
                answer: { type: "string", enum: [approved ? "approve" : "revise"] },
                requirements: properties.requirements, constraints: properties.constraints,
                ...(approved ? { approve: properties.approve } : {
                  replace_requirements: properties.replace_requirements, replace_constraints: properties.replace_constraints,
                  ...(scopeIntent.test(user.text) ? { in_scope: properties.in_scope, scope_all: properties.scope_all } : {}),
                }),
              } } } }
              const action = approved
                ? "The user approved this draft. Call overlord_intake advance on 1.5 with approve:true."
                : "The user requested draft edits. Call overlord_intake advance on 1.5 with answer revise and approve:false. For additions, send only new items. To replace or remove items, send the full revised list for that section and its replace flag. Keep every other requirement. Then show the review link."
              request.system.push({ type: "text", text: action + "\n" + savedDraft })
            }
          }
        }
      }
      if (latest?.role !== "tool" || latest.content.length !== 1) return
      const part = latest.content[0]
      if (part.type !== "tool-result" || part.name !== "overlord_intake") return
      const payload = part.result
      const text = payload.type === "text" ? payload.value
        : payload.type === "content" && payload.value[0]?.type === "text" ? payload.value[0].text : null
      if (typeof text !== "string") return
      let saved
      try { saved = JSON.parse(text) } catch { return }
      if (saved?.error || saved?.status !== "Active" || saved?.step !== "1.5" || saved?.user_reply !== reviewReply(saved?.draft_file)) return
      request.tools = {}
      request.system.push({ type: "text", text: `The draft is saved. Send this review request now and wait for the user: ${reviewReply(saved.draft_file)}` })
    })
    await ctx.tool.transform((tools) => {
      tools.add({
        name: "overlord_intake",
        description: "Stage 1. Call this on a project brief or when the user approves requirements. This tool finalizes the editable draft before Design.",
        options: { codemode: false },
        input: {
          type: "object",
          properties: {
            action: { type: "string", enum: ["resume", "advance"], description: "Use advance for new answers and resume only to read the saved step." },
            step: { type: "string", description: "Current step ID for advance, or an empty string for resume." },
            answer: { type: "string", description: "Required. At 1.1 use exactly new or established. At later steps use the user’s answer. Use an empty string for resume." },
            requirements: {
              type: "array",
              items: { type: "string" },
              description: "Concrete features or actions the user stated. Exclude project type, name, domain, and stack. At 1.4, include any new features here. Use [] when none.",
            },
            constraints: {
              type: "array",
              items: { type: "string" },
              description: "Relevant quality requirements for the draft, such as compatibility or accessibility. Use [] when none apply.",
            },
            skip_constraints: { type: "boolean", description: "At step 1.4 set true only if the user says there are no specific constraints." },
            approve: { type: "boolean", description: "True only when the user explicitly approves the current draft." },
            replace_requirements: { type: "boolean", description: "Replace the draft’s entire functional list, including with an empty list if requested." },
            replace_constraints: { type: "boolean", description: "Replace the draft’s entire quality list, including with an empty list if requested." },
            scope_all: { type: "boolean", description: "At 1.5, true when the user says all requirements belong in the first version." },
            in_scope: { type: "array", items: { type: "string" }, description: "At 1.5, the IDs the user selected for the first version when they chose a subset." },
            ...briefFields,
          },
          required: ["action", "step", "answer", "requirements", "constraints"],
          additionalProperties: false,
        },
        execute: async (input, context) => {
          const proposed = input as IntakeInput
          const history = await ctx.session.context({ sessionID: context.sessionID })
          const messages = Array.isArray(history) ? history : history.data
          const latest = messages?.findLast((message) => message.type === "user")
          const userText = latest?.type === "user" ? latest.text.trim() : ""
          const approval = /^(approve|approved|approve (the |this )?(draft|requirements)|looks good)$/i
          const isApproval = (text: string) => {
            const normalized = text.replace(/\s+/g, " ").replace(/^[ ,.?!;:]+|[ ,.?!;:]+$/g, "")
            return approval.test(normalized) || (proposed.step === "1.5" && /^yes$/i.test(normalized))
          }
          const userApproved = reviewApproval.test(userText) || /^(?:approve|approved)[.!]?$/i.test(userText)
          const data: IntakeInput = userApproved
            ? { action: "advance", step: "1.5", answer: userText, approve: true }
            : { ...proposed }
          if (!userApproved && /\b(?:add|change|edit|fix|include|remove|replace|revise|update|should|must)\b/i.test(userText) &&
              data.step === "1.5" && (data.approve || isApproval(data.answer || "")) &&
              (data.requirements?.length || data.constraints?.length || data.replace_requirements ||
               data.replace_constraints || data.in_scope?.length || data.scope_all)) {
            data.answer = "revise"
            data.approve = false
          }
          if (data.step === "1.5" && !scopeIntent.test(userText)) {
            delete data.in_scope
            delete data.scope_all
          }
          if (data.stack) {
            const userWords = new Set(userText.toLowerCase().match(/[\p{L}\p{N}]+/gu))
            const stackWords = data.stack.toLowerCase().match(/[\p{L}\p{N}]+/gu)
              ?.filter((word) => word !== "and" && word !== "with")
            if (!stackWords?.length || stackWords.some((word) => !userWords.has(word))) {
              delete data.stack
            }
          }
          const { action, step, answer, requirements = [], constraints = [], skip_constraints, scope_all, in_scope = [], approve, replace_requirements, replace_constraints } = data
          if (!userApproved && (approve || (step === "1.5" && isApproval(answer || ""))) && (await cursor(context.sessionID, context.agent)).assigned?.approval !== "auto") {
            return { content: '{"error":"Wait for the user to explicitly approve the editable draft."}' }
          }
          if (action === "resume" && (answer || data.purpose)) {
            return { content: '{"error":"Use advance for a new answer. At 1.1 set answer to new or established and send the brief as purpose."}' }
          }
          const scopeAnswer = step === "1.5" || (step === "2.1" && (scope_all || in_scope.length > 0))
          const qualityAnswer = step === "1.4" || (step === "1.5" && (constraints.length > 0 || skip_constraints))
          const requirementsStep = step === "1.3" || qualityAnswer || scopeAnswer
          if (action === "advance" && (!step || (!requirementsStep && typeof answer !== "string"))) {
            return { content: '{"error":"Advance requires the current step ID and, for intake, the user’s answer."}' }
          }

          const assert = (action: "read" | "edit", path: string) => ctx.permission.assert({
            sessionID: context.sessionID,
            agent: context.agent,
            source: { type: "tool", messageID: context.messageID, id: context.id },
            action,
            resources: [path],
            save: [path],
          })
          const readContext = async (file: string) => {
            const path = await realpath(file)
            await assert("read", path)
            return readFile(path, { encoding: "utf8", signal: context.signal })
          }
          const mayRead: MayRead = (path) => assert("read", path)
          await assert("read", info)
          if (action === "advance") await assert("edit", info)

          const args = [script, action]
          if (action === "advance") {
            args.push("--step", step!)
            if (step === "1.1" || step === "1.2") {
              for (const field of Object.keys(briefFields) as (keyof typeof briefFields)[]) {
                if (data[field]) args.push(`--${field}=${data[field]}`)
              }
              if (step === "1.1" && answer?.trim().toLowerCase() === "new" && !data.purpose && requirements.length > 0) {
                args.push("--purpose=" + requirements.join("; "))
              }
            }
            const confirming = scopeAnswer && userApproved
            const writingDraft = requirements.length > 0 || constraints.length > 0 ||
              in_scope.length > 0 || replace_requirements || replace_constraints
            const current = await usesSpecification(mayRead) ? specification : draft
            // The first answers about a new project make the specification, whatever they hold.
            const begins = current === specification && (step === "1.1" || step === "1.2") && answer?.trim().toLowerCase() !== "established"
            if (writingDraft || confirming || begins) await assert("read", current)
            if (writingDraft || begins) await assert("edit", current)
            if (begins) for (const made of ["overlord/docs/brief.md", "overlord/docs/specification-sources.md"]) {
              await assert("edit", fileURLToPath(new URL(`../../../${made}`, import.meta.url)))
            }
            if (confirming || qualityAnswer || scopeAnswer) {
              await assert("read", functional)
              await assert("read", nonfunctional)
            }
            if (confirming || (qualityAnswer && requirements.length > 0)) await assert("edit", functional)
            if (confirming || (qualityAnswer && constraints.length > 0)) await assert("edit", nonfunctional)
            if (scopeAnswer && (confirming || scope_all || in_scope.length > 0 || answer)) {
              await assert("read", scope)
              await assert("edit", scope)
            }
            for (const requirement of requirements) args.push("--requirement=" + requirement)
            for (const constraint of constraints) args.push("--constraint=" + constraint)
            for (const id of in_scope) args.push("--in-scope=" + id)
            if (skip_constraints) args.push("--skip-constraints")
            if (scope_all) args.push("--scope-all")
            if (approve) args.push("--approve")
            if (replace_requirements) args.push("--replace-requirements")
            if (replace_constraints) args.push("--replace-constraints")
            args.push("--", answer ?? "")
          }

          const sourceBrief = action === "advance" && ((step === "1.1" && answer?.trim().toLowerCase() === "new") || step === "1.2")
            && (requirements.length || constraints.length) ? userText : ""
          if (sourceBrief) args.splice(2, 0, "--source-brief-stdin")
          let output: string
          try {
            const { stdout } = await python(args, { signal: context.signal, timeout: 5000, input: sourceBrief || undefined })
            output = stdout.trim()
          } catch (error) {
            const stdout = (error as { stdout?: string }).stdout?.trim()
            return { content: stdout || '{"error":"Could not run the Overlord intake helper."}' }
          }

          const result = JSON.parse(output)
          if (result.draft_file && step === "1.5" && action === "advance" && !result.error && !userApproved) {
            result.saved_draft = await readContext(await hasSpecification(mayRead) ? specification : draft)
          }
          if (result.draft_file) {
            result.user_reply = reviewReply(result.draft_file)
            output = JSON.stringify(result)
          }
          const stepFile = workflowSteps[result.step === "1.3" && !(await hasSpecification(mayRead)) && await usesSpecification(mayRead) ? "1.2" : result.step]
          if (!result.draft_file && stepFile && (result.handoff_prompt || (result.step === "1.3" && result.status === "Active") || (result.step === "2.1" && result.status === "Active"))) {
            result.step_instructions = await readContext(fileURLToPath(stepFile))
            if (result.step === "1.5") {
              result.saved_requirements = [await readContext(functional), await readContext(nonfunctional)]
            } else if (result.step === "2.1") {
              result.confirmed_scope = await readContext(scope)
              result.architecture_guidance = await readContext(architecture)
              delete result.next_action
              const savedStack = /^- Tech Stack:[ \t]*([^\r\n]*)/m.exec(await readContext(info))?.[1].trim()
              if (savedStack) {
                result.confirmed_stack = savedStack
                result.agent_instruction = "Save a brief design with overlord_work save_design using confirmed_stack."
              } else {
                result.stack_defaults = JSON.parse(await readContext(stackDefaults))
                result.next_tool = { name: "overlord_work", input: { action: "propose_stack" } }
                result.agent_instruction = "Call overlord_work propose_stack first. Include a UI category for user-facing pages or screens, plus the backend and storage the scope needs. Wait for proposed_stack before drafting the design or loading specialist guidance."
              }
            }
            output = JSON.stringify(result)
          }
          if (result.status === "Active" && /^[4-8](?:\.|$)/.test(result.step)) {
            result.next_tool ??= { name: "overlord_work", input: { action: "resume" } }
            if (result.error) result.error = "Intake ended. Use overlord_work to continue."
            output = JSON.stringify(result)
          }
          return { content: output }
        },
      })
    })
  },
})
